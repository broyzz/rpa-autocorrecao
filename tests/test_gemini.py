"""O provedor do Gemini contra respostas HTTP simuladas, no formato da documentação oficial.

Não prova que a integração com o serviço real funciona.
"""

import json
from dataclasses import replace
from functools import cache
from typing import Any

import httpx
import pytest

from rpa_autocorrecao.localizadores import PorCss, PorPapel
from rpa_autocorrecao.modelos.base import Caso, FalhaDoModelo, Recusada
from rpa_autocorrecao.modelos.gemini import INSTRUCOES, ModeloGemini, calcular_custo

NOME = "gemini-3.5-flash-lite"
CASO = Caso(
    elemento="botao_enviar",
    descricao="Botão que envia o pedido",
    acao="clicar",
    erro="não achou",
    localizador_antigo=PorCss(tipo="css", valor="#btn-enviar"),
    html='<button id="confirmar">Confirmar</button>',
    recusadas=[Recusada(PorCss(tipo="css", valor="#x"), "não serviu"), Recusada(None, "erro")],
)
ACHOU = {
    "motivo": "É o único botão de envio.",
    "encontrado": True,
    "tipo": "css",
    "papel": "button",
    "valor": "#confirmar",
}


class Servidor:
    def __init__(self, texto: str, situacao: str = "completed", status: int = 200) -> None:
        self.pedidos: list[dict[str, Any]] = []
        self._status = status
        self._corpo = {
            "id": "x",
            "status": situacao,
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": texto}]}],
            "usage": {
                "total_input_tokens": 1000,
                "total_output_tokens": 80,
                "total_thought_tokens": 20,
            },
        }

    def __call__(self, pedido: httpx.Request) -> httpx.Response:
        self.pedidos.append(json.loads(pedido.content))
        if self._status != 200:
            erro = {"error": {"message": "trecho da página", "code": self._status}}
            return httpx.Response(self._status, json=erro)
        return httpx.Response(200, json=self._corpo)


_atual: list[Any] = []


@cache
def modelo_de_teste() -> ModeloGemini:
    """Um só para todos os testes, porque criar o cliente do SDK leva mais de um segundo."""
    transporte = httpx.MockTransport(lambda pedido: _atual[0](pedido))
    return ModeloGemini("chave-falsa", NOME, httpx.Client(transport=transporte))


def propor(servidor: Any, caso: Caso = CASO) -> Any:
    _atual[:] = [servidor]
    return modelo_de_teste().propor(caso)


def test_converte_a_resposta_e_calcula_o_custo() -> None:
    resposta = propor(Servidor(json.dumps(ACHOU)))
    assert resposta.proposta.localizador == PorCss(tipo="css", valor="#confirmar")
    assert resposta.proposta.motivo == "É o único botão de envio."
    assert (resposta.tokens_entrada, resposta.tokens_saida) == (1000, 100)
    assert resposta.custo_usd == pytest.approx(0.00055)


def test_papel_e_sem_equivalente() -> None:
    papel = propor(Servidor(json.dumps(ACHOU | {"tipo": "papel", "valor": "Confirmar"})))
    assert papel.proposta.localizador == PorPapel(tipo="papel", papel="button", valor="Confirmar")
    nada = propor(Servidor(json.dumps(ACHOU | {"encontrado": False, "valor": ""})))
    assert nada.proposta.localizador is None


def test_o_que_e_enviado() -> None:
    servidor = Servidor(json.dumps(ACHOU))
    propor(servidor)
    [pedido] = servidor.pedidos
    assert pedido["store"] is False
    assert pedido["system_instruction"] == INSTRUCOES
    assert "tools" not in pedido
    [entrada] = pedido["input"]
    [parte] = entrada["content"]
    dados = json.loads(parte["text"])
    assert dados["html"] == CASO.html
    assert dados["propostas_recusadas"][0]["motivo"] == "não serviu"
    assert pedido["response_format"]["schema"]["properties"]["tipo"]["enum"]


def test_imagem_e_enviada_quando_existe() -> None:
    servidor = Servidor(json.dumps(ACHOU))
    propor(servidor, replace(CASO, tela=b"png"))
    imagem = servidor.pedidos[0]["input"][0]["content"][1]
    assert imagem == {"type": "image", "data": "cG5n", "mime_type": "image/png"}


@pytest.mark.parametrize(
    "texto",
    [
        "",
        "não é JSON",
        json.dumps(ACHOU | {"tipo": "javascript"}),
        json.dumps(ACHOU | {"valor": "xpath=//button"}),
        json.dumps(ACHOU | {"valor": ""}),
    ],
)
def test_resposta_fora_do_formato_vira_falha(texto: str) -> None:
    with pytest.raises(FalhaDoModelo, match="formato"):
        propor(Servidor(texto))


def test_resposta_incompleta_vira_falha() -> None:
    with pytest.raises(FalhaDoModelo, match="incomplete"):
        propor(Servidor(json.dumps(ACHOU), situacao="incomplete"))


@pytest.mark.parametrize("status", [400, 401, 429, 500, 503])
def test_erro_do_servico_vira_falha_sem_repetir_e_sem_vazar_texto(status: int) -> None:
    servidor = Servidor("", status=status)
    with pytest.raises(FalhaDoModelo) as erro:
        propor(servidor)
    assert len(servidor.pedidos) == 1
    assert str(status) in str(erro.value) and "página" not in str(erro.value)


def test_sem_conexao_vira_falha() -> None:
    def sem_rede(pedido: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sem rede")

    with pytest.raises(FalhaDoModelo):
        propor(sem_rede)


def test_custo_de_modelo_sem_preco_e_desconhecido() -> None:
    assert calcular_custo("outro", 1, 1) is None
