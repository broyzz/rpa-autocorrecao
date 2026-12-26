"""O que o fluxo espera de qualquer modelo, real ou simulado."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Annotated, Protocol

from pydantic import BaseModel, ConfigDict, Field

from rpa_autocorrecao.localizadores import Localizador


@dataclass(frozen=True)
class Recusada:
    """Proposta anterior que não serviu, para o modelo não a repetir."""

    localizador: Localizador | None
    motivo: str


@dataclass(frozen=True)
class Caso:
    """Tudo o que o modelo recebe. Não há senha, chave nem ferramenta aqui."""

    elemento: str
    descricao: str
    acao: str
    erro: str
    localizador_antigo: Localizador
    html: str
    recusadas: Sequence[Recusada] = field(default_factory=list)
    tela: bytes | None = None  # PNG


class Proposta(BaseModel):
    """Tudo o que o modelo pode responder. Qualquer outra coisa é recusada."""

    model_config = ConfigDict(extra="forbid")

    localizador: Localizador | None  # None: não há elemento equivalente na página
    motivo: Annotated[str, Field(max_length=500)]


@dataclass(frozen=True)
class Resposta:
    proposta: Proposta
    tokens_entrada: int = 0
    tokens_saida: int = 0
    custo_usd: float | None = None  # None: não se aplica ou preço desconhecido


class FalhaDoModelo(Exception):
    """O modelo não respondeu ou respondeu algo inutilizável."""


class Modelo(Protocol):
    nome: str

    def propor(self, caso: Caso) -> Resposta: ...
