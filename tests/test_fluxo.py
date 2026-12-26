from pathlib import Path
from typing import Any

import pytest
from conftest import ORIGINAIS, QUEBRAS, versao_da_quebra
from langgraph.checkpoint.memory import InMemorySaver
from modelos_de_teste import ModeloFixo, sem_modelo
from pydantic import SecretStr

from rpa_autocorrecao.config import Settings
from rpa_autocorrecao.fluxo import Fluxo
from rpa_autocorrecao.localizadores import PorCss
from rpa_autocorrecao.modelos import criar_modelo
from rpa_autocorrecao.modelos.base import FalhaDoModelo
from rpa_autocorrecao.modelos.simulado import ModeloSimulado
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.site.app import Loja, site_no_ar
from rpa_autocorrecao.site.versoes import Versao, ler_versoes

CONFIG: Any = {"configurable": {"thread_id": "1"}}
ERRADO = PorCss(tipo="css", valor="#link-cancelar")


def rodar(
    versao: Versao, pedido: Pedido, modelo: Any = ModeloSimulado, loja: Loja | None = None
) -> dict[str, Any]:
    with site_no_ar(versao, loja) as url:
        grafo = Fluxo(url, ORIGINAIS, modelo).compilar(InMemorySaver())
        return grafo.invoke({"pedido": pedido.model_dump()}, CONFIG)


def test_sem_falha_o_modelo_nao_e_usado(pedido: Pedido, saidas: Path) -> None:
    """R2."""
    estado = rodar(ler_versoes()["A"], pedido, sem_modelo)
    assert estado["situacao"] == "concluido" and estado["numero"] == "PED-00001"


@pytest.mark.parametrize("nome", ["q16", "q17", "q19"])
def test_so_propoe_quando_o_elemento_mudou(pedido: Pedido, saidas: Path, nome: str) -> None:
    """R4 e R5."""
    pedido = pedido.model_copy(update=QUEBRAS[nome].get("pedido", {}))
    estado = rodar(versao_da_quebra(nome), pedido, sem_modelo)
    assert estado["situacao"] == "escalado"
    assert estado["classe"] == QUEBRAS[nome]["classe"]
    assert estado["tentativas"] == []


def test_propoe_e_testa_o_localizador_novo(pedido: Pedido, saidas: Path) -> None:
    """R5 e R6."""
    loja = Loja()
    estado = rodar(ler_versoes()["B"], pedido, loja=loja)
    assert estado["situacao"] == "testado"
    [tentativa] = estado["tentativas"]
    assert tentativa["localizador"] == {"tipo": "css", "valor": "#confirmar-pedido"}
    assert tentativa["teste"]["verificacoes"][0] == {
        "nome": "encontra exatamente um elemento",
        "ok": True,
        "detalhe": "",
    }
    assert loja.pedidos == []


def test_no_maximo_tres_propostas(pedido: Pedido, saidas: Path) -> None:
    modelo = ModeloFixo(ERRADO, FalhaDoModelo("503"), ERRADO)
    estado = rodar(ler_versoes()["B"], pedido, lambda: modelo)
    assert estado["situacao"] == "escalado" and "3 propostas" in estado["motivo"]
    # O modelo recebe o que já foi recusado, com o motivo.
    assert [len(c.recusadas) for c in modelo.casos] == [0, 1, 2]
    assert modelo.casos[1].recusadas[0].localizador == ERRADO
    assert "enviar_pedido" in modelo.casos[1].recusadas[0].motivo


def test_modelo_que_nao_acha_equivalente_escala_na_hora(pedido: Pedido, saidas: Path) -> None:
    estado = rodar(ler_versoes()["B"], pedido, lambda: ModeloFixo(None))
    assert estado["situacao"] == "escalado" and len(estado["tentativas"]) == 1


def test_sem_chave_escala_explicando(pedido: Pedido, saidas: Path) -> None:
    configuracao = Settings(provedor="gemini", gemini_api_key=SecretStr(""))
    estado = rodar(ler_versoes()["B"], pedido, lambda: criar_modelo(configuracao))
    assert estado["situacao"] == "escalado" and "GEMINI_API_KEY" in estado["motivo"]
    assert len(estado["tentativas"]) == 1
