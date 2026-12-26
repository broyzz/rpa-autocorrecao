from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import CriarServico
from fastapi.testclient import TestClient
from modelos_de_teste import ModeloFixo
from pydantic import SecretStr

from rpa_autocorrecao import api
from rpa_autocorrecao.config import settings
from rpa_autocorrecao.localizadores import PorCss
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.site.app import site_no_ar
from rpa_autocorrecao.site.versoes import ler_versoes

TOKEN = {"Authorization": "Bearer segredo-do-teste"}
ATAQUE = "<script>alert(1)</script>"


class TrabalhadorParado:
    """Aqui só interessam as rotas. A continuação é testada em test_processos.py."""

    def __init__(self) -> None:
        self.tarefas: list[Any] = []

    def submit(self, *tarefa: Any) -> None:
        self.tarefas.append(tarefa)


@pytest.fixture
def cliente(
    criar_servico: CriarServico, pedido: Pedido, monkeypatch: pytest.MonkeyPatch, saidas: Path
) -> Iterator[TestClient]:
    """API com um conserto pendente. Sem `with`, o ciclo de vida não roda."""
    monkeypatch.setattr(settings, "aprovador_token", SecretStr("segredo-do-teste"))
    modelo = ModeloFixo(PorCss(tipo="css", valor="#confirmar-pedido"), motivo=ATAQUE)
    with site_no_ar(ler_versoes()["B"]) as url:
        servico = criar_servico(url, lambda: modelo)
        servico.rodar(pedido)
    api.app.state.servico = servico
    api.app.state.trabalhador = TrabalhadorParado()
    yield TestClient(api.app)


@pytest.fixture
def conserto(cliente: TestClient) -> dict[str, Any]:
    [unico] = cliente.get("/consertos?situacao=pendente").json()
    return unico  # type: ignore[no-any-return]


def test_mostra_antes_depois_motivo_e_teste(cliente: TestClient, conserto: dict[str, Any]) -> None:
    dados = cliente.get(f"/consertos/{conserto['id']}").json()
    assert dados["antes"]["valor"] == "#btn-enviar"
    assert dados["depois"]["valor"] == "#confirmar-pedido"
    assert dados["motivo"] and dados["teste"]["aprovado"] is True
    assert cliente.get(f"/consertos/{conserto['id']}/tela").content.startswith(b"\x89PNG")


def test_decisao_exige_o_token(cliente: TestClient, conserto: dict[str, Any]) -> None:
    rota = f"/consertos/{conserto['id']}/decisao"
    for cabecalho in ({}, {"Authorization": "Bearer errado"}, {"Authorization": "Bearer "}):
        resposta = cliente.post(rota, json={"aprovado": True}, headers=cabecalho)
        assert resposta.status_code == 401
    assert cliente.get(f"/consertos/{conserto['id']}").json()["situacao"] == "pendente"


def test_token_vazio_na_configuracao_nao_aprova_nada(
    cliente: TestClient, conserto: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "aprovador_token", SecretStr(""))
    rota = f"/consertos/{conserto['id']}/decisao"
    resposta = cliente.post(rota, json={"aprovado": True}, headers={"Authorization": "Bearer "})
    assert resposta.status_code == 401


def test_decide_uma_vez(cliente: TestClient, conserto: dict[str, Any]) -> None:
    rota = f"/consertos/{conserto['id']}/decisao"
    aprovar = {"aprovado": True, "comentario": "ok"}
    assert cliente.post(rota, json=aprovar, headers=TOKEN).json()["situacao"] == "aprovado"
    assert cliente.post(rota, json=aprovar, headers=TOKEN).status_code == 200
    assert cliente.post(rota, json={"aprovado": False}, headers=TOKEN).status_code == 409


@pytest.mark.parametrize("corpo", [{}, {"aprovado": "sim"}, {"aprovado": True, "arquivo": "x"}])
def test_recusa_decisao_mal_formada(
    cliente: TestClient, conserto: dict[str, Any], corpo: dict[str, Any]
) -> None:
    rota = f"/consertos/{conserto['id']}/decisao"
    assert cliente.post(rota, json=corpo, headers=TOKEN).status_code == 422


def test_conserto_inexistente(cliente: TestClient) -> None:
    assert cliente.get("/consertos/00000000-0000-0000-0000-000000000000").status_code == 404
    assert cliente.get("/consertos/../../.env").status_code == 404


def test_pagina_mostra_o_texto_do_modelo_sem_executar(
    cliente: TestClient, conserto: dict[str, Any]
) -> None:
    pagina = cliente.get(f"/painel/{conserto['id']}")
    assert ATAQUE not in pagina.text and "&lt;script&gt;" in pagina.text
    assert "script-src 'self'" in pagina.headers["content-security-policy"]
    assert conserto["id"] in cliente.get("/painel").text
