import pytest
from conftest import QUEBRAS, versao_da_quebra
from playwright.sync_api import Browser

from rpa_autocorrecao.localizadores import Localizadores, PorCss, trocar
from rpa_autocorrecao.navegador import Permissoes, abrir_contexto
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.robo import PASSOS, Execucao, FalhaNoPasso, executar
from rpa_autocorrecao.site.app import Loja, site_no_ar
from rpa_autocorrecao.site.versoes import Mudancas, ler_versoes, montar_versao


def rodar(navegador: Browser, url: str, originais: Localizadores, pedido: Pedido) -> Execucao:
    with abrir_contexto(navegador, Permissoes.do_site(url)) as contexto:
        contexto.set_default_timeout(1000)  # as páginas são locais e a falha é esperada
        return executar(contexto.new_page(), url, originais, pedido)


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
        site_no_ar(versao_da_quebra(nome)) as url,
        pytest.raises(FalhaNoPasso) as falha,
    ):
        rodar(navegador, url, originais, pedido)
    assert falha.value.passo.nome == quebra["passo"]


def test_conjunto_tem_20_quebras_e_5_nao_consertaveis() -> None:
    assert len(QUEBRAS) == 20
    assert sum(not q["consertavel"] for q in QUEBRAS.values()) == 5
