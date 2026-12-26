import re

import pytest
from fastapi.testclient import TestClient

from rpa_autocorrecao.site.app import SENHA_DE_TESTE, USUARIO_DE_TESTE, Loja, criar_site
from rpa_autocorrecao.site.versoes import Mudancas, ler_versoes, montar_versao

PEDIDO = {"codigo": "FR-1001", "cliente": "Oficina A", "quantidade": "2", "referencia": "REF-1"}


def abrir(mudancas: Mudancas | None = None) -> tuple[TestClient, Loja]:
    loja = Loja()
    return TestClient(criar_site(montar_versao(mudancas or Mudancas()), loja)), loja


@pytest.fixture
def logado() -> tuple[TestClient, Loja]:
    cliente, loja = abrir()
    cliente.post("/entrar", data={"usuario": USUARIO_DE_TESTE, "senha": SENHA_DE_TESTE})
    return cliente, loja


def test_exige_login() -> None:
    cliente, loja = abrir()
    assert cliente.get("/pecas").url.path == "/entrar"
    assert cliente.post("/pedidos", data=PEDIDO).url.path == "/entrar"
    assert loja.pedidos == []


def test_senha_errada_mostra_alerta() -> None:
    cliente, _ = abrir()
    resposta = cliente.post("/entrar", data={"usuario": USUARIO_DE_TESTE, "senha": "errada"})
    assert resposta.status_code == 401
    assert 'role="alert"' in resposta.text


def test_busca(logado: tuple[TestClient, Loja]) -> None:
    cliente, _ = logado
    assert "/pedidos/novo?codigo=FR-1001" in cliente.get("/pecas?busca=fr-1001").text
    assert "Nenhuma peça encontrada" in cliente.get("/pecas?busca=XX-9").text


def test_cadastra_pedido_e_encontra_pela_referencia(logado: tuple[TestClient, Loja]) -> None:
    cliente, loja = logado
    assert "PED-00001" in cliente.post("/pedidos", data=PEDIDO).text
    assert loja.pedidos[0]["quantidade"] == 2
    assert cliente.get("/pedidos/referencia/REF-1").url.path == "/pedidos/1"
    assert cliente.get("/pedidos/referencia/REF-2").status_code == 404


@pytest.mark.parametrize("mudanca", [{"quantidade": "999"}, {"quantidade": "x"}, {"cliente": " "}])
def test_recusa_dado_invalido(logado: tuple[TestClient, Loja], mudanca: dict[str, str]) -> None:
    cliente, loja = logado
    assert cliente.post("/pedidos", data=PEDIDO | mudanca).status_code == 422
    assert loja.pedidos == []


def test_recusa_referencia_repetida(logado: tuple[TestClient, Loja]) -> None:
    cliente, loja = logado
    cliente.post("/pedidos", data=PEDIDO)
    assert cliente.post("/pedidos", data=PEDIDO).status_code == 422
    assert len(loja.pedidos) == 1


def test_mudancas_trocam_so_o_que_foi_pedido() -> None:
    mudancas = Mudancas(
        elementos={"botao_entrar": {"id": "novo", "texto": "Acessar"}}, remover=["campo_usuario"]
    )
    html = abrir(mudancas)[0].get("/entrar").text
    assert re.search(r'<button type="submit" id="novo"[^>]*>Acessar</button>', html)
    assert 'name="usuario"' not in html
    assert 'id="senha"' in html


def test_mudanca_em_elemento_inexistente_e_erro() -> None:
    with pytest.raises(ValueError, match="nao_existe"):
        montar_versao(Mudancas(elementos={"nao_existe": {}}))


def test_versoes_do_site_sao_validas() -> None:
    assert "A" in ler_versoes()
