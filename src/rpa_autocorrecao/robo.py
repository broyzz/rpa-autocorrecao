"""O robô: uma lista fixa de passos, sem nenhuma chamada a modelo."""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

from playwright.sync_api import Error as ErroDoNavegador
from playwright.sync_api import Locator, Page, Response
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_fixed

from rpa_autocorrecao.config import settings
from rpa_autocorrecao.localizadores import Localizadores, localizar
from rpa_autocorrecao.pedido import Pedido

logger = logging.getLogger(__name__)

Acao = Literal["preencher", "clicar", "ler"]
ACEITA: dict[Acao, str] = {
    "preencher": "input:not([type=hidden], [type=submit], [type=button]), textarea",
    "clicar": "button, a[href], input[type=submit], input[type=button], [role=button]",
    "ler": "*",
}


@dataclass(frozen=True)
class Passo:
    nome: str
    acao: Acao
    elemento: str
    pagina: str  # caminho em que o passo acontece
    valor: Callable[[Pedido], str] = lambda _: ""
    destino: Callable[[Pedido], str] | None = None  # endereço esperado depois do clique


PASSOS = [
    Passo(
        "preencher_usuario",
        "preencher",
        "campo_usuario",
        "/entrar",
        valor=lambda _: settings.site_usuario,
    ),
    Passo(
        "preencher_senha",
        "preencher",
        "campo_senha",
        "/entrar",
        valor=lambda _: settings.site_senha.get_secret_value(),
    ),
    Passo("entrar", "clicar", "botao_entrar", "/entrar", destino=lambda _: r"/pecas"),
    Passo("preencher_busca", "preencher", "campo_busca", "/pecas", valor=lambda p: p.codigo),
    Passo(
        "buscar",
        "clicar",
        "botao_buscar",
        "/pecas",
        destino=lambda p: rf"/pecas\?busca={re.escape(p.codigo)}",
    ),
    Passo(
        "abrir_pedido",
        "clicar",
        "link_pedir",
        "/pecas",
        destino=lambda p: rf"/pedidos/novo\?codigo={re.escape(p.codigo)}",
    ),
    Passo("preencher_cliente", "preencher", "campo_cliente", "/pedidos/novo", lambda p: p.cliente),
    Passo(
        "preencher_quantidade",
        "preencher",
        "campo_quantidade",
        "/pedidos/novo",
        lambda p: str(p.quantidade),
    ),
    Passo(
        "preencher_referencia",
        "preencher",
        "campo_referencia",
        "/pedidos/novo",
        lambda p: p.referencia,
    ),
    Passo(
        "enviar_pedido",
        "clicar",
        "botao_enviar",
        "/pedidos/novo",
        destino=lambda _: r"/pedidos/\d+",
    ),
    Passo("ler_numero", "ler", "numero_pedido", "/pedidos/"),
]
POR_NOME = {p.nome: p for p in PASSOS}


class FalhaNoPasso(Exception):
    def __init__(self, passo: Passo, motivo: str) -> None:
        super().__init__(motivo)
        self.passo = passo
        self.motivo = motivo


@dataclass
class Execucao:
    """O que aconteceu em uma passada do robô."""

    numero: str = ""
    passos: list[str] = field(default_factory=list)
    ja_existia: bool = False


class _SiteInstavel(Exception):
    pass


@retry(
    retry=retry_if_exception_type(_SiteInstavel),
    stop=stop_after_attempt(3),
    wait=wait_fixed(0.5),
    reraise=True,
)
def _abrir(pagina: Page, url: str) -> Response | None:
    try:
        resposta = pagina.goto(url, wait_until="domcontentloaded")
    except ErroDoNavegador as erro:
        raise _SiteInstavel(_primeira_linha(erro)) from erro
    if resposta and resposta.status >= 500:
        raise _SiteInstavel(f"o site respondeu {resposta.status}")
    return resposta


def executar(
    pagina: Page,
    site_url: str,
    localizadores: Localizadores,
    pedido: Pedido,
    enviar: Callable[[Locator], None] | None = None,
) -> Execucao:
    """Cadastra o pedido.

    Sempre começa do login, porque uma sessão de navegador não sobrevive a uma queda. Antes de
    preencher o pedido, consulta a referência: se ele já existe, só lê o número. Por isso, repetir
    a execução não repete o pedido.

    `enviar` substitui o clique final. O teste isolado usa isso para não criar pedido.
    """
    execucao = Execucao()

    def fazer(passo: Passo, pagina: Page) -> str:
        texto = _fazer(pagina, passo, localizadores, pedido, enviar)
        execucao.passos.append(passo.nome)
        logger.info("%s: %s", "Passo testado" if enviar else "Passo concluído", passo.nome)
        return texto

    login, cadastro, leitura = PASSOS[:3], PASSOS[3:-1], PASSOS[-1]
    _abrir_no_passo(pagina, f"{site_url}/entrar", login[0])
    for passo in login:
        fazer(passo, pagina)

    resposta = _abrir_no_passo(
        pagina, f"{site_url}/pedidos/referencia/{pedido.referencia}", cadastro[0]
    )
    execucao.ja_existia = bool(resposta and resposta.ok)
    if not execucao.ja_existia:
        _abrir_no_passo(pagina, f"{site_url}/pecas", cadastro[0])
        for passo in cadastro:
            fazer(passo, pagina)
        if enviar:
            return execucao
    execucao.numero = fazer(leitura, pagina)
    return execucao


def _abrir_no_passo(pagina: Page, url: str, passo: Passo) -> Response | None:
    try:
        return _abrir(pagina, url)
    except _SiteInstavel as erro:
        raise FalhaNoPasso(passo, f"não abriu {urlsplit(url).path}: {erro}") from erro


def _fazer(
    pagina: Page,
    passo: Passo,
    localizadores: Localizadores,
    pedido: Pedido,
    enviar: Callable[[Locator], None] | None,
) -> str:
    alvo = localizar(pagina, localizadores[passo.elemento].localizador)
    try:
        alvo.wait_for(state="visible")
        if not alvo.evaluate("(e, seletor) => e.matches(seletor)", ACEITA[passo.acao]):
            raise FalhaNoPasso(passo, f"o elemento encontrado não serve para {passo.acao}")
        if passo.acao == "preencher":
            # A senha nunca é digitada em um campo que a mostraria na tela.
            if passo.elemento == "campo_senha" and alvo.get_attribute("type") != "password":
                raise FalhaNoPasso(passo, "o campo encontrado não é de senha")
            valor = passo.valor(pedido)
            alvo.fill(valor)
            if alvo.input_value() != valor:
                raise FalhaNoPasso(passo, "o campo não guardou o valor digitado")
            return ""
        if passo.acao == "ler":
            return _ler_numero(pagina, passo, alvo)
        if enviar and passo.nome == "enviar_pedido":
            enviar(alvo)
            return ""
        alvo.click()
        assert passo.destino
        esperado = re.compile(re.escape(_base(pagina)) + passo.destino(pedido) + r"$")
        pagina.wait_for_url(esperado, wait_until="domcontentloaded")
        return ""
    except ErroDoNavegador as erro:
        raise FalhaNoPasso(passo, _primeira_linha(erro)) from erro


def _base(pagina: Page) -> str:
    partes = urlsplit(pagina.url)
    return f"{partes.scheme}://{partes.netloc}"


def _ler_numero(pagina: Page, passo: Passo, alvo: Locator) -> str:
    texto = alvo.inner_text().strip()
    formato = re.fullmatch(r"PED-(\d{5,})", texto)
    if not formato or int(formato[1]) != int(urlsplit(pagina.url).path.rsplit("/", 1)[-1]):
        raise FalhaNoPasso(passo, "o texto encontrado não é o número deste pedido")
    return texto


def _primeira_linha(erro: ErroDoNavegador) -> str:
    return str(erro).splitlines()[0][:300]
