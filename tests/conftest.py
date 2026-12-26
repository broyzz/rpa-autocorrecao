"""Serviços usados pelos testes.

Com TEST_DATABASE_URL (GitHub Actions), usa um PostgreSQL real. Sem ela, usa um embutido, para
dispensar o Docker. Nunca usa o banco do .env, porque os testes apagam os dados.

Com `pytest -n`, cada processo usa o próprio esquema do PostgreSQL.
"""

import json
import os
import shutil
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from pathlib import Path

import pytest
from playwright.sync_api import Browser

from rpa_autocorrecao import localizadores, operacao
from rpa_autocorrecao.banco import Pool, abrir_pool, recriar_esquema
from rpa_autocorrecao.config import settings
from rpa_autocorrecao.fluxo import Fluxo
from rpa_autocorrecao.localizadores import Localizadores
from rpa_autocorrecao.modelos.base import Modelo
from rpa_autocorrecao.modelos.simulado import ModeloSimulado
from rpa_autocorrecao.navegador import Permissoes, abrir_navegador
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.publicacao import publicar
from rpa_autocorrecao.registro import Registro
from rpa_autocorrecao.servico import Servico
from rpa_autocorrecao.site.versoes import Versao, ler_versoes

RAIZ = Path(__file__).parent.parent
ORIGINAIS = RAIZ / "avaliacao" / "localizadores_versao_a.json"
ARQUIVO_DE_QUEBRAS = RAIZ / "avaliacao" / "quebras.json"
QUEBRAS = json.loads(ARQUIVO_DE_QUEBRAS.read_text(encoding="utf-8"))
ESQUEMA = f"testes_{os.environ.get('PYTEST_XDIST_WORKER', 'gw0')}"

CriarServico = Callable[..., Servico]


def versao_da_quebra(nome: str) -> Versao:
    return ler_versoes(ARQUIVO_DE_QUEBRAS)[nome]


@pytest.fixture(scope="session")
def navegador() -> Iterator[Browser]:
    """Um só por processo. O isolamento entre testes é o contexto."""
    with abrir_navegador(Permissoes.do_site("http://127.0.0.1")) as aberto:
        yield aberto


@pytest.fixture(scope="session")
def url_do_banco() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        import pixeltable_pgserver

        pasta = RAIZ / ".pytest_cache" / "postgres"
        pasta.parent.mkdir(exist_ok=True)
        url = str(pixeltable_pgserver.get_server(pasta, cleanup_mode="stop").get_uri())
    return url


@pytest.fixture(scope="session")
def _pool_da_sessao(url_do_banco: str) -> Iterator[Pool]:
    # São dados descartáveis: não vale esperar o disco a cada gravação.
    os.environ["PGOPTIONS"] = "-c synchronous_commit=off"
    with abrir_pool(url_do_banco, ESQUEMA) as pool:
        recriar_esquema(pool, ESQUEMA)
        yield pool


@pytest.fixture
def pool(_pool_da_sessao: Pool) -> Pool:
    with _pool_da_sessao.connection() as conexao:
        conexao.execute(
            "TRUNCATE execucoes, consertos, acessos_bloqueados,"
            " checkpoints, checkpoint_blobs, checkpoint_writes"
        )
    return _pool_da_sessao


@pytest.fixture
def originais() -> Localizadores:
    """Localizadores da versão A. Não usa o da raiz, que muda quando um conserto é aprovado."""
    return localizadores.ler(ORIGINAIS)


@pytest.fixture
def arquivo(tmp_path: Path) -> Path:
    """Cópia dos localizadores que o teste pode mudar."""
    return Path(shutil.copy(ORIGINAIS, tmp_path / "localizadores.json"))


@pytest.fixture
def pedido() -> Pedido:
    return Pedido(referencia="REF-1", cliente="Oficina A", codigo="FR-1001", quantidade=2)


@pytest.fixture
def saidas(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, navegador: Browser) -> Path:
    """Evidências em uma pasta temporária e o navegador da sessão no lugar de abrir outro."""
    monkeypatch.setattr(operacao, "abrir_navegador", lambda _: nullcontext(navegador))
    monkeypatch.setattr(settings, "pasta_saidas", tmp_path)
    monkeypatch.setattr(settings, "tempo_limite_ms", 2000)  # as falhas são esperadas
    return tmp_path


@pytest.fixture
def criar_servico(pool: Pool, saidas: Path, arquivo: Path) -> CriarServico:
    """Cada chamada equivale a um programa que acabou de iniciar: nada fica na memória."""

    def criar(url: str, modelo: Callable[[], Modelo] = ModeloSimulado) -> Servico:
        registro = Registro(pool)
        pasta = saidas / "consertos"
        fluxo = Fluxo(url, arquivo, modelo, registro, lambda c: publicar(c, arquivo, pasta))
        return Servico(registro, fluxo)

    return criar
