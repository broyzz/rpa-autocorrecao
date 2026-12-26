"""O que fica gravado: execuções, consertos, decisões e acessos bloqueados."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any
from uuid import UUID, uuid4

from psycopg.errors import LockNotAvailable
from psycopg.types.json import Jsonb

from rpa_autocorrecao.banco import Pool
from rpa_autocorrecao.pedido import Pedido


class NaoEncontrado(Exception):
    pass


class DecisaoConflitante(Exception):
    """O conserto já foi decidido de outra forma."""


class EmUso(Exception):
    """Outro processo está cuidando desta execução."""


class Registro:
    def __init__(self, pool: Pool) -> None:
        self.pool = pool

    # Execuções

    def abrir_execucao(self, pedido: Pedido) -> tuple[UUID, bool]:
        """Devolve a execução aberta deste pedido ou cria outra. O segundo valor diz se criou."""
        with self.pool.connection() as conexao:
            for _ in range(3):
                criada = conexao.execute(
                    "INSERT INTO execucoes (id, referencia, pedido) VALUES (%s, %s, %s)"
                    " ON CONFLICT (referencia) WHERE situacao IN ('em_andamento', 'aguardando')"
                    " DO NOTHING RETURNING id",
                    [uuid4(), pedido.referencia, Jsonb(pedido.model_dump())],
                ).fetchone()
                if criada:
                    return criada["id"], True
                aberta = conexao.execute(
                    "SELECT id FROM execucoes WHERE referencia = %s"
                    " AND situacao IN ('em_andamento', 'aguardando')",
                    [pedido.referencia],
                ).fetchone()
                if aberta:
                    return aberta["id"], False
        raise EmUso(f"o pedido {pedido.referencia} mudou de situação várias vezes")

    def atualizar_execucao(self, id: UUID, situacao: str, estado: dict[str, Any]) -> None:
        with self.pool.connection() as conexao:
            conexao.execute(
                "UPDATE execucoes SET situacao = %s, numero = %s, classe = %s, motivo = %s,"
                " atualizada_em = now() WHERE id = %s",
                [situacao, estado.get("numero"), estado.get("classe"), estado.get("motivo"), id],
            )

    def obter_execucao(self, id: UUID) -> dict[str, Any]:
        with self.pool.connection() as conexao:
            linha = conexao.execute("SELECT * FROM execucoes WHERE id = %s", [id]).fetchone()
            if linha is None:
                raise NaoEncontrado(f"Não existe a execução {id}.")
            consertos = conexao.execute(
                "SELECT id, passo, situacao FROM consertos WHERE execucao_id = %s"
                " ORDER BY criado_em",
                [id],
            ).fetchall()
            bloqueados = conexao.execute(
                "SELECT etapa, url, registrado_em FROM acessos_bloqueados WHERE execucao_id = %s"
                " ORDER BY id",
                [id],
            ).fetchall()
        return {**linha, "consertos": consertos, "acessos_bloqueados": bloqueados}

    def listar_execucoes(self) -> list[dict[str, Any]]:
        with self.pool.connection() as conexao:
            return conexao.execute(
                "SELECT * FROM execucoes ORDER BY criada_em DESC LIMIT 50"
            ).fetchall()

    def interrompidas(self) -> list[UUID]:
        """Execuções que uma queda deixou pela metade ou que já têm decisão para seguir."""
        with self.pool.connection() as conexao:
            linhas = conexao.execute(
                "SELECT e.id FROM execucoes e WHERE e.situacao = 'em_andamento' OR"
                " (e.situacao = 'aguardando' AND NOT EXISTS (SELECT 1 FROM consertos c"
                "   WHERE c.execucao_id = e.id AND c.situacao = 'pendente'))"
                " ORDER BY e.criada_em"
            ).fetchall()
        return [linha["id"] for linha in linhas]

    @contextmanager
    def exclusividade(self, id: UUID, espera_ms: int) -> Iterator[None]:
        """Só um processo cuida de cada execução. O PostgreSQL solta a trava se ele cair."""
        chave = id.int % 2**63
        with self.pool.connection() as conexao:
            conexao.execute("SELECT set_config('lock_timeout', %s, false)", [f"{espera_ms}ms"])
            try:
                conexao.execute("SELECT pg_advisory_lock(%s)", [chave])
            except LockNotAvailable as erro:
                raise EmUso(f"a execução {id} está em uso por outro processo") from erro
            finally:
                conexao.execute("RESET lock_timeout")
            try:
                yield
            finally:
                conexao.execute("SELECT pg_advisory_unlock(%s)", [chave])

    def registrar_bloqueios(self, execucao: UUID, etapa: str, urls: Sequence[str]) -> None:
        with self.pool.connection() as conexao:
            for url in urls:
                conexao.execute(
                    "INSERT INTO acessos_bloqueados (execucao_id, etapa, url) VALUES (%s, %s, %s)",
                    [execucao, etapa, url],
                )

    # Consertos

    def criar_conserto(self, dados: dict[str, Any]) -> None:
        """Repetir com o mesmo id, depois de uma queda, não cria outro."""
        with self.pool.connection() as conexao:
            conexao.execute(
                "INSERT INTO consertos (id, execucao_id, passo, elemento, antes, depois, motivo,"
                " teste, propostas, modelo, custo_usd, evidencia_id)"
                " VALUES (%(id)s, %(execucao_id)s, %(passo)s, %(elemento)s, %(antes)s, %(depois)s,"
                " %(motivo)s, %(teste)s, %(propostas)s, %(modelo)s, %(custo_usd)s,"
                " %(evidencia_id)s) ON CONFLICT (id) DO NOTHING",
                {n: Jsonb(v) if isinstance(v, dict) else v for n, v in dados.items()},
            )

    def obter_conserto(self, id: UUID) -> dict[str, Any]:
        with self.pool.connection() as conexao:
            linha = conexao.execute("SELECT * FROM consertos WHERE id = %s", [id]).fetchone()
        if linha is None:
            raise NaoEncontrado(f"Não existe o conserto {id}.")
        return linha

    def listar_consertos(self, situacao: str | None = None) -> list[dict[str, Any]]:
        with self.pool.connection() as conexao:
            return conexao.execute(
                "SELECT * FROM consertos WHERE %(s)s::text IS NULL OR situacao = %(s)s"
                " ORDER BY criado_em DESC LIMIT 50",
                {"s": situacao},
            ).fetchall()

    def decidir(self, id: UUID, aprovado: bool, comentario: str) -> dict[str, Any]:
        """Grava a decisão. Repetir a mesma não muda nada; a contrária é recusada."""
        with self.pool.connection() as conexao:
            decidido = conexao.execute(
                "UPDATE consertos SET situacao = %s, comentario = %s, decidido_em = now()"
                " WHERE id = %s AND situacao = 'pendente' RETURNING *",
                ["aprovado" if aprovado else "recusado", comentario, id],
            ).fetchone()
        if decidido:
            return decidido
        conserto = self.obter_conserto(id)
        if (conserto["situacao"] == "recusado") == aprovado:
            raise DecisaoConflitante(f"O conserto já está {conserto['situacao']}.")
        return conserto

    def registrar_publicacao(self, id: UUID, onde: str) -> None:
        with self.pool.connection() as conexao:
            conexao.execute("UPDATE consertos SET publicacao = %s WHERE id = %s", [onde, id])

    def marcar_conserto(self, id: UUID, situacao: str) -> None:
        with self.pool.connection() as conexao:
            conexao.execute("UPDATE consertos SET situacao = %s WHERE id = %s", [situacao, id])
