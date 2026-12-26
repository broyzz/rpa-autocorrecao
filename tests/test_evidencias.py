import base64
import json
from pathlib import Path

import pytest
from conftest import QUEBRAS, versao_da_quebra
from playwright.sync_api import Browser

from rpa_autocorrecao.classificacao import classificar
from rpa_autocorrecao.config import settings
from rpa_autocorrecao.evidencias import LIMITE_DO_HTML, coletar, reduzir_html
from rpa_autocorrecao.localizadores import Localizadores
from rpa_autocorrecao.navegador import Permissoes, abrir_contexto
from rpa_autocorrecao.operacao import rodar_robo
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.robo import POR_NOME, FalhaNoPasso
from rpa_autocorrecao.site.app import SENHA_DE_TESTE, site_no_ar
from rpa_autocorrecao.site.versoes import ler_versoes


def test_html_reduzido_tira_o_que_nao_ajuda() -> None:
    html = """<head><title>x</title></head><body><!-- segredo --><script>var a = "<p>"</script>
    <style>p{}</style><p onclick="f()" class="a">Olá  &lt;b&gt;</p>
    <input id="s" type="password" value="digitado"><button id="b"><svg><path d="M0"/></svg></button>
    </body>"""
    assert reduzir_html(html, []).splitlines() == [
        "<body>",
        '<p class="a">',
        "Olá &lt;b&gt;",
        "</p>",
        '<input id="s" type="password">',
        '<button id="b">',
        "<svg></svg>",
        "</button>",
        "</body>",
    ]


def test_html_reduzido_oculta_segredo_e_tem_limite() -> None:
    html = f"<p title='x a&amp;b'>senha a&amp;b</p>{'<i>oi</i>' * 9000}"
    reduzido = reduzir_html(html, ["a&b"])
    assert "a&" not in reduzido and reduzido.count("[OCULTO]") == 2
    assert len(reduzido) < LIMITE_DO_HTML + 50


def test_grava_as_quatro_evidencias_sem_a_senha(
    originais: Localizadores, pedido: Pedido, saidas: Path
) -> None:
    """R3."""
    with site_no_ar(ler_versoes()["B"]) as url:
        evidencia = rodar_robo(url, originais, pedido).evidencia
    assert evidencia
    pasta = saidas / "evidencias" / evidencia.id
    gravada = json.loads((pasta / "evidencia.json").read_text(encoding="utf-8"))
    assert gravada["passo"] == "enviar_pedido" and gravada["erro"]
    assert 'id="confirmar-pedido"' in (pasta / "pagina.html").read_text(encoding="utf-8")
    assert (pasta / "tela.png").read_bytes().startswith(b"\x89PNG")
    for arquivo in pasta.iterdir():
        assert SENHA_DE_TESTE.encode() not in arquivo.read_bytes()


def test_senha_mostrada_pela_pagina_fica_coberta(
    navegador: Browser, originais: Localizadores, saidas: Path
) -> None:
    """Confere a cor da máscara do Playwright no centro de cada lugar que mostra a senha."""
    with abrir_contexto(navegador, Permissoes.do_site("http://127.0.0.1")) as contexto:
        pagina = contexto.new_page()
        falha = FalhaNoPasso(POR_NOME["entrar"], f"erro com {SENHA_DE_TESTE}")
        pagina.set_content(
            f"<p>Digitou {SENHA_DE_TESTE}</p><input value='{SENHA_DE_TESTE}'>"
            "<input type=checkbox><input type=password value=abc>"
        )
        evidencia = coletar(pagina, falha, originais, [200], [])
        cor_da_mascara = pagina.evaluate(
            """async (png) => {
                const imagem = new Image();
                imagem.src = "data:image/png;base64," + png;
                await imagem.decode();
                const tela = new OffscreenCanvas(imagem.width, imagem.height);
                const c = tela.getContext("2d");
                c.drawImage(imagem, 0, 0);
                return [...document.querySelectorAll("p, input:not([type=checkbox])")].map((e) => {
                    const r = e.getBoundingClientRect();
                    const ponto = [r.x + r.width / 2, r.y + r.height / 2];
                    return [...c.getImageData(...ponto, 1, 1).data].slice(0, 3).join();
                });
            }""",
            base64.b64encode(evidencia.ler_tela()).decode(),
        )
    assert cor_da_mascara == ["255,0,255"] * 3
    assert SENHA_DE_TESTE not in evidencia.erro + evidencia.ler_html()


@pytest.mark.parametrize("nome", ["q01", "q14", "q16", "q17", "q18", "q19", "q20"])
def test_classifica_as_falhas(
    originais: Localizadores, pedido: Pedido, saidas: Path, nome: str
) -> None:
    quebra = QUEBRAS[nome]
    pedido = pedido.model_copy(update=quebra.get("pedido", {}))
    with site_no_ar(versao_da_quebra(nome)) as url:
        evidencia = rodar_robo(url, originais, pedido).evidencia
    assert evidencia
    assert classificar(evidencia)[0] == quebra.get("classe", "elemento_alterado")


def test_site_desligado_e_site_fora_do_ar(
    originais: Localizadores, pedido: Pedido, saidas: Path
) -> None:
    with site_no_ar(ler_versoes()["A"]) as url:
        pass
    evidencia = rodar_robo(url, originais, pedido).evidencia
    assert evidencia
    assert classificar(evidencia)[0] == "site_fora_do_ar"


def test_senha_errada_e_dado_invalido(
    originais: Localizadores, pedido: Pedido, saidas: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "site_usuario", "outro")
    with site_no_ar(ler_versoes()["A"]) as url:
        evidencia = rodar_robo(url, originais, pedido).evidencia
    assert evidencia
    assert classificar(evidencia)[0] == "dado_invalido"
