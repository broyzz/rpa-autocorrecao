"""Coleta na falha: passo, erro, HTML reduzido e imagem da tela, sem senhas."""

import re
import uuid
from collections.abc import Sequence
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error as ErroDoNavegador
from playwright.sync_api import Page, Response
from pydantic import BaseModel
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_fixed

from rpa_autocorrecao.config import settings
from rpa_autocorrecao.localizadores import Localizadores, localizar
from rpa_autocorrecao.robo import FalhaNoPasso

LIMITE_DO_HTML = 20_000
OCULTO = "[OCULTO]"

_SEM_CONTEUDO = {"script", "style", "svg", "template", "noscript", "iframe", "head"}
_SEM_FECHAMENTO = {"input", "img", "br", "hr", "meta", "link"}
_ATRIBUTOS = {
    "id", "name", "type", "class", "placeholder", "role", "for", "href", "title", "alt",
    "action", "formaction", "disabled", "hidden",
}  # fmt: skip


class Evidencia(BaseModel):
    """O que se sabe sobre uma falha. O HTML e a imagem ficam em arquivos, na pasta dela."""

    id: str
    passo: str
    elemento: str
    acao: str
    erro: str
    caminho: str  # página em que o robô estava
    caminho_esperado: str
    status_http: int | None
    alertas: list[str]  # mensagens de erro que o próprio site mostrou
    encontrados: int  # elementos que o localizador atual encontra
    bloqueados: list[str]  # endereços fora da lista que alguém tentou abrir
    html: str  # nome do arquivo
    tela: str  # nome do arquivo

    @property
    def pasta(self) -> Path:
        return pasta_da_evidencia(self.id)

    def ler_html(self) -> str:
        return (self.pasta / self.html).read_text(encoding="utf-8")

    def ler_tela(self) -> bytes:
        return (self.pasta / self.tela).read_bytes()


def pasta_da_evidencia(id: str) -> Path:
    return settings.pasta_saidas / "evidencias" / str(uuid.UUID(id))


class _Redutor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.partes: list[str] = []
        self._ignorando: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._ignorando:
            if tag == self._ignorando[-1]:
                self._ignorando.append(tag)
            return
        if tag in _SEM_CONTEUDO:
            if tag == "svg":
                self.partes.append("<svg></svg>")
            self._ignorando.append(tag)
            return
        # O `value` nunca entra: em campos, é o que foi digitado.
        mantidos = "".join(
            f' {nome}="{escape((valor or "")[:200])}"'
            for nome, valor in attrs
            if nome in _ATRIBUTOS or nome.startswith(("aria-", "data-"))
        )
        self.partes.append(f"<{tag}{mantidos}>")

    def handle_endtag(self, tag: str) -> None:
        if self._ignorando:
            if tag == self._ignorando[-1]:
                self._ignorando.pop()
        elif tag not in _SEM_FECHAMENTO:
            self.partes.append(f"</{tag}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _SEM_CONTEUDO:
            self.handle_starttag(tag, attrs)

    def handle_data(self, data: str) -> None:
        texto = re.sub(r"\s+", " ", data)
        if not self._ignorando and texto.strip():
            self.partes.append(escape(texto, quote=False))


def reduzir_html(html: str, segredos: Sequence[str]) -> str:
    """Deixa só o que ajuda a achar elementos. Comentários, scripts e valores digitados saem."""
    redutor = _Redutor()
    redutor.feed(html)
    redutor.close()
    reduzido = ocultar("\n".join(redutor.partes), segredos)
    if len(reduzido) > LIMITE_DO_HTML:
        reduzido = reduzido[:LIMITE_DO_HTML] + "\n[página cortada]"
    return reduzido


def ocultar(texto: str, segredos: Sequence[str]) -> str:
    for segredo in segredos:
        if segredo:
            texto = texto.replace(escape(segredo), OCULTO).replace(segredo, OCULTO)
    return texto


def acompanhar_status(pagina: Page) -> list[int]:
    """Lista com o código HTTP de cada página aberta. O último é o da página atual."""
    codigos: list[int] = []

    def guardar(resposta: Response) -> None:
        if resposta.request.is_navigation_request() and resposta.frame == pagina.main_frame:
            codigos.append(resposta.status)

    pagina.on("response", guardar)
    return codigos


# Logo depois de uma falha, a página ainda pode estar trocando, por exemplo para a de erro.
@retry(
    retry=retry_if_exception_type(ErroDoNavegador),
    stop=stop_after_attempt(5),
    wait=wait_fixed(0.3),
    reraise=True,
)
def coletar(
    pagina: Page,
    falha: FalhaNoPasso,
    localizadores: Localizadores,
    codigos: Sequence[int],
    bloqueados: Sequence[str],
) -> Evidencia:
    segredos = [settings.site_senha.get_secret_value()]
    passo = falha.passo
    caminho = "erro-do-navegador:" if pagina.url.startswith("chrome-error:") else ""
    evidencia = Evidencia(
        id=str(uuid.uuid4()),
        passo=passo.nome,
        elemento=passo.elemento,
        acao=passo.acao,
        erro=ocultar(falha.motivo, segredos),
        caminho=caminho or urlsplit(pagina.url).path,
        caminho_esperado=passo.pagina,
        status_http=codigos[-1] if codigos else None,
        alertas=[
            ocultar(a, segredos)[:300] for a in pagina.locator("[role=alert]").all_inner_texts()
        ],
        encontrados=localizar(pagina, localizadores[passo.elemento].localizador).count(),
        bloqueados=list(bloqueados),
        html="pagina.html",
        tela="tela.png",
    )
    evidencia.pasta.mkdir(parents=True)
    (evidencia.pasta / evidencia.html).write_text(
        reduzir_html(pagina.content(), segredos), encoding="utf-8"
    )
    _fotografar(pagina, evidencia.pasta / evidencia.tela, segredos)
    (evidencia.pasta / "evidencia.json").write_text(
        evidencia.model_dump_json(indent=2), encoding="utf-8"
    )
    return evidencia


def _fotografar(pagina: Page, arquivo: Path, segredos: Sequence[str]) -> None:
    """Cobre os campos de senha e qualquer lugar da tela em que a senha apareça."""
    cobrir = [pagina.locator("input[type=password]")]
    for campo in pagina.locator("input:not([type=password]), textarea").all():
        try:
            digitado = campo.input_value(timeout=500)
        except ErroDoNavegador:
            continue  # caixa de seleção e outros campos sem texto
        if any(s and s in digitado for s in segredos):
            cobrir.append(campo)
    cobrir += [pagina.get_by_text(s) for s in segredos if s]
    pagina.screenshot(path=arquivo, mask=cobrir, animations="disabled")
