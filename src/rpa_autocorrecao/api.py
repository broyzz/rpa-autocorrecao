"""API e página de aprovação.

Uso: uv run uvicorn rpa_autocorrecao.api:app --port 8005
"""

import logging
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from rpa_autocorrecao.config import settings
from rpa_autocorrecao.evidencias import pasta_da_evidencia
from rpa_autocorrecao.montagem import servico_no_ar
from rpa_autocorrecao.registro import DecisaoConflitante, NaoEncontrado, Registro
from rpa_autocorrecao.servico import Servico

logger = logging.getLogger(__name__)
PASTA = Path(__file__).parent / "painel"
ESPERA_PELA_EXECUCAO_MS = 60_000  # o comando do robô pode estar terminando de pausar


class Decisao(BaseModel):
    model_config = ConfigDict(extra="forbid")

    aprovado: StrictBool
    comentario: Annotated[str, Field(max_length=500)] = ""


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
    logging.basicConfig(level=settings.log_level)
    with servico_no_ar() as servico:
        app.state.servico = servico
        # Um de cada vez: cada execução abre um navegador e pode mudar o mesmo arquivo.
        app.state.trabalhador = ThreadPoolExecutor(1, thread_name_prefix="robo")
        app.state.trabalhador.submit(servico.retomar_interrompidas)
        try:
            yield
        finally:
            app.state.trabalhador.shutdown(cancel_futures=True)


app = FastAPI(title="RPA que se conserta", lifespan=ciclo_de_vida)
app.mount("/estatico", StaticFiles(directory=PASTA / "estatico"), name="estatico")
_paginas = Jinja2Templates(directory=PASTA)


@app.middleware("http")
async def proteger_pagina(
    request: Request, seguir: Callable[[Request], Awaitable[Response]]
) -> Response:
    """O painel mostra textos vindos do site e do modelo. Nada neles pode virar script."""
    resposta = await seguir(request)
    if request.url.path.startswith("/painel"):
        resposta.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self';"
            " connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
    return resposta


@app.exception_handler(NaoEncontrado)
def nao_encontrado(request: Request, erro: NaoEncontrado) -> JSONResponse:
    return JSONResponse({"detail": str(erro)}, 404)


@app.exception_handler(DecisaoConflitante)
def conflito(request: Request, erro: DecisaoConflitante) -> JSONResponse:
    return JSONResponse({"detail": str(erro)}, 409)


def obter_registro(request: Request) -> Registro:
    servico: Servico = request.app.state.servico
    return servico.registro


RegistroAtual = Annotated[Registro, Depends(obter_registro)]


def conferir_aprovador(
    credencial: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> None:
    esperado = settings.aprovador_token.get_secret_value()
    recebido = credencial.credentials if credencial else ""
    if not esperado or not secrets.compare_digest(recebido.encode(), esperado.encode()):
        raise HTTPException(401, "Token do aprovador ausente ou inválido.")


def _continuar(servico: Servico, execucao: UUID) -> None:
    try:
        servico.continuar(execucao, espera_ms=ESPERA_PELA_EXECUCAO_MS)
    except Exception:
        # A decisão já está gravada. A execução é retomada quando a API reiniciar.
        logger.exception("Não foi possível continuar a execução %s", execucao)


@app.get("/consertos")
def listar_consertos(registro: RegistroAtual, situacao: str | None = None) -> list[dict[str, Any]]:
    return registro.listar_consertos(situacao)


@app.get("/consertos/{id}")
def ver_conserto(id: UUID, registro: RegistroAtual) -> dict[str, Any]:
    return registro.obter_conserto(id)


@app.get("/consertos/{id}/tela")
def ver_tela(id: UUID, registro: RegistroAtual) -> FileResponse:
    evidencia = registro.obter_conserto(id)["evidencia_id"]
    arquivo = pasta_da_evidencia(str(evidencia)) / "tela.png"
    if not arquivo.exists():
        raise HTTPException(404, "A imagem não está nesta máquina.")
    return FileResponse(arquivo)


@app.post("/consertos/{id}/decisao", dependencies=[Depends(conferir_aprovador)])
def decidir(id: UUID, decisao: Decisao, request: Request) -> dict[str, Any]:
    """Grava a decisão e responde na hora. O robô continua em segundo plano."""
    servico: Servico = request.app.state.servico
    conserto = servico.registro.decidir(id, decisao.aprovado, decisao.comentario)
    request.app.state.trabalhador.submit(_continuar, servico, conserto["execucao_id"])
    return conserto


@app.get("/execucoes/{id}")
def ver_execucao(id: UUID, registro: RegistroAtual) -> dict[str, Any]:
    return registro.obter_execucao(id)


@app.get("/")
def inicio() -> RedirectResponse:
    return RedirectResponse("/painel")


@app.get("/painel", response_class=HTMLResponse)
def painel(request: Request, registro: RegistroAtual) -> HTMLResponse:
    dados = {"consertos": registro.listar_consertos(), "execucoes": registro.listar_execucoes()}
    return _paginas.TemplateResponse(request, "lista.html", dados)


@app.get("/painel/{id}", response_class=HTMLResponse)
def painel_do_conserto(request: Request, id: UUID, registro: RegistroAtual) -> HTMLResponse:
    conserto = registro.obter_conserto(id)
    dados = {"c": conserto, "e": registro.obter_execucao(conserto["execucao_id"])}
    return _paginas.TemplateResponse(request, "conserto.html", dados)
