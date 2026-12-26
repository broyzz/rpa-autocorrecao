"""Site de demonstração: cadastro de pedidos de uma distribuidora de peças fictícia."""

import secrets
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any

import uvicorn
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from rpa_autocorrecao.site.versoes import Versao

USUARIO_DE_TESTE = "robo"
SENHA_DE_TESTE = "senha-de-teste"
COOKIE = "sessao_do_site"

PECAS: dict[str, dict[str, Any]] = {
    "FR-1001": {"codigo": "FR-1001", "nome": "Pastilha de freio dianteira", "estoque": 40},
    "FL-2002": {"codigo": "FL-2002", "nome": "Filtro de óleo", "estoque": 120},
    "CR-3003": {"codigo": "CR-3003", "nome": "Correia dentada", "estoque": 15},
}

_paginas = Jinja2Templates(directory=Path(__file__).parent / "paginas")


@dataclass
class Loja:
    """Dados do site. Ficam na memória e somem quando ele é encerrado."""

    pedidos: list[dict[str, str | int]] = field(default_factory=list)
    orcamentos: int = 0
    sessoes: set[str] = field(default_factory=set)
    trava: threading.Lock = field(default_factory=threading.Lock)


def criar_site(versao: Versao, loja: Loja | None = None) -> FastAPI:
    loja = loja or Loja()
    app = FastAPI(title="Distribuidora Peças Fictícias", docs_url=None, redoc_url=None)

    def pagina(request: Request, nome: str, status: int = 200, **dados: object) -> HTMLResponse:
        contexto = {"e": versao.elementos, "extra": versao.extras.get(nome, ""), **dados}
        return _paginas.TemplateResponse(request, f"{nome}.html", contexto, status_code=status)

    @app.middleware("http")
    async def conferir_acesso(request: Request, seguir):  # type: ignore[no-untyped-def]
        if versao.comportamento == "fora_do_ar":
            return HTMLResponse("<h1>503</h1><p>Serviço indisponível.</p>", status_code=503)
        publico = request.url.path in ("/", "/entrar", "/api/pedidos")
        if not publico and request.cookies.get(COOKIE) not in loja.sessoes:
            return RedirectResponse("/entrar", status_code=303)
        return await seguir(request)

    @app.get("/")
    def inicio() -> Response:
        return RedirectResponse("/entrar", status_code=303)

    @app.get("/entrar")
    def tela_de_entrada(request: Request) -> Response:
        return pagina(request, "entrar")

    @app.post("/entrar")
    def entrar(
        request: Request, usuario: Annotated[str, Form()] = "", senha: Annotated[str, Form()] = ""
    ) -> Response:
        if usuario != USUARIO_DE_TESTE or not secrets.compare_digest(
            senha.encode(), SENHA_DE_TESTE.encode()
        ):
            return pagina(request, "entrar", 401, alerta="Usuário ou senha inválidos.")
        sessao = secrets.token_urlsafe()
        loja.sessoes.add(sessao)
        destino = "/trocar-senha" if versao.comportamento == "senha_expirada" else "/pecas"
        resposta = RedirectResponse(destino, status_code=303)
        resposta.set_cookie(COOKIE, sessao, httponly=True, samesite="strict")
        return resposta

    @app.get("/trocar-senha")
    def trocar_senha(request: Request) -> Response:
        return pagina(request, "trocar_senha")

    @app.get("/pecas")
    def pecas(request: Request, busca: str = "") -> Response:
        peca = PECAS.get(busca.strip().upper())
        alerta = f"Nenhuma peça encontrada para {busca!r}." if busca and not peca else ""
        return pagina(request, "pecas", peca=peca, busca=busca, alerta=alerta)

    @app.get("/pedidos/novo")
    def novo_pedido(request: Request, codigo: str = "") -> Response:
        if codigo not in PECAS:
            return RedirectResponse("/pecas", status_code=303)
        return pagina(request, "pedido", peca=PECAS[codigo])

    @app.post("/pedidos")
    def criar_pedido(
        request: Request,
        codigo: Annotated[str, Form()] = "",
        cliente: Annotated[str, Form()] = "",
        quantidade: Annotated[str, Form()] = "",
        referencia: Annotated[str, Form()] = "",
    ) -> Response:
        peca = PECAS.get(codigo)
        if not peca:
            return RedirectResponse("/pecas", status_code=303)
        alerta = ""
        if not cliente.strip() or not referencia.strip():
            alerta = "Informe o cliente e a referência."
        elif not (quantidade.isdecimal() and 0 < int(quantidade) <= peca["estoque"]):
            alerta = f"Quantidade inválida. Estoque disponível: {peca['estoque']}."
        with loja.trava:
            if any(p["referencia"] == referencia for p in loja.pedidos):
                alerta = "Já existe um pedido com esta referência."
            if alerta:
                return pagina(request, "pedido", 422, peca=peca, alerta=alerta)
            numero = len(loja.pedidos) + 1
            loja.pedidos.append(
                {
                    "numero": numero,
                    "codigo": codigo,
                    "cliente": cliente,
                    "quantidade": int(quantidade),
                    "referencia": referencia,
                }
            )
        return RedirectResponse(f"/pedidos/{numero}", status_code=303)

    @app.post("/orcamentos")
    def criar_orcamento(request: Request) -> Response:
        loja.orcamentos += 1
        return pagina(request, "orcamento")

    @app.get("/pedidos/referencia/{referencia}")
    def pedido_por_referencia(request: Request, referencia: str) -> Response:
        for pedido in loja.pedidos:
            if pedido["referencia"] == referencia:
                return RedirectResponse(f"/pedidos/{pedido['numero']}", status_code=303)
        return pagina(request, "sem_pedido", 404)

    @app.get("/pedidos/{numero}")
    def ver_pedido(request: Request, numero: int) -> Response:
        if not 0 < numero <= len(loja.pedidos):
            return pagina(request, "sem_pedido", 404)
        return pagina(request, "confirmacao", pedido=loja.pedidos[numero - 1])

    @app.get("/api/pedidos")
    def listar_pedidos() -> JSONResponse:
        """Só para conferir a demonstração. O robô não usa esta rota."""
        return JSONResponse({"pedidos": loja.pedidos, "orcamentos": loja.orcamentos})

    return app


@contextmanager
def site_no_ar(versao: Versao, loja: Loja | None = None, porta: int = 0) -> Iterator[str]:
    """Sobe o site em outra thread e devolve o endereço. Usado nos testes e na avaliação."""
    configuracao = uvicorn.Config(
        criar_site(versao, loja),
        host="127.0.0.1",
        port=porta,
        log_level="warning",
        lifespan="off",
    )
    servidor = uvicorn.Server(configuracao)
    soquete = configuracao.bind_socket()
    tarefa = threading.Thread(target=servidor.run, args=([soquete],), daemon=True)
    tarefa.start()
    try:
        yield f"http://127.0.0.1:{soquete.getsockname()[1]}"
    finally:
        servidor.should_exit = True
        servidor.force_exit = True
        tarefa.join(timeout=10)
        soquete.close()
