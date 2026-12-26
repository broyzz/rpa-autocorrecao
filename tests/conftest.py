import json
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path

import pytest
from playwright.sync_api import Browser

from rpa_autocorrecao import localizadores, operacao
from rpa_autocorrecao.config import settings
from rpa_autocorrecao.localizadores import Localizadores
from rpa_autocorrecao.navegador import Permissoes, abrir_navegador
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.site.versoes import Versao, ler_versoes

RAIZ = Path(__file__).parent.parent
ORIGINAIS = RAIZ / "avaliacao" / "localizadores_versao_a.json"
ARQUIVO_DE_QUEBRAS = RAIZ / "avaliacao" / "quebras.json"
QUEBRAS = json.loads(ARQUIVO_DE_QUEBRAS.read_text(encoding="utf-8"))


def versao_da_quebra(nome: str) -> Versao:
    return ler_versoes(ARQUIVO_DE_QUEBRAS)[nome]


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


@pytest.fixture
def saidas(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, navegador: Browser) -> Path:
    """Evidências em uma pasta temporária e o navegador da sessão no lugar de abrir outro."""
    monkeypatch.setattr(operacao, "abrir_navegador", lambda _: nullcontext(navegador))
    monkeypatch.setattr(settings, "pasta_saidas", tmp_path)
    monkeypatch.setattr(settings, "tempo_limite_ms", 1000)  # as falhas são esperadas
    return tmp_path
