"""Abre o navegador com as permissões do robô: só os endereços da lista."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from playwright.sync_api import (
    Browser,
    BrowserContext,
    Request,
    Route,
    WebSocketRoute,
    sync_playwright,
)

from rpa_autocorrecao.config import settings

logger = logging.getLogger(__name__)


def origem(url: str) -> str:
    partes = urlsplit(url)
    return f"{partes.scheme}://{partes.netloc}".lower()


@dataclass
class Permissoes:
    """Lista de origens permitidas. Vem da configuração: nem a página nem o modelo a alteram."""

    origens: frozenset[str]
    bloqueados: list[str] = field(default_factory=list)

    @classmethod
    def do_site(cls, site_url: str) -> "Permissoes":
        return cls(frozenset(origem(u) for u in [site_url, *settings.enderecos_permitidos]))

    def permite(self, url: str) -> bool:
        return origem(url) in self.origens or url.startswith(("data:", "about:", "chrome-error:"))

    def registrar_bloqueio(self, url: str) -> None:
        # Sem a consulta (?a=b), que poderia carregar dados da página para o log.
        limpo = url.split("?")[0][:200]
        if limpo not in self.bloqueados:
            self.bloqueados.append(limpo)
            logger.warning("Acesso bloqueado, fora da lista permitida: %s", limpo)


@contextmanager
def abrir_navegador(permissoes: Permissoes) -> Iterator[Browser]:
    # Segunda barreira: o interceptador não vê redirecionamentos do servidor. Com esta regra, o
    # próprio navegador não resolve nenhum outro host, nem os escritos como IP.
    hosts = sorted({urlsplit(o).hostname or "" for o in permissoes.origens})
    regra = ", ".join(["MAP * ~NOTFOUND", *(f"EXCLUDE {h}" for h in hosts)])
    with sync_playwright() as playwright:
        navegador = playwright.chromium.launch(
            channel=settings.navegador_canal or None,
            headless=settings.headless,
            args=[f"--host-resolver-rules={regra}"],
        )
        try:
            yield navegador
        finally:
            navegador.close()


@contextmanager
def abrir_contexto(navegador: Browser, permissoes: Permissoes) -> Iterator[BrowserContext]:
    contexto = navegador.new_context(
        accept_downloads=False,
        service_workers="block",  # fariam pedidos que o interceptador não vê
        locale="pt-BR",
    )
    contexto.set_default_timeout(settings.tempo_limite_ms)

    def conferir(rota: Route) -> None:
        if permissoes.permite(rota.request.url):
            rota.continue_()
        else:
            permissoes.registrar_bloqueio(rota.request.url)
            rota.abort("blockedbyclient")

    def conferir_redirecionamento(pedido: Request) -> None:
        if pedido.redirected_from and not permissoes.permite(pedido.url):
            permissoes.registrar_bloqueio(pedido.url)

    def fechar_conexao(conexao: WebSocketRoute) -> None:
        permissoes.registrar_bloqueio(conexao.url)
        conexao.close()

    contexto.route("**/*", conferir)
    contexto.route_web_socket(
        lambda url: not permissoes.permite(url.replace("ws", "http", 1)), fechar_conexao
    )
    contexto.on("request", conferir_redirecionamento)
    try:
        yield contexto
    finally:
        contexto.close()
