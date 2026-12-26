from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser

from rpa_autocorrecao import localizadores
from rpa_autocorrecao.localizadores import Localizadores
from rpa_autocorrecao.navegador import Permissoes, abrir_navegador
from rpa_autocorrecao.pedido import Pedido

RAIZ = Path(__file__).parent.parent
ORIGINAIS = RAIZ / "avaliacao" / "localizadores_versao_a.json"


@pytest.fixture(scope="session")
def navegador() -> Iterator[Browser]:
    """Um só por processo. O isolamento entre testes é o contexto."""
    with abrir_navegador(Permissoes.do_site("http://127.0.0.1")) as aberto:
        yield aberto


@pytest.fixture
def originais() -> Localizadores:
    """Localizadores da versão A. Não usa o da raiz, que muda quando um conserto é aprovado."""
    return localizadores.ler(ORIGINAIS)


@pytest.fixture
def pedido() -> Pedido:
    return Pedido(referencia="REF-1", cliente="Oficina A", codigo="FR-1001", quantidade=2)
