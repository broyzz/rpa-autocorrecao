from rpa_autocorrecao.localizadores import PorCss
from rpa_autocorrecao.modelos.base import Caso, Recusada
from rpa_autocorrecao.modelos.simulado import ModeloSimulado

HTML = """<form><label for="x1">Código</label><input id="x1" type="text">
<button id="b-buscar">Buscar peça</button><button>Limpar busca</button></form>"""


def caso(**mudancas: object) -> Caso:
    dados = {
        "elemento": "botao_buscar",
        "descricao": "Botão que busca a peça",
        "acao": "clicar",
        "erro": "não achou",
        "localizador_antigo": PorCss(tipo="css", valor="#btn-buscar"),
        "html": HTML,
    }
    return Caso(**(dados | mudancas))  # type: ignore[arg-type]


def test_escolhe_o_elemento_com_mais_palavras_em_comum() -> None:
    localizador = ModeloSimulado().propor(caso()).proposta.localizador
    assert localizador == PorCss(tipo="css", valor="#b-buscar")


def test_nao_repete_proposta_recusada() -> None:
    recusada = Recusada(PorCss(tipo="css", valor="#b-buscar"), "não serviu")
    localizador = ModeloSimulado().propor(caso(recusadas=[recusada])).proposta.localizador
    assert localizador and localizador.valor == "Limpar busca"


def test_usa_o_rotulo_do_campo() -> None:
    proposta = (
        ModeloSimulado()
        .propor(caso(elemento="campo_codigo", descricao="Campo do código", acao="preencher"))
        .proposta
    )
    assert proposta.localizador == PorCss(tipo="css", valor="#x1")


def test_desiste_sem_candidato() -> None:
    assert ModeloSimulado().propor(caso(html="<p>vazia</p>")).proposta.localizador is None
