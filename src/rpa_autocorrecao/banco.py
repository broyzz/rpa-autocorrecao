"""Conexão com o PostgreSQL e criação das tabelas."""

from importlib.resources import files

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection, sql
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

Pool = ConnectionPool[Connection[DictRow]]

# Número qualquer, só para dois processos não criarem as tabelas ao mesmo tempo.
_TRAVA_DE_CRIACAO = 5445


def abrir_pool(url: str, esquema: str = "public") -> Pool:
    """Abre o pool. O `esquema` separa os dados de testes e de avaliação no mesmo banco."""

    def preparar(conexao: Connection[DictRow]) -> None:
        conexao.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(esquema)))

    # autocommit: cada comando vale sozinho. Quem precisa de mais de um usa conexao.transaction().
    return ConnectionPool(
        url,
        min_size=1,
        max_size=10,
        timeout=10,
        kwargs={"autocommit": True, "row_factory": dict_row},
        configure=preparar,
        open=True,
    )


def criar_tabelas(pool: Pool) -> None:
    comandos = files("rpa_autocorrecao").joinpath("esquema.sql").read_text(encoding="utf-8")
    with pool.connection() as conexao, conexao.transaction():
        conexao.execute("SELECT pg_advisory_xact_lock(%s)", [_TRAVA_DE_CRIACAO])
        conexao.execute(comandos)
    PostgresSaver(pool).setup()  # tabelas dos checkpoints do LangGraph


def recriar_esquema(pool: Pool, esquema: str) -> None:
    """Apaga tudo do esquema e recria as tabelas vazias. Só para testes e avaliação."""
    nome = sql.Identifier(esquema)
    with pool.connection() as conexao, conexao.transaction():
        conexao.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(nome))
        conexao.execute(sql.SQL("CREATE SCHEMA {}").format(nome))
    criar_tabelas(pool)
