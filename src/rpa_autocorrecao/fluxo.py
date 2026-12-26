"""O fluxo no LangGraph: rodar o robô, entender a falha e propor um conserto.

executar ──> fim
   │ falhou
classificar ──> escalar
   │ elemento alterado
propor ──> escalar
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from rpa_autocorrecao import localizadores
from rpa_autocorrecao.classificacao import classificar
from rpa_autocorrecao.evidencias import Evidencia
from rpa_autocorrecao.modelos.base import Caso, Modelo
from rpa_autocorrecao.operacao import rodar_robo
from rpa_autocorrecao.pedido import Pedido


class Estado(TypedDict, total=False):
    """Só tipos simples, para caber nos checkpoints. Nunca tem senha, HTML nem imagem."""

    pedido: dict[str, Any]
    situacao: str
    numero: str
    evidencia: dict[str, Any]
    classe: str
    motivo: str
    proposta: dict[str, Any]


@dataclass(frozen=True)
class Fluxo:
    site_url: str
    arquivo: Path  # o único arquivo que um conserto pode mudar
    criar_modelo: Callable[[], Modelo]  # chamado só quando há o que consertar

    def executar(self, estado: Estado) -> Estado:
        passada = rodar_robo(
            self.site_url, localizadores.ler(self.arquivo), Pedido(**estado["pedido"])
        )
        if passada.execucao:
            return {"situacao": "concluido", "numero": passada.execucao.numero}
        assert passada.evidencia
        return {"situacao": "falhou", "evidencia": passada.evidencia.model_dump()}

    def classificar(self, estado: Estado) -> Estado:
        classe, motivo = classificar(Evidencia(**estado["evidencia"]))
        return {"classe": classe, "motivo": motivo}

    def propor(self, estado: Estado) -> Estado:
        evidencia = Evidencia(**estado["evidencia"])
        entrada = localizadores.ler(self.arquivo)[evidencia.elemento]
        caso = Caso(
            elemento=evidencia.elemento,
            descricao=entrada.descricao,
            acao=evidencia.acao,
            erro=evidencia.erro,
            localizador_antigo=entrada.localizador,
            html=evidencia.ler_html(),
        )
        proposta = self.criar_modelo().propor(caso).proposta
        return {
            "situacao": "proposto" if proposta.localizador else "falhou",
            "motivo": proposta.motivo,
            "proposta": proposta.model_dump(),
        }

    def escalar(self, estado: Estado) -> Estado:
        return {"situacao": "escalado"}

    def compilar(self, checkpoints: BaseCheckpointSaver[Any]) -> CompiledStateGraph[Any]:
        grafo = StateGraph(Estado)
        etapas: dict[str, Any] = {
            "executar": self.executar,
            "classificar": self.classificar,
            "propor": self.propor,
            "escalar": self.escalar,
        }
        for nome, etapa in etapas.items():
            grafo.add_node(nome, etapa)
        grafo.add_edge(START, "executar")
        grafo.add_conditional_edges(
            "executar", lambda e: END if e["situacao"] == "concluido" else "classificar"
        )
        grafo.add_conditional_edges(
            "classificar",
            lambda e: "propor" if e["classe"] == "elemento_alterado" else "escalar",
        )
        grafo.add_conditional_edges(
            "propor", lambda e: END if e["situacao"] == "proposto" else "escalar"
        )
        grafo.add_edge("escalar", END)
        return grafo.compile(checkpointer=checkpoints)
