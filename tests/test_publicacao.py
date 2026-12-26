"""Pull request contra um GitHub falso, em memória. O real está em docs/criterios-de-aceite.md."""

import base64
import shutil
import subprocess
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from conftest import ORIGINAIS

from rpa_autocorrecao.publicacao import FalhaNaPublicacao, publicar

TEXTO = ORIGINAIS.read_text(encoding="utf-8")
CONSERTADO = TEXTO.replace("#btn-enviar", "#confirmar")
CONSERTO: dict[str, Any] = {
    "id": UUID("12345678-0000-0000-0000-000000000000"),
    "passo": "enviar_pedido",
    "elemento": "botao_enviar",
    "antes": {"tipo": "css", "valor": "#btn-enviar"},
    "depois": {"tipo": "css", "valor": "#confirmar"},
    "motivo": "Botão ```\n@alguem | <b>",
    "modelo": "simulado",
    "comentario": "ok",
    "teste": {"verificacoes": [{"nome": "encontra um", "ok": True, "detalhe": ""}]},
}


class GitHubFalso:
    def __init__(self, texto: str = TEXTO, cair_em: str = "") -> None:
        self.ramos = {"main": texto}
        self.pulls: list[dict[str, Any]] = []
        self.cair_em = cair_em
        self.extras: list[str] = []

    def __call__(self, metodo: str, rota: str, corpo: dict[str, Any] | None) -> Any:
        rota = rota.removeprefix("repos/dono/projeto")
        if self.cair_em and self.cair_em == f"{metodo} {rota.split('?')[0]}":
            self.cair_em = ""
            raise FalhaNaPublicacao("queda")
        if metodo == "GET" and rota == "":
            return {"default_branch": "main"}
        if metodo == "GET" and rota.startswith("/pulls?"):
            return [p for p in self.pulls if f"head=dono:{p['head']}" in rota]
        if metodo == "GET" and rota.endswith("/files"):
            return [{"filename": f} for f in ["localizadores.json", *self.extras]]
        if metodo == "GET" and rota.startswith("/contents/localizadores.json?ref="):
            texto = self.ramos[rota.split("ref=")[1]]
            return {"content": base64.b64encode(texto.encode()).decode(), "sha": "s"}
        if metodo == "GET" and rota.startswith("/git/matching-refs/heads/"):
            return [r for r in self.ramos if r == rota.removeprefix("/git/matching-refs/heads/")]
        if metodo == "GET" and rota == "/git/ref/heads/main":
            return {"object": {"sha": "abc"}}
        assert corpo is not None
        if (metodo, rota) == ("POST", "/git/refs"):
            self.ramos[corpo["ref"].removeprefix("refs/heads/")] = self.ramos["main"]
            return {}
        if (metodo, rota) == ("PUT", "/contents/localizadores.json"):
            assert corpo["branch"] != "main"
            self.ramos[corpo["branch"]] = base64.b64decode(corpo["content"]).decode()
            return {}
        assert (metodo, rota) == ("POST", "/pulls")
        url = f"https://github.com/dono/projeto/pull/{len(self.pulls) + 1}"
        self.pulls.append({**corpo, "number": len(self.pulls) + 1, "html_url": url})
        return self.pulls[-1]


@pytest.fixture
def aplicado(arquivo: Path) -> Path:
    arquivo.write_text(CONSERTADO, encoding="utf-8", newline="\n")
    return arquivo


def abrir(github: GitHubFalso, arquivo: Path, tmp_path: Path) -> str:
    return publicar(CONSERTO, arquivo, tmp_path / "saida", "dono/projeto", chamar=github)


def test_pull_request_altera_so_os_localizadores(aplicado: Path, tmp_path: Path) -> None:
    """R10."""
    github = GitHubFalso()
    assert abrir(github, aplicado, tmp_path) == "https://github.com/dono/projeto/pull/1"
    [pr] = github.pulls
    assert github.ramos == {"main": TEXTO, pr["head"]: CONSERTADO}
    assert pr["base"] == "main"
    # O texto do modelo não sai do bloco de código.
    assert "Botão ''' @alguem / <b>" in pr["body"]


@pytest.mark.parametrize(
    "etapa", ["POST /git/refs", "PUT /contents/localizadores.json", "POST /pulls"]
)
def test_repetir_depois_de_uma_queda_nao_abre_outro(
    aplicado: Path, tmp_path: Path, etapa: str
) -> None:
    github = GitHubFalso(cair_em=etapa)
    assert abrir(github, aplicado, tmp_path).endswith(".diff")
    for _ in range(2):
        assert abrir(github, aplicado, tmp_path) == "https://github.com/dono/projeto/pull/1"
    assert len(github.pulls) == 1


def test_avisa_se_o_pull_request_tiver_outro_arquivo(aplicado: Path, tmp_path: Path) -> None:
    github = GitHubFalso()
    github.extras = ["main.py"]
    assert abrir(github, aplicado, tmp_path).endswith(".diff")


def test_repositorio_com_outro_localizador_nao_recebe_pull_request(
    aplicado: Path, tmp_path: Path
) -> None:
    github = GitHubFalso(TEXTO.replace("#btn-enviar", "#outro"))
    assert abrir(github, aplicado, tmp_path).endswith(".diff")
    assert github.pulls == []


def test_sem_repositorio_gera_diferencas_que_o_git_aplica(aplicado: Path, tmp_path: Path) -> None:
    diferencas = publicar(CONSERTO, aplicado, tmp_path / "saida")
    destino = tmp_path / "copia"
    destino.mkdir()
    shutil.copy(ORIGINAIS, destino / "localizadores.json")
    subprocess.run(["git", "init", "-q"], cwd=destino, check=True)
    subprocess.run(["git", "apply", diferencas], cwd=destino, check=True)
    assert (destino / "localizadores.json").read_text(encoding="utf-8") == CONSERTADO
