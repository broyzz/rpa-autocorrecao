"""O arquivo de localizadores: a única coisa que um conserto pode mudar."""

import json
import os
from pathlib import Path
from typing import Annotated, Literal

from playwright.sync_api import Locator, Page
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, TypeAdapter

Papel = Literal["button", "link", "textbox", "spinbutton", "searchbox"]


def _sem_outros_motores(valor: str) -> str:
    """Só CSS simples. `>>` e prefixos como `xpath=` trocariam o motor de busca do Playwright."""
    inicio = valor.split("[")[0]
    if ">>" in valor or "=" in inicio or valor.lstrip().startswith(("/", "..")):
        raise ValueError("use apenas CSS")
    return valor


Texto = Annotated[str, Field(min_length=1, max_length=200)]


class PorCss(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    tipo: Literal["css"]
    valor: Annotated[Texto, AfterValidator(_sem_outros_motores)]


class PorRotulo(BaseModel):
    """Campo encontrado pelo texto do rótulo."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    tipo: Literal["rotulo"]
    valor: Texto


class PorPapel(BaseModel):
    """Elemento encontrado pelo papel de acessibilidade e pelo nome."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    tipo: Literal["papel"]
    papel: Papel
    valor: Texto


Localizador = Annotated[PorCss | PorRotulo | PorPapel, Field(discriminator="tipo")]
adaptador: TypeAdapter[Localizador] = TypeAdapter(Localizador)


class Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    descricao: str
    localizador: Localizador


Localizadores = dict[str, Entrada]
_arquivo: TypeAdapter[Localizadores] = TypeAdapter(Localizadores)


class LocalizadorMudou(Exception):
    """O arquivo não está mais como estava quando o conserto foi proposto."""


def ler(arquivo: Path) -> Localizadores:
    return interpretar(arquivo.read_text(encoding="utf-8"))


def interpretar(texto: str) -> Localizadores:
    return _arquivo.validate_json(texto)


def trocar(localizadores: Localizadores, elemento: str, novo: Localizador) -> Localizadores:
    """Cópia com um único localizador trocado."""
    atual = localizadores[elemento]
    return {**localizadores, elemento: Entrada(descricao=atual.descricao, localizador=novo)}


def trocar_no_texto(texto: str, elemento: str, antes: Localizador, depois: Localizador) -> str:
    """Troca um localizador e devolve o conteúdo novo do arquivo. Repetir não muda nada."""
    localizadores = interpretar(texto)
    atual = localizadores[elemento].localizador
    if atual == depois:
        return texto
    if atual != antes:
        raise LocalizadorMudou(f"o localizador de {elemento!r} mudou depois da proposta")
    return formatar(trocar(localizadores, elemento, depois))


def formatar(localizadores: Localizadores) -> str:
    """Um localizador por linha, para as diferenças ficarem curtas."""
    blocos = []
    for nome, entrada in localizadores.items():
        campos = ", ".join(
            f"{json.dumps(c)}: {json.dumps(v, ensure_ascii=False)}"
            for c, v in entrada.localizador.model_dump().items()
        )
        blocos.append(
            f"  {json.dumps(nome)}: {{\n"
            f'    "descricao": {json.dumps(entrada.descricao, ensure_ascii=False)},\n'
            f'    "localizador": {{ {campos} }}\n'
            "  }"
        )
    return "{\n" + ",\n".join(blocos) + "\n}\n"


def gravar(arquivo: Path, texto: str) -> None:
    """Grava de uma vez só: uma queda no meio não deixa o arquivo pela metade."""
    temporario = arquivo.with_suffix(".tmp")
    temporario.write_text(texto, encoding="utf-8", newline="\n")
    os.replace(temporario, arquivo)


def localizar(pagina: Page, localizador: Localizador) -> Locator:
    match localizador:
        case PorCss():
            return pagina.locator(f"css={localizador.valor}")
        case PorRotulo():
            return pagina.get_by_label(localizador.valor, exact=True)
        case PorPapel():
            return pagina.get_by_role(localizador.papel, name=localizador.valor, exact=True)
