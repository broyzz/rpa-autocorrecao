"""Inicia, pausa e retoma execuções. É usado pelo comando do robô e pela API."""

import logging
from typing import Any
from uuid import UUID

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command

from rpa_autocorrecao.fluxo import Fluxo
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.registro import EmUso, Registro

logger = logging.getLogger(__name__)


class Servico:
    def __init__(self, registro: Registro, fluxo: Fluxo) -> None:
        self.registro = registro
        self._grafo = fluxo.compilar(PostgresSaver(registro.pool))

    def rodar(self, pedido: Pedido) -> dict[str, Any]:
        """Roda o robô até concluir, escalar ou precisar de uma decisão."""
        id, criada = self.registro.abrir_execucao(pedido)
        if not criada:
            logger.info("O pedido %s já tem uma execução aberta: %s", pedido.referencia, id)
        return self.continuar(id)

    def continuar(self, id: UUID, espera_ms: int = 1000) -> dict[str, Any]:
        """Segue do último ponto gravado. Sem decisão, não faz nada."""
        config: Any = {"configurable": {"thread_id": str(id)}}
        with self.registro.exclusividade(id, espera_ms):
            while True:
                ponto = self._grafo.get_state(config)
                entrada: Any
                if not ponto.values:  # caiu antes de começar
                    execucao = self.registro.obter_execucao(id)
                    entrada = {"execucao_id": str(id), "pedido": execucao["pedido"]}
                elif ponto.interrupts:
                    conserto_id = UUID(ponto.values["conserto_id"])
                    conserto = self.registro.obter_conserto(conserto_id)
                    if conserto["situacao"] == "pendente":
                        self.registro.atualizar_execucao(id, "aguardando", ponto.values)
                        break
                    entrada = Command(resume={"aprovado": conserto["situacao"] == "aprovado"})
                elif ponto.next:  # caiu no meio de uma etapa: ela é refeita
                    logger.info("Retomando a execução %s em: %s", id, ", ".join(ponto.next))
                    entrada = None
                else:
                    self.registro.atualizar_execucao(id, ponto.values["situacao"], ponto.values)
                    break
                self.registro.atualizar_execucao(id, "em_andamento", ponto.values)
                # "sync": o ponto é gravado antes de a etapa seguinte começar.
                self._grafo.invoke(entrada, config, durability="sync")
        return self.registro.obter_execucao(id)

    def retomar_interrompidas(self) -> list[dict[str, Any]]:
        """Chamado ao iniciar. Pula as que outro processo está executando agora."""
        retomadas = []
        for id in self.registro.interrompidas():
            try:
                retomadas.append(self.continuar(id, espera_ms=100))
            except EmUso:
                logger.info("A execução %s está em uso por outro processo.", id)
            except Exception:
                logger.exception("Não foi possível retomar a execução %s", id)
        return retomadas
