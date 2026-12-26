"""O fluxo no LangGraph: rodar o robô, entender a falha, propor um conserto e testá-lo.

executar ──> fim
   │ falhou
classificar ──> escalar
   │ elemento alterado
propor ──> escalar
   │  ↑ reprovado, até 3 vezes
testar ──> escalar
   │ aprovado
  fim
"""

import logging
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
from rpa_autocorrecao.localizadores import adaptador
from rpa_autocorrecao.modelos import SemChave
from rpa_autocorrecao.modelos.base import Caso, FalhaDoModelo, Modelo, Recusada
from rpa_autocorrecao.operacao import rodar_robo
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.teste_isolado import ResultadoDoTeste, testar_conserto

logger = logging.getLogger(__name__)

MAXIMO_DE_PROPOSTAS = 3


class Tentativa(TypedDict):
    localizador: dict[str, Any] | None
    motivo: str  # explicação do modelo ou, se ele falhou, o erro
    teste: dict[str, Any] | None
    custo_usd: float | None


class Estado(TypedDict, total=False):
    """Só tipos simples, para caber nos checkpoints. Nunca tem senha, HTML nem imagem."""

    pedido: dict[str, Any]
    situacao: str
    numero: str
    evidencia: dict[str, Any]
    classe: str
    motivo: str
    tentativas: list[Tentativa]  # da falha atual


def _recusada(tentativa: Tentativa) -> Recusada:
    if tentativa["localizador"] is None:
        return Recusada(None, tentativa["motivo"])
    resultado = ResultadoDoTeste.model_validate(tentativa["teste"])
    return Recusada(adaptador.validate_python(tentativa["localizador"]), resultado.motivo)


def _depois_da_tentativa(estado: Estado) -> str:
    match estado["situacao"]:
        case "proposto":
            return "testar"
        case "testado":
            return END
        case "reprovado" if len(estado["tentativas"]) < MAXIMO_DE_PROPOSTAS:
            return "propor"
    return "escalar"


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
        return {
            "situacao": "falhou",
            "evidencia": passada.evidencia.model_dump(),
            "tentativas": [],
        }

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
            recusadas=[_recusada(t) for t in estado["tentativas"]],
        )
        tentativa: Tentativa
        try:
            resposta = self.criar_modelo().propor(caso)
        except (FalhaDoModelo, SemChave) as erro:
            logger.warning("O modelo falhou: %s", erro)
            tentativa = {
                "localizador": None,
                "motivo": f"o modelo falhou: {erro}",
                "teste": None,
                "custo_usd": None,
            }
            situacao = "sem_modelo" if isinstance(erro, SemChave) else "reprovado"
        else:
            proposta = resposta.proposta
            tentativa = {
                "localizador": (
                    proposta.localizador.model_dump() if proposta.localizador else None
                ),
                "motivo": proposta.motivo,
                "teste": None,
                "custo_usd": resposta.custo_usd,
            }
            situacao = "proposto" if proposta.localizador else "sem_candidato"
        return {"situacao": situacao, "tentativas": [*estado["tentativas"], tentativa]}

    def testar(self, estado: Estado) -> Estado:
        *anteriores, atual = estado["tentativas"]
        resultado = testar_conserto(
            self.site_url,
            localizadores.ler(self.arquivo),
            estado["evidencia"]["passo"],
            adaptador.validate_python(atual["localizador"]),
            Pedido(**estado["pedido"]),
        )
        logger.info("Teste isolado: %s", "aprovado" if resultado.aprovado else resultado.motivo)
        return {
            "situacao": "testado" if resultado.aprovado else "reprovado",
            "tentativas": [*anteriores, {**atual, "teste": resultado.model_dump()}],
        }

    def escalar(self, estado: Estado) -> Estado:
        motivo = estado["motivo"]
        match estado["situacao"]:
            case "sem_candidato":
                explicacao = estado["tentativas"][-1]["motivo"]
                motivo = f"o modelo não achou um equivalente: {explicacao}"
            case "sem_modelo":
                motivo = estado["tentativas"][-1]["motivo"]
            case "reprovado":
                motivo = f"{len(estado['tentativas'])} propostas sem sucesso"
        return {"situacao": "escalado", "motivo": motivo}

    def compilar(self, checkpoints: BaseCheckpointSaver[Any]) -> CompiledStateGraph[Any]:
        grafo = StateGraph(Estado)
        etapas: dict[str, Any] = {
            "executar": self.executar,
            "classificar": self.classificar,
            "propor": self.propor,
            "testar": self.testar,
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
        grafo.add_conditional_edges("propor", _depois_da_tentativa)
        grafo.add_conditional_edges("testar", _depois_da_tentativa)
        grafo.add_edge("escalar", END)
        return grafo.compile(checkpointer=checkpoints)
