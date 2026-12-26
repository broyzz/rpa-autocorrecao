"""O pedido que o robô cadastra."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class Pedido(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    # Identifica o pedido e impede que ele seja cadastrado duas vezes. Vai na URL da consulta.
    referencia: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
    cliente: Annotated[str, Field(min_length=1, max_length=100)]
    codigo: Annotated[str, Field(pattern=r"^[A-Za-z0-9-]{1,20}$")]
    quantidade: Annotated[int, Field(gt=0)]
