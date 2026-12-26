"""Publica o conserto aprovado: abre um pull request ou, sem repositório, grava as diferenças.

O pull request é montado pela API do GitHub, com o comando `gh`. A cópia local do repositório não é
tocada, e só o arquivo de localizadores é enviado.
"""

import base64
import difflib
import json
import logging
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from rpa_autocorrecao.localizadores import LocalizadorMudou, adaptador, trocar_no_texto

logger = logging.getLogger(__name__)

# (método, rota, corpo) -> resposta. Nos testes, é trocada por um GitHub falso.
ChamarGitHub = Callable[[str, str, dict[str, Any] | None], Any]


class FalhaNaPublicacao(Exception):
    pass


def chamar_gh(metodo: str, rota: str, corpo: dict[str, Any] | None = None) -> Any:
    """Usa o login do `gh`: este programa nunca vê a credencial."""
    comando = ["gh", "api", "--method", metodo, rota]
    if corpo is not None:
        comando += ["--input", "-"]
    try:
        resultado = subprocess.run(
            comando,
            input=json.dumps(corpo) if corpo is not None else None,
            capture_output=True,
            encoding="utf-8",
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as erro:
        raise FalhaNaPublicacao(f"o comando gh não respondeu: {type(erro).__name__}") from erro
    if resultado.returncode:
        raise FalhaNaPublicacao(resultado.stderr.strip()[:300])
    return json.loads(resultado.stdout)


def publicar(
    conserto: dict[str, Any],
    arquivo: Path,
    pasta: Path,
    repositorio: str = "",
    caminho: str = "localizadores.json",
    chamar: ChamarGitHub = chamar_gh,
) -> str:
    """Devolve o endereço do pull request ou o caminho do arquivo de diferenças."""
    diferencas = gravar_diferencas(conserto, arquivo, pasta, caminho)
    if not repositorio:
        return str(diferencas)
    try:
        return abrir_pull_request(conserto, repositorio, caminho, chamar)
    except (FalhaNaPublicacao, LocalizadorMudou) as erro:
        # O conserto já foi aplicado. Um problema no GitHub não deve parar o robô.
        logger.warning("O pull request não foi aberto: %s", erro)
        return str(diferencas)


def gravar_diferencas(conserto: dict[str, Any], arquivo: Path, pasta: Path, caminho: str) -> Path:
    depois = arquivo.read_text(encoding="utf-8")
    antes = _trocar(depois, conserto, de="depois", para="antes")
    linhas = difflib.unified_diff(
        antes.splitlines(keepends=True),
        depois.splitlines(keepends=True),
        f"a/{caminho}",
        f"b/{caminho}",
    )
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"{conserto['id']}.diff"
    destino.write_text("".join(linhas), encoding="utf-8", newline="\n")
    return destino


def abrir_pull_request(
    conserto: dict[str, Any], repositorio: str, caminho: str, chamar: ChamarGitHub
) -> str:
    """Cada parte confere o que já existe: repetir depois de uma queda não abre outro."""
    raiz = f"repos/{repositorio}"
    principal = chamar("GET", raiz, None)["default_branch"]
    ramo = f"conserto/{conserto['elemento']}-{str(conserto['id'])[:8]}"
    dono = repositorio.split("/")[0]

    abertos = chamar("GET", f"{raiz}/pulls?state=all&head={dono}:{ramo}", None)
    if abertos:
        return str(abertos[0]["html_url"])

    original = chamar("GET", f"{raiz}/contents/{caminho}?ref={principal}", None)
    texto = base64.b64decode(original["content"]).decode("utf-8")
    novo = _trocar(texto, conserto, de="antes", para="depois")
    if novo == texto:
        raise FalhaNaPublicacao("o repositório já tem este conserto")

    if not chamar("GET", f"{raiz}/git/matching-refs/heads/{ramo}", None):
        ponta = chamar("GET", f"{raiz}/git/ref/heads/{principal}", None)["object"]["sha"]
        chamar("POST", f"{raiz}/git/refs", {"ref": f"refs/heads/{ramo}", "sha": ponta})
    no_ramo = chamar("GET", f"{raiz}/contents/{caminho}?ref={ramo}", None)
    if base64.b64decode(no_ramo["content"]).decode("utf-8") != novo:
        chamar(
            "PUT",
            f"{raiz}/contents/{caminho}",
            {
                "message": f"Conserta o localizador {conserto['elemento']}",
                "content": base64.b64encode(novo.encode()).decode(),
                "sha": no_ramo["sha"],
                "branch": ramo,
            },
        )
    aberto = chamar(
        "POST",
        f"{raiz}/pulls",
        {
            "title": f"Conserta o localizador {conserto['elemento']}",
            "head": ramo,
            "base": principal,
            "body": descrever(conserto),
        },
    )
    alterados = [
        a["filename"] for a in chamar("GET", f"{raiz}/pulls/{aberto['number']}/files", None)
    ]
    if alterados != [caminho]:
        raise FalhaNaPublicacao(f"o pull request altera {alterados}, e não só {caminho}")
    return str(aberto["html_url"])


def descrever(conserto: dict[str, Any]) -> str:
    verificacoes = "\n".join(
        f"- {'Sim' if v['ok'] else 'Não conferido'}: {v['nome']}"
        for v in conserto["teste"]["verificacoes"]
    )
    return f"""\
O site mudou e o robô parou no passo `{conserto["passo"]}`. Este conserto passou no teste
isolado, sem criar pedido, e foi aprovado no painel. Só o arquivo de localizadores muda.

Comentário da aprovação: `{_em_codigo(conserto["comentario"] or "-")}`

| | Localizador de `{conserto["elemento"]}` |
|---|---|
| Antes | `{_em_codigo(json.dumps(conserto["antes"], ensure_ascii=False))}` |
| Depois | `{_em_codigo(json.dumps(conserto["depois"], ensure_ascii=False))}` |

**Teste isolado**

{verificacoes}

**Explicação da proposta** (gerada pelo modelo `{conserto["modelo"]}`)

```text
{_em_codigo(conserto["motivo"])}
```

Conserto `{conserto["id"]}`.
"""


def _em_codigo(texto: str) -> str:
    """O texto pode ter vindo da página: não pode sair do bloco de código nem da tabela."""
    return " ".join(texto.replace("`", "'").replace("|", "/").split())


def _trocar(texto: str, conserto: dict[str, Any], de: str, para: str) -> str:
    return trocar_no_texto(
        texto,
        conserto["elemento"],
        adaptador.validate_python(conserto[de]),
        adaptador.validate_python(conserto[para]),
    )
