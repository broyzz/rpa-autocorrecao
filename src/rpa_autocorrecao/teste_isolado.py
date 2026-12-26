"""Testa um conserto sem criar pedido.

Roda o robô no site, em um contexto novo do navegador, com o localizador proposto. Só leituras e o
login chegam ao site. O envio do pedido é interceptado, conferido e respondido pelo próprio código.
"""

import time
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Locator, Page, Request, Route
from pydantic import BaseModel

from rpa_autocorrecao import operacao
from rpa_autocorrecao.classificacao import esta_na_pagina
from rpa_autocorrecao.config import settings
from rpa_autocorrecao.evidencias import ocultar
from rpa_autocorrecao.localizadores import Localizador, Localizadores, localizar, trocar
from rpa_autocorrecao.navegador import Permissoes, abrir_contexto
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.robo import PASSOS, POR_NOME, FalhaNoPasso, executar

ENVIO = POR_NOME["enviar_pedido"]


class Verificacao(BaseModel):
    nome: str
    ok: bool | None  # None: não deu para conferir
    detalhe: str = ""


class ResultadoDoTeste(BaseModel):
    aprovado: bool
    verificacoes: list[Verificacao]
    duracao_ms: int
    bloqueados: list[str] = []  # endereços fora da lista que alguém tentou abrir

    @property
    def motivo(self) -> str:
        return "; ".join(f"{v.nome}: {v.detalhe}" for v in self.verificacoes if v.ok is False)


def testar_conserto(
    site_url: str, atuais: Localizadores, passo: str, proposto: Localizador, pedido: Pedido
) -> ResultadoDoTeste:
    inicio = time.perf_counter()
    alvo = POR_NOME[passo]
    localizadores = trocar(atuais, alvo.elemento, proposto)
    permissoes = Permissoes.do_site(site_url)
    with (
        operacao.abrir_navegador(permissoes) as navegador,
        abrir_contexto(navegador, permissoes) as contexto,
    ):
        contexto.route("**/*", _barrar_escritas)
        pagina = contexto.new_page()

        def conferir_envio(botao: Locator) -> None:
            _conferir_envio(pagina, botao, pedido)

        falha: FalhaNoPasso | None = None
        try:
            executar(pagina, site_url, localizadores, pedido, enviar=conferir_envio)
        except FalhaNoPasso as erro:
            falha = erro
        verificacoes = _avaliar(pagina, localizadores, passo, falha, permissoes)
    return ResultadoDoTeste(
        aprovado=all(v.ok is not False for v in verificacoes),
        verificacoes=verificacoes,
        duracao_ms=round((time.perf_counter() - inicio) * 1000),
        bloqueados=permissoes.bloqueados,
    )


def _barrar_escritas(rota: Route) -> None:
    pedido = rota.request
    if pedido.method in ("GET", "HEAD") or urlsplit(pedido.url).path == "/entrar":
        rota.fallback()  # segue para a conferência da lista de endereços
    else:
        rota.fulfill(status=200, content_type="text/html", body="<p>Teste: nada foi enviado.</p>")


def _conferir_envio(pagina: Page, botao: Locator, pedido: Pedido) -> None:
    with pagina.expect_request(lambda r: r.method not in ("GET", "HEAD")) as espera:
        botao.click()
    requisicao: Request = espera.value
    caminho = urlsplit(requisicao.url).path
    if caminho != "/pedidos":
        raise FalhaNoPasso(ENVIO, f"o envio foi para {caminho}, e não para /pedidos")
    campos = parse_qs(requisicao.post_data or "", keep_blank_values=True)
    enviados = {nome: " ".join(valores) for nome, valores in campos.items() if any(valores)}
    esperados = {nome: str(valor) for nome, valor in pedido.model_dump().items()}
    diferentes = sorted(
        n for n in enviados.keys() | esperados.keys() if enviados.get(n) != esperados.get(n)
    )
    if diferentes:
        raise FalhaNoPasso(ENVIO, f"campos com valor errado no envio: {', '.join(diferentes)}")


def _avaliar(
    pagina: Page,
    localizadores: Localizadores,
    passo: str,
    falha: FalhaNoPasso | None,
    permissoes: Permissoes,
) -> list[Verificacao]:
    ordem = [p.nome for p in PASSOS]
    unico = "encontra exatamente um elemento"
    funciona = f"o passo {passo} funciona"
    dados = "o pedido seria enviado com os dados certos"
    if falha is None:
        return [Verificacao(nome=n, ok=True) for n in (unico, funciona, dados)]

    motivo = ocultar(falha.motivo, [settings.site_senha.get_secret_value()])
    parou_em = falha.passo
    encontrados = localizar(pagina, localizadores[parou_em.elemento].localizador).count()
    if parou_em.nome == passo:
        if permissoes.bloqueados:
            motivo += f"; endereço bloqueado: {permissoes.bloqueados[-1]}"
        detalhe = "" if encontrados == 1 else f"encontrou {encontrados}"
        # Depois de um clique, a página é outra e a contagem não diz mais nada.
        contagem = None if encontrados == 0 and parou_em.acao == "clicar" else encontrados == 1
        return [
            Verificacao(nome=unico, ok=contagem, detalhe=detalhe),
            Verificacao(nome=funciona, ok=False, detalhe=motivo),
        ]
    if ordem.index(parou_em.nome) < ordem.index(passo):
        return [Verificacao(nome=funciona, ok=False, detalhe=f"parou antes, em {parou_em.nome}")]
    # O passo consertado funcionou e o robô parou adiante. Se foi por outro elemento que também
    # mudou, este conserto vale. Qualquer outra causa indica que o conserto levou ao erro.
    outro_mudou = (
        encontrados == 0
        and esta_na_pagina(urlsplit(pagina.url).path, parou_em.pagina)
        and not pagina.locator("[role=alert]").count()
    )
    return [
        Verificacao(nome=unico, ok=True),
        Verificacao(nome=funciona, ok=True),
        Verificacao(
            nome=dados,
            ok=None if outro_mudou else False,
            detalhe=f"outro elemento também mudou: {parou_em.elemento}" if outro_mudou else motivo,
        ),
    ]
