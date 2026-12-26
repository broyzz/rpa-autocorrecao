"""Uma passada do robô: abre o navegador, executa e, se falhar, coleta as evidências."""

from dataclasses import dataclass

from rpa_autocorrecao.config import settings
from rpa_autocorrecao.evidencias import Evidencia, acompanhar_status, coletar
from rpa_autocorrecao.localizadores import Localizadores
from rpa_autocorrecao.navegador import Permissoes, abrir_contexto, abrir_navegador
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.robo import Execucao, FalhaNoPasso, executar


@dataclass(frozen=True)
class Passada:
    execucao: Execucao | None
    evidencia: Evidencia | None
    bloqueados: list[str]


def rodar_robo(site_url: str, localizadores: Localizadores, pedido: Pedido) -> Passada:
    permissoes = Permissoes.do_site(site_url)
    with (
        abrir_navegador(permissoes) as navegador,
        abrir_contexto(navegador, permissoes) as contexto,
    ):
        pagina = contexto.new_page()
        codigos = acompanhar_status(pagina)
        try:
            execucao = executar(pagina, site_url, localizadores, pedido)
        except FalhaNoPasso as falha:
            evidencia = coletar(pagina, falha, localizadores, codigos, permissoes.bloqueados)
            return Passada(None, evidencia, permissoes.bloqueados)
        return Passada(execucao, None, permissoes.bloqueados)


def rodar_no_site(localizadores: Localizadores, pedido: Pedido) -> Passada:
    return rodar_robo(settings.site_url, localizadores, pedido)
