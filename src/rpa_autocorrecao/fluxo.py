"""O fluxo no LangGraph: rodar o robô, entender a falha, consertar com aprovação e continuar.

executar ──> fim, se deu certo
classificar ──> escalar, se o elemento não mudou
propor ──> escalar, depois de 3 propostas sem sucesso
testar ──> propor, se foi reprovada
pedir_aprovacao
aguardar ──> recusar, se a pessoa recusou
aplicar
publicar ──> executar, para continuar o pedido

O fluxo pausa em `aguardar`. O programa pode ser encerrado ali e em qualquer outro ponto.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict
from uuid import UUID, uuid5

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from rpa_autocorrecao import localizadores
from rpa_autocorrecao.classificacao import classificar
from rpa_autocorrecao.evidencias import Evidencia
from rpa_autocorrecao.localizadores import LocalizadorMudou, adaptador
from rpa_autocorrecao.modelos import SemChave
from rpa_autocorrecao.modelos.base import Caso, FalhaDoModelo, Modelo, Recusada
from rpa_autocorrecao.operacao import rodar_robo
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.registro import Registro
from rpa_autocorrecao.teste_isolado import ResultadoDoTeste, testar_conserto

logger = logging.getLogger(__name__)

MAXIMO_DE_PROPOSTAS = 3


class Tentativa(TypedDict):
    localizador: dict[str, Any] | None
    motivo: str  # explicação do modelo ou, se ele falhou, o erro
    teste: dict[str, Any] | None
    modelo: str
    custo_usd: float | None


class Estado(TypedDict, total=False):
    """Só tipos simples, para caber nos checkpoints. Nunca tem senha, HTML nem imagem."""

    execucao_id: str
    pedido: dict[str, Any]
    situacao: str
    numero: str
    evidencia: dict[str, Any]
    classe: str
    motivo: str
    tentativas: list[Tentativa]  # da falha atual
    conserto_id: str
    consertados: list[str]  # elementos já consertados nesta execução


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
            return "pedir_aprovacao"
        case "reprovado" if len(estado["tentativas"]) < MAXIMO_DE_PROPOSTAS:
            return "propor"
    return "escalar"


@dataclass(frozen=True)
class Fluxo:
    site_url: str
    arquivo: Path  # o único arquivo que um conserto pode mudar
    criar_modelo: Callable[[], Modelo]  # chamado só quando há o que consertar
    registro: Registro
    publicar_conserto: Callable[[dict[str, Any]], str]  # devolve onde ficou

    def executar(self, estado: Estado) -> Estado:
        passada = rodar_robo(
            self.site_url, localizadores.ler(self.arquivo), Pedido(**estado["pedido"])
        )
        self.registro.registrar_bloqueios(UUID(estado["execucao_id"]), "robo", passada.bloqueados)
        if passada.execucao:
            return {"situacao": "concluido", "numero": passada.execucao.numero, "motivo": ""}
        assert passada.evidencia
        return {
            "situacao": "falhou",
            "evidencia": passada.evidencia.model_dump(),
            "tentativas": [],
        }

    def classificar(self, estado: Estado) -> Estado:
        evidencia = Evidencia(**estado["evidencia"])
        classe, motivo = classificar(evidencia)
        if evidencia.elemento in estado.get("consertados", []):
            classe, motivo = "causa_desconhecida", "o conserto aprovado não resolveu a falha"
        logger.info("Falha em %s: %s (%s)", evidencia.passo, classe, motivo)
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
            # A imagem custa mais tokens. Só vai se o HTML não bastou na primeira proposta.
            tela=evidencia.ler_tela() if estado["tentativas"] else None,
        )
        tentativa: Tentativa
        try:
            modelo = self.criar_modelo()
            resposta = modelo.propor(caso)
        except (FalhaDoModelo, SemChave) as erro:
            logger.warning("O modelo falhou: %s", erro)
            tentativa = {
                "localizador": None,
                "motivo": f"o modelo falhou: {erro}",
                "teste": None,
                "modelo": "",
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
                "modelo": modelo.nome,
                "custo_usd": resposta.custo_usd,
            }
            if proposta.localizador:
                situacao = "proposto"
            else:  # sem candidato só no HTML: tenta mais uma vez, com a imagem
                situacao = "sem_candidato" if caso.tela else "reprovado"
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
        self.registro.registrar_bloqueios(
            UUID(estado["execucao_id"]), "teste", resultado.bloqueados
        )
        logger.info("Teste isolado: %s", "aprovado" if resultado.aprovado else resultado.motivo)
        return {
            "situacao": "testado" if resultado.aprovado else "reprovado",
            "tentativas": [*anteriores, {**atual, "teste": resultado.model_dump()}],
        }

    def pedir_aprovacao(self, estado: Estado) -> Estado:
        evidencia = Evidencia(**estado["evidencia"])
        aprovada = estado["tentativas"][-1]
        # Vem da evidência: se uma queda repetir esta etapa, o id é o mesmo.
        id = str(uuid5(UUID(evidencia.id), "conserto"))
        custos = [t["custo_usd"] for t in estado["tentativas"] if t["custo_usd"] is not None]
        antes = localizadores.ler(self.arquivo)[evidencia.elemento].localizador
        self.registro.criar_conserto(
            {
                "id": id,
                "execucao_id": estado["execucao_id"],
                "passo": evidencia.passo,
                "elemento": evidencia.elemento,
                "antes": antes.model_dump(),
                "depois": aprovada["localizador"],
                "motivo": aprovada["motivo"],
                "teste": aprovada["teste"],
                "propostas": len(estado["tentativas"]),
                "modelo": aprovada["modelo"],
                "custo_usd": sum(custos) if custos else None,
                "evidencia_id": evidencia.id,
            }
        )
        return {"situacao": "aguardando", "conserto_id": id}

    def aguardar(self, estado: Estado) -> Estado:
        """Pausa. Quem decide é uma pessoa, pela API. O modelo não tem como chegar aqui."""
        decisao = interrupt({"conserto_id": estado["conserto_id"]})
        return {"situacao": "aprovado" if decisao["aprovado"] is True else "recusado"}

    def aplicar(self, estado: Estado) -> Estado:
        conserto = self.registro.obter_conserto(UUID(estado["conserto_id"]))
        elemento = conserto["elemento"]
        try:
            texto = localizadores.trocar_no_texto(
                self.arquivo.read_text(encoding="utf-8"),
                elemento,
                adaptador.validate_python(conserto["antes"]),
                adaptador.validate_python(conserto["depois"]),
            )
        except LocalizadorMudou as erro:
            self.registro.marcar_conserto(conserto["id"], "nao_aplicado")
            return {"situacao": "nao_aplicado", "motivo": str(erro)}
        localizadores.gravar(self.arquivo, texto)
        self.registro.marcar_conserto(conserto["id"], "aplicado")
        logger.info("Conserto aplicado: %s", elemento)
        return {
            "situacao": "aplicado",
            "consertados": [*estado.get("consertados", []), elemento],
        }

    def publicar(self, estado: Estado) -> Estado:
        id = UUID(estado["conserto_id"])
        onde = self.publicar_conserto(self.registro.obter_conserto(id))
        self.registro.registrar_publicacao(id, onde)
        logger.info("Conserto publicado em %s", onde)
        return {}

    def recusar(self, estado: Estado) -> Estado:
        comentario = self.registro.obter_conserto(UUID(estado["conserto_id"]))["comentario"]
        return {"situacao": "recusado", "motivo": f"conserto recusado: {comentario or '-'}"}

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
            "pedir_aprovacao": self.pedir_aprovacao,
            "aguardar": self.aguardar,
            "aplicar": self.aplicar,
            "publicar": self.publicar,
            "recusar": self.recusar,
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
        grafo.add_edge("pedir_aprovacao", "aguardar")
        grafo.add_conditional_edges(
            "aguardar", lambda e: "aplicar" if e["situacao"] == "aprovado" else "recusar"
        )
        grafo.add_conditional_edges(
            "aplicar", lambda e: "publicar" if e["situacao"] == "aplicado" else "escalar"
        )
        grafo.add_edge("publicar", "executar")
        grafo.add_edge("recusar", END)
        grafo.add_edge("escalar", END)
        return grafo.compile(checkpointer=checkpoints)
