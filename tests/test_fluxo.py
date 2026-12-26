from pathlib import Path
from typing import Any

import pytest
from conftest import ORIGINAIS, QUEBRAS, versao_da_quebra
from langgraph.checkpoint.memory import InMemorySaver

from rpa_autocorrecao.fluxo import Fluxo
from rpa_autocorrecao.modelos.base import Modelo
from rpa_autocorrecao.modelos.simulado import ModeloSimulado
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.site.app import site_no_ar
from rpa_autocorrecao.site.versoes import Versao, ler_versoes

CONFIG: Any = {"configurable": {"thread_id": "1"}}


def sem_modelo() -> Modelo:
    raise AssertionError("o modelo não deveria ser usado")


def rodar(versao: Versao, pedido: Pedido, criar_modelo: Any = ModeloSimulado) -> dict[str, Any]:
    with site_no_ar(versao) as url:
        grafo = Fluxo(url, ORIGINAIS, criar_modelo).compilar(InMemorySaver())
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
    assert "proposta" not in estado


def test_propoe_o_localizador_novo(pedido: Pedido, saidas: Path) -> None:
    estado = rodar(ler_versoes()["B"], pedido)
    assert estado["situacao"] == "proposto"
    assert estado["proposta"]["localizador"] == {"tipo": "css", "valor": "#confirmar-pedido"}
