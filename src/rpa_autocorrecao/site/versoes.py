"""Versões do site de demonstração.

A versão A é a original. As outras são a A com mudanças pequenas, descritas em um JSON:
`elementos` troca atributos de um elemento, `remover` tira elementos, `extras` coloca um trecho de
HTML no fim do formulário e `comportamento` simula problemas do site.
"""

import json
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

Comportamento = Literal["normal", "fora_do_ar", "senha_expirada"]


class Elemento(BaseModel):
    """Um campo, botão, link ou texto que o robô usa.

    O atributo `name` dos campos não muda nas versões: ele é o contrato do formulário com o
    servidor.
    """

    model_config = ConfigDict(extra="forbid")

    texto: str
    id: str = ""
    classe: str = ""
    tag: Literal["button", "a", "input", "strong", "span"] = "button"
    tipo: str = "text"
    nome: str = ""
    dica: str = ""
    aria: str = ""
    dado_teste: str = ""
    icone: bool = False  # mostra só um desenho, sem texto


class Mudancas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    elementos: dict[str, dict[str, Any]] = {}
    remover: list[str] = []
    extras: dict[str, str] = {}
    comportamento: Comportamento = "normal"


ORIGINAIS: dict[str, Elemento] = {
    "campo_usuario": Elemento(tag="input", texto="Usuário", id="usuario", nome="usuario"),
    "campo_senha": Elemento(tag="input", texto="Senha", id="senha", nome="senha", tipo="password"),
    "botao_entrar": Elemento(texto="Entrar", id="btn-entrar", classe="principal"),
    "campo_busca": Elemento(tag="input", texto="Código da peça", id="busca", nome="busca"),
    "botao_buscar": Elemento(texto="Buscar", id="btn-buscar", classe="principal"),
    "link_pedir": Elemento(tag="a", texto="Fazer pedido", id="link-pedir"),
    "campo_cliente": Elemento(tag="input", texto="Cliente", id="cliente", nome="cliente"),
    "campo_quantidade": Elemento(
        tag="input", texto="Quantidade", id="quantidade", nome="quantidade", tipo="number"
    ),
    "campo_referencia": Elemento(
        tag="input", texto="Referência do cliente", id="referencia", nome="referencia"
    ),
    "botao_enviar": Elemento(texto="Enviar pedido", id="btn-enviar", classe="principal"),
    "numero_pedido": Elemento(tag="strong", texto="Número do pedido", id="numero-pedido"),
}


class Versao(BaseModel):
    elementos: dict[str, Elemento]
    extras: dict[str, str]
    comportamento: Comportamento


def montar_versao(mudancas: Mudancas) -> Versao:
    elementos = {
        nome: Elemento(**(original.model_dump() | mudancas.elementos.get(nome, {})))
        for nome, original in ORIGINAIS.items()
        if nome not in mudancas.remover
    }
    desconhecidos = (set(mudancas.elementos) | set(mudancas.remover)) - set(ORIGINAIS)
    if desconhecidos:
        raise ValueError(f"elementos que não existem no site: {sorted(desconhecidos)}")
    return Versao(elementos=elementos, extras=mudancas.extras, comportamento=mudancas.comportamento)


def ler_versoes(arquivo: Path | None = None) -> dict[str, Versao]:
    """Lê as versões do próprio site ou, com `arquivo`, as quebras usadas na avaliação."""
    if arquivo:
        texto = arquivo.read_text(encoding="utf-8")
    else:
        texto = files("rpa_autocorrecao.site").joinpath("versoes.json").read_text(encoding="utf-8")
    return {
        nome: montar_versao(Mudancas(**dados.get("mudancas", {})))
        for nome, dados in json.loads(texto).items()
    }
