"""R2 e R8 com processos de verdade, encerrados à força."""

import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import ESQUEMA, ORIGINAIS, RAIZ

from rpa_autocorrecao.banco import Pool
from rpa_autocorrecao.site.app import Loja, site_no_ar
from rpa_autocorrecao.site.versoes import ler_versoes

TOKEN = {"Authorization": "Bearer aprovador-dos-testes"}
Ambiente = Callable[[str], dict[str, str]]


@pytest.fixture
def ambiente(pool: Pool, url_do_banco: str, arquivo: Path, tmp_path: Path) -> Ambiente:
    def montar(site_url: str) -> dict[str, str]:
        return {
            **os.environ,
            "PYTHONIOENCODING": "utf-8",
            "DATABASE_URL": url_do_banco,
            "BANCO_ESQUEMA": ESQUEMA,
            "SITE_URL": site_url,
            "ARQUIVO_LOCALIZADORES": str(arquivo),
            "PASTA_SAIDAS": str(tmp_path),
            "PROVEDOR": "simulado",
            "APROVADOR_TOKEN": "aprovador-dos-testes",
        }

    return montar


def rodar(ambiente: dict[str, str], *argumentos: str, antes: str = "") -> Any:
    codigo = f"{antes}\nfrom rpa_autocorrecao.main import main\nmain()"
    return subprocess.run(
        [sys.executable, "-c", codigo, *argumentos],
        env=ambiente,
        cwd=RAIZ,
        capture_output=True,
        encoding="utf-8",
        timeout=90,
    )


PEDIDO = ("--pedido", str(RAIZ / "pedido.json"))


@contextmanager
def api(ambiente: dict[str, str]) -> Iterator[str]:
    """Sobe a API em outro processo e a encerra à força, sem chance de salvar nada."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]
    comando = ["-m", "uvicorn", "rpa_autocorrecao.api:app", "--port", str(porta)]
    processo = subprocess.Popen([sys.executable, *comando], env=ambiente, cwd=RAIZ)
    url = f"http://127.0.0.1:{porta}"
    try:
        esperar(lambda: _responde(url))
        yield url
    finally:
        processo.kill()
        processo.wait()


def _responde(url: str) -> bool:
    try:
        return httpx.get(f"{url}/consertos").is_success
    except httpx.TransportError:
        return False


def esperar(condicao: Callable[[], Any], limite: float = 60) -> Any:
    fim = time.monotonic() + limite
    while time.monotonic() < fim:
        if resultado := condicao():
            return resultado
        time.sleep(0.2)
    raise AssertionError("não aconteceu dentro do tempo")


def test_comando_cadastra_sem_carregar_nenhum_modelo(ambiente: Ambiente) -> None:
    """R2."""
    loja = Loja()
    conferir = (
        "import atexit, sys\n"
        "atexit.register(lambda: print('SDK carregado:', 'google.genai' in sys.modules))"
    )
    with site_no_ar(ler_versoes()["A"], loja) as url:
        resultado = rodar(ambiente(url), *PEDIDO, antes=conferir)
    assert resultado.returncode == 0, resultado.stderr
    assert "PED-00001" in resultado.stdout and "SDK carregado: False" in resultado.stdout
    assert len(loja.pedidos) == 1


def test_programa_encerrado_durante_a_espera_continua_do_mesmo_ponto(
    ambiente: Ambiente, arquivo: Path
) -> None:
    """R7 e R8: pausa, API morta durante a espera, API nova, aprovação e fim do pedido."""
    loja = Loja()
    with site_no_ar(ler_versoes()["B"], loja) as url:
        dados = ambiente(url)
        resultado = rodar(dados, *PEDIDO)
        assert resultado.returncode == 3, resultado.stderr
        with api(dados) as primeira:
            [conserto] = httpx.get(f"{primeira}/consertos", params={"situacao": "pendente"}).json()
        assert arquivo.read_bytes() == ORIGINAIS.read_bytes() and loja.pedidos == []

        with api(dados) as segunda:
            caminho = f"{segunda}/consertos/{conserto['id']}"
            assert httpx.get(caminho).json() == conserto
            decisao = httpx.post(
                f"{caminho}/decisao", json={"aprovado": True, "comentario": "ok"}, headers=TOKEN
            )
            assert decisao.status_code == 200, decisao.text
            execucao = f"{segunda}/execucoes/{conserto['execucao_id']}"
            esperar(lambda: httpx.get(execucao).json()["situacao"] == "concluido")
            assert httpx.get(caminho).json()["situacao"] == "aplicado"
    assert len(loja.pedidos) == 1


def test_decisao_gravada_antes_da_queda_e_cumprida_ao_voltar(
    ambiente: Ambiente, pool: Pool
) -> None:
    loja = Loja()
    with site_no_ar(ler_versoes()["B"], loja) as url:
        dados = ambiente(url)
        assert rodar(dados, *PEDIDO).returncode == 3
        with pool.connection() as conexao:  # como se a API caísse logo depois de gravar
            conexao.execute("UPDATE consertos SET situacao = 'aprovado'")
        resultado = rodar(dados, "--retomar")
    assert resultado.returncode == 0, resultado.stderr
    assert "PED-00001" in resultado.stdout and len(loja.pedidos) == 1


def test_queda_logo_depois_de_criar_o_pedido_nao_o_repete(ambiente: Ambiente) -> None:
    """R8, no pior momento: o site já criou o pedido e o robô ainda não gravou nada."""
    loja = Loja()
    cair = (
        "import os\n"
        "from rpa_autocorrecao import fluxo\n"
        "original = fluxo.rodar_robo\n"
        "fluxo.rodar_robo = lambda *a: (original(*a), os._exit(9))"
    )
    with site_no_ar(ler_versoes()["A"], loja) as url:
        dados = ambiente(url)
        assert rodar(dados, *PEDIDO, antes=cair).returncode == 9
        assert len(loja.pedidos) == 1
        resultado = rodar(dados, "--retomar")
    assert resultado.returncode == 0, resultado.stderr
    assert "PED-00001" in resultado.stdout and len(loja.pedidos) == 1
