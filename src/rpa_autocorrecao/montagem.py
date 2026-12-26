"""Junta as partes de acordo com a configuração."""

from collections.abc import Iterator
from contextlib import contextmanager

from rpa_autocorrecao.banco import abrir_pool, criar_tabelas
from rpa_autocorrecao.config import settings
from rpa_autocorrecao.fluxo import Fluxo
from rpa_autocorrecao.modelos import criar_modelo
from rpa_autocorrecao.publicacao import publicar
from rpa_autocorrecao.registro import Registro
from rpa_autocorrecao.servico import Servico


@contextmanager
def servico_no_ar() -> Iterator[Servico]:
    with abrir_pool(settings.database_url, settings.banco_esquema) as pool:
        criar_tabelas(pool)
        registro = Registro(pool)
        fluxo = Fluxo(
            site_url=settings.site_url.rstrip("/"),
            arquivo=settings.arquivo_localizadores,
            criar_modelo=lambda: criar_modelo(settings),
            registro=registro,
            publicar_conserto=lambda conserto: publicar(
                conserto,
                settings.arquivo_localizadores,
                settings.pasta_saidas / "consertos",
                settings.github_repositorio,
            ),
        )
        yield Servico(registro, fluxo)
