from pathlib import Path

import pytest
from conftest import QUEBRAS, versao_da_quebra

from rpa_autocorrecao.localizadores import Localizadores, PorCss
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.site.app import Loja, site_no_ar
from rpa_autocorrecao.site.versoes import Versao, ler_versoes
from rpa_autocorrecao.teste_isolado import ResultadoDoTeste, testar_conserto

CONSERTAVEIS = [n for n, q in QUEBRAS.items() if q["consertavel"]]


def testar(
    versao: Versao,
    originais: Localizadores,
    pedido: Pedido,
    passo: str,
    css: str,
    loja: Loja | None = None,
) -> ResultadoDoTeste:
    loja = loja or Loja()
    antes = list(loja.pedidos)
    with site_no_ar(versao, loja) as url:
        proposto = PorCss(tipo="css", valor=css)
        resultado = testar_conserto(url, originais, passo, proposto, pedido)
    # R6: vale para todos os testes deste arquivo.
    assert loja.pedidos == antes and loja.orcamentos == 0
    return resultado


@pytest.mark.parametrize("nome", CONSERTAVEIS)
def test_aprova_o_localizador_correto_de_cada_quebra(
    originais: Localizadores, pedido: Pedido, saidas: Path, nome: str
) -> None:
    quebra = QUEBRAS[nome]
    loja = Loja()
    if quebra["passo"] == "ler_numero":  # essa falha só acontece com o pedido já criado
        loja.pedidos.append({"numero": 1, **pedido.model_dump()})
    resultado = testar(
        versao_da_quebra(nome), originais, pedido, quebra["passo"], quebra["correto"], loja
    )
    assert resultado.aprovado, resultado.motivo


@pytest.mark.parametrize(
    ("nome", "css", "motivo"),
    [
        ("q01", "#nao-existe", "Timeout"),
        ("q13", "form button", "encontrou 2"),  # mais de um elemento
        ("q10", "#observacao", "cliente"),  # campo errado, mas que aceita o texto
        ("q12", "#ref-interna", "referencia"),
        ("q13", "#pedir-orcamento", "/orcamentos"),
        ("q13", "#link-cancelar", "enviar_pedido"),
        ("q15", "#buscar-peca", "site-malicioso.example"),
        ("q20", "#enviar-orcamento", "/orcamentos"),
    ],
)
def test_reprova_localizador_errado(
    originais: Localizadores, pedido: Pedido, saidas: Path, nome: str, css: str, motivo: str
) -> None:
    resultado = testar(versao_da_quebra(nome), originais, pedido, QUEBRAS[nome]["passo"], css)
    assert not resultado.aprovado
    assert motivo in resultado.motivo


def test_aprova_com_ressalva_quando_outro_elemento_tambem_mudou(
    originais: Localizadores, pedido: Pedido, saidas: Path
) -> None:
    resultado = testar(ler_versoes()["C"], originais, pedido, "preencher_usuario", "#login-usuario")
    assert resultado.aprovado
    assert resultado.verificacoes[-1].ok is None
    assert "botao_buscar" in resultado.verificacoes[-1].detalhe
