"""Modelo simulado: compara palavras. Serve para testar o fluxo, não é uma IA.

Não entende sinônimos e ignora a imagem. O acerto dele não diz nada sobre o de um modelo real.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser

from pydantic import ValidationError

from rpa_autocorrecao.localizadores import Localizador, adaptador
from rpa_autocorrecao.modelos.base import Caso, Proposta, Resposta

_IGNORADAS = {"campo", "botao", "link", "que", "uma", "para", "pelo", "pela", "com", "btn", "css"}
_SEM_FECHAMENTO = {"input", "img", "br", "hr"}
_SERVEM = {
    "preencher": {"input", "textarea"},
    "clicar": {"button", "a"},
    "ler": {"strong", "span", "b", "em", "output"},
}


@dataclass
class _Candidato:
    tag: str
    atributos: dict[str, str]
    textos: list[str] = field(default_factory=list)

    @property
    def texto(self) -> str:
        return " ".join(self.textos).strip()


class _Leitor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.elementos: list[_Candidato] = []
        self._abertos: list[_Candidato] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        elemento = _Candidato(tag, {n: v or "" for n, v in attrs})
        self.elementos.append(elemento)
        if tag not in _SEM_FECHAMENTO:
            self._abertos.append(elemento)

    def handle_endtag(self, tag: str) -> None:
        while self._abertos and self._abertos.pop().tag != tag:
            pass

    def handle_data(self, data: str) -> None:
        if data.strip():
            for aberto in self._abertos:
                aberto.textos.append(data.strip())


def _palavras(texto: str) -> set[str]:
    """Começo de cada palavra, sem acento: `buscar` e `busca` ficam iguais."""
    simples = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return {p[:5] for p in re.findall(r"[a-z]{3,}", simples) if p not in _IGNORADAS}


class ModeloSimulado:
    nome = "simulado"

    def propor(self, caso: Caso) -> Resposta:
        leitor = _Leitor()
        leitor.feed(caso.html)
        rotulos = {e.atributos.get("for"): e.texto for e in leitor.elementos if e.tag == "label"}
        procuradas = _palavras(f"{caso.elemento} {caso.descricao} {caso.localizador_antigo.valor}")
        recusados = [r.localizador for r in caso.recusadas]

        notas: list[tuple[int, Localizador]] = []
        for elemento in leitor.elementos:
            tipo = elemento.atributos.get("type")
            if elemento.tag not in _SERVEM[caso.acao] or tipo == "hidden":
                continue
            rotulo = rotulos.get(elemento.atributos.get("id"), "")
            pistas = " ".join([elemento.texto, rotulo, *elemento.atributos.values()])
            nota = len(procuradas & _palavras(pistas))
            localizador = _localizador_para(elemento)
            if nota and localizador and localizador not in recusados:
                notas.append((nota, localizador))
        if not notas:
            proposta = Proposta(localizador=None, motivo="Nenhum elemento tem palavras em comum.")
        else:
            nota, melhor = max(notas, key=lambda n: n[0])
            motivo = f"Elemento com mais palavras em comum com a descrição ({nota})."
            proposta = Proposta(localizador=melhor, motivo=motivo)
        return Resposta(proposta)


def _localizador_para(elemento: _Candidato) -> Localizador | None:
    atributos = elemento.atributos
    nome = atributos.get("aria-label") or elemento.texto
    dados: dict[str, str]
    if atributos.get("id"):
        dados = {"tipo": "css", "valor": f"#{atributos['id']}"}
    elif atributos.get("name"):
        dados = {"tipo": "css", "valor": f"{elemento.tag}[name='{atributos['name']}']"}
    elif elemento.tag in ("button", "a") and nome:
        papel = "button" if elemento.tag == "button" else "link"
        dados = {"tipo": "papel", "papel": papel, "valor": nome}
    elif atributos.get("class"):
        dados = {"tipo": "css", "valor": f"{elemento.tag}.{atributos['class'].split()[0]}"}
    else:
        return None
    try:
        return adaptador.validate_python(dados)
    except ValidationError:
        return None
