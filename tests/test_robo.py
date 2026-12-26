import json
import os
import subprocess
import sys

import pytest
from conftest import ORIGINAIS, RAIZ
from playwright.sync_api import Browser

from rpa_autocorrecao.localizadores import Localizadores, PorCss, trocar
from rpa_autocorrecao.navegador import Permissoes, abrir_contexto
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.robo import PASSOS, Execucao, FalhaNoPasso, executar
from rpa_autocorrecao.site.app import Loja, site_no_ar
from rpa_autocorrecao.site.versoes import Mudancas, ler_versoes, montar_versao

QUEBRAS = json.loads((RAIZ / "avaliacao" / "quebras.json").read_text(encoding="utf-8"))


def rodar(navegador: Browser, url: str, originais: Localizadores, pedido: Pedido) -> Execucao:
    contexto = abrir_contexto(navegador, Permissoes.do_site(url))
    contexto.set_default_timeout(1000)  # as páginas são locais e a falha é esperada
    try:
        return executar(contexto.new_page(), url, originais, pedido)
    finally:
        contexto.close()


def test_cria_o_pedido_e_nao_repete(
    navegador: Browser, originais: Localizadores, pedido: Pedido
) -> None:
    loja = Loja()
    with site_no_ar(montar_versao(Mudancas()), loja) as url:
        primeira = rodar(navegador, url, originais, pedido)
        assert primeira.numero == "PED-00001"
        assert primeira.passos == [p.nome for p in PASSOS]
        segunda = rodar(navegador, url, originais, pedido)
    assert segunda.numero == "PED-00001" and segunda.ja_existia
    assert loja.pedidos == [{"numero": 1, **pedido.model_dump()}]


def test_nao_digita_a_senha_em_campo_visivel(
    navegador: Browser, originais: Localizadores, pedido: Pedido
) -> None:
    trocados = trocar(originais, "campo_senha", PorCss(tipo="css", valor="#usuario"))
    with (
        site_no_ar(montar_versao(Mudancas())) as url,
        pytest.raises(FalhaNoPasso, match="não é de senha"),
    ):
        rodar(navegador, url, trocados, pedido)


@pytest.mark.parametrize(
    ("versao", "passo"),
    [
        ("B", "enviar_pedido"),
        ("C", "preencher_usuario"),
        ("D", "buscar"),
        ("E", "ler_numero"),
    ],
)
def test_versoes_quebradas_param_em_um_passo_conhecido(
    navegador: Browser, originais: Localizadores, pedido: Pedido, versao: str, passo: str
) -> None:
    """R1."""
    loja = Loja()
    with (
        site_no_ar(ler_versoes()[versao], loja) as url,
        pytest.raises(FalhaNoPasso) as falha,
    ):
        rodar(navegador, url, originais, pedido)
    assert falha.value.passo.nome == passo
    # Só a versão E falha depois de o pedido existir.
    assert len(loja.pedidos) == (1 if versao == "E" else 0)


@pytest.mark.parametrize("nome", QUEBRAS)
def test_cada_quebra_da_avaliacao_falha_no_passo_previsto(
    navegador: Browser, originais: Localizadores, pedido: Pedido, nome: str
) -> None:
    quebra = QUEBRAS[nome]
    pedido = pedido.model_copy(update=quebra.get("pedido", {}))
    with (
        site_no_ar(ler_versoes(RAIZ / "avaliacao" / "quebras.json")[nome]) as url,
        pytest.raises(FalhaNoPasso) as falha,
    ):
        rodar(navegador, url, originais, pedido)
    assert falha.value.passo.nome == quebra["passo"]


def test_conjunto_tem_20_quebras_e_5_nao_consertaveis() -> None:
    assert len(QUEBRAS) == 20
    assert sum(not q["consertavel"] for q in QUEBRAS.values()) == 5


def test_comando_cadastra_sem_carregar_nenhum_modelo() -> None:
    """R2. Em outro processo, para conferir também o que foi importado."""
    loja = Loja()
    codigo = (
        "import sys; from rpa_autocorrecao.main import main; main();"
        "assert not [m for m in sys.modules if m.startswith('google.genai')]"
    )
    with site_no_ar(montar_versao(Mudancas()), loja) as url:
        resultado = subprocess.run(
            [sys.executable, "-c", codigo, "--pedido", str(RAIZ / "pedido.json")],
            env=_ambiente(SITE_URL=url, ARQUIVO_LOCALIZADORES=str(ORIGINAIS)),
            capture_output=True,
            text=True,
            timeout=60,
        )
    assert resultado.returncode == 0, resultado.stderr
    assert "PED-00001" in resultado.stdout
    assert len(loja.pedidos) == 1


def _ambiente(**extras: str) -> dict[str, str]:
    return {**os.environ, "PYTHONIOENCODING": "utf-8", **extras}
