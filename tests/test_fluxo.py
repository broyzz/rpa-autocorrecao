from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from conftest import ORIGINAIS, QUEBRAS, CriarServico, versao_da_quebra
from modelos_de_teste import ModeloFixo, sem_modelo
from pydantic import SecretStr

from rpa_autocorrecao.config import Settings
from rpa_autocorrecao.localizadores import PorCss
from rpa_autocorrecao.modelos import criar_modelo
from rpa_autocorrecao.modelos.base import FalhaDoModelo
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.registro import DecisaoConflitante, EmUso, Registro
from rpa_autocorrecao.servico import Servico
from rpa_autocorrecao.site.app import Loja, site_no_ar
from rpa_autocorrecao.site.versoes import ler_versoes

VERSOES = ler_versoes()
ERRADO = PorCss(tipo="css", valor="#link-cancelar")
CERTO = PorCss(tipo="css", valor="#confirmar-pedido")


def decidir(servico: Servico, execucao: dict[str, Any], aprovado: bool) -> dict[str, Any]:
    pendente = next(c for c in execucao["consertos"] if c["situacao"] == "pendente")
    servico.registro.decidir(pendente["id"], aprovado, "teste")
    return servico.continuar(execucao["id"])


def test_sem_falha_o_modelo_nao_e_usado(criar_servico: CriarServico, pedido: Pedido) -> None:
    """R2."""
    loja = Loja()
    with site_no_ar(VERSOES["A"], loja) as url:
        execucao = criar_servico(url, sem_modelo).rodar(pedido)
    assert execucao["situacao"] == "concluido" and execucao["numero"] == "PED-00001"
    assert len(loja.pedidos) == 1


@pytest.mark.parametrize("nome", ["q16", "q17", "q19"])
def test_so_propoe_quando_o_elemento_mudou(
    criar_servico: CriarServico, pedido: Pedido, nome: str
) -> None:
    """R4 e R5."""
    pedido = pedido.model_copy(update=QUEBRAS[nome].get("pedido", {}))
    with site_no_ar(versao_da_quebra(nome)) as url:
        execucao = criar_servico(url, sem_modelo).rodar(pedido)
    assert execucao["situacao"] == "escalado"
    assert execucao["classe"] == QUEBRAS[nome]["classe"]
    assert execucao["consertos"] == []


def test_propoe_testa_e_espera_sem_mudar_nada(
    criar_servico: CriarServico, pedido: Pedido, arquivo: Path
) -> None:
    """R5, R6 e R7."""
    loja = Loja()
    with site_no_ar(VERSOES["B"], loja) as url:
        servico = criar_servico(url)
        execucao = servico.rodar(pedido)
        # Continuar sem decisão não faz nada, e rodar de novo não abre outra execução.
        assert servico.continuar(execucao["id"])["situacao"] == "aguardando"
        assert servico.rodar(pedido)["id"] == execucao["id"]
    assert execucao["situacao"] == "aguardando"
    [resumo] = execucao["consertos"]
    conserto = servico.registro.obter_conserto(resumo["id"])
    assert conserto["antes"] == {"tipo": "css", "valor": "#btn-enviar"}
    assert conserto["depois"] == {"tipo": "css", "valor": "#confirmar-pedido"}
    assert conserto["teste"]["verificacoes"][0] == {
        "nome": "encontra exatamente um elemento",
        "ok": True,
        "detalhe": "",
    }
    assert loja.pedidos == []
    assert arquivo.read_bytes() == ORIGINAIS.read_bytes()


def test_aprovado_aplica_e_termina_o_pedido(
    criar_servico: CriarServico, pedido: Pedido, arquivo: Path
) -> None:
    loja = Loja()
    with site_no_ar(VERSOES["B"], loja) as url:
        servico = criar_servico(url)
        execucao = decidir(servico, servico.rodar(pedido), True)
    assert execucao["situacao"] == "concluido" and execucao["numero"] == "PED-00001"
    assert execucao["consertos"][0]["situacao"] == "aplicado"
    assert loja.pedidos == [{"numero": 1, **pedido.model_dump()}]
    texto = arquivo.read_text(encoding="utf-8")
    assert texto == ORIGINAIS.read_text(encoding="utf-8").replace("#btn-enviar", CERTO.valor)


def test_recusado_encerra_e_registra(
    criar_servico: CriarServico, pedido: Pedido, arquivo: Path
) -> None:
    """R7."""
    loja = Loja()
    with site_no_ar(VERSOES["B"], loja) as url:
        servico = criar_servico(url)
        execucao = decidir(servico, servico.rodar(pedido), False)
        # Encerrado: continuar não reabre o caso.
        assert servico.continuar(execucao["id"])["situacao"] == "recusado"
    assert execucao["situacao"] == "recusado" and "teste" in execucao["motivo"]
    conserto = servico.registro.obter_conserto(execucao["consertos"][0]["id"])
    assert conserto["situacao"] == "recusado" and conserto["decidido_em"]
    assert loja.pedidos == []
    assert arquivo.read_bytes() == ORIGINAIS.read_bytes()


def test_dois_elementos_mudados_sao_dois_consertos(
    criar_servico: CriarServico, pedido: Pedido
) -> None:
    loja = Loja()
    with site_no_ar(VERSOES["C"], loja) as url:
        servico = criar_servico(url)
        execucao = decidir(servico, servico.rodar(pedido), True)
        assert execucao["situacao"] == "aguardando"
        assert [c["passo"] for c in execucao["consertos"]] == ["preencher_usuario", "buscar"]
        execucao = decidir(servico, execucao, True)
    assert execucao["situacao"] == "concluido"
    assert len(loja.pedidos) == 1


def test_falha_depois_do_envio_nao_repete_o_pedido(
    criar_servico: CriarServico, pedido: Pedido
) -> None:
    loja = Loja()
    certo = PorCss(tipo="css", valor=".numero-do-pedido")
    with site_no_ar(VERSOES["E"], loja) as url:
        servico = criar_servico(url, lambda: ModeloFixo(certo))
        execucao = servico.rodar(pedido)
        assert execucao["situacao"] == "aguardando" and len(loja.pedidos) == 1
        execucao = decidir(servico, execucao, True)
    assert execucao["situacao"] == "concluido" and execucao["numero"] == "PED-00001"
    assert len(loja.pedidos) == 1


def test_no_maximo_tres_propostas(criar_servico: CriarServico, pedido: Pedido) -> None:
    modelo = ModeloFixo(ERRADO, FalhaDoModelo("503"), ERRADO)
    with site_no_ar(VERSOES["B"]) as url:
        execucao = criar_servico(url, lambda: modelo).rodar(pedido)
    assert execucao["situacao"] == "escalado" and "3 propostas" in execucao["motivo"]
    # O modelo recebe o que já foi recusado, com o motivo.
    assert [len(c.recusadas) for c in modelo.casos] == [0, 1, 2]
    assert modelo.casos[1].recusadas[0].localizador == ERRADO
    assert "enviar_pedido" in modelo.casos[1].recusadas[0].motivo


def test_imagem_so_vai_quando_o_html_nao_basta(criar_servico: CriarServico, pedido: Pedido) -> None:
    modelo = ModeloFixo(None, None)
    with site_no_ar(VERSOES["B"]) as url:
        execucao = criar_servico(url, lambda: modelo).rodar(pedido)
    primeiro, segundo = modelo.casos
    assert primeiro.tela is None
    assert segundo.tela and segundo.tela.startswith(b"\x89PNG")
    # Sem equivalente nem com a imagem: não gasta a terceira proposta.
    assert execucao["situacao"] == "escalado" and "equivalente" in execucao["motivo"]


def test_sem_chave_escala_explicando(criar_servico: CriarServico, pedido: Pedido) -> None:
    configuracao = Settings(provedor="gemini", gemini_api_key=SecretStr(""))
    with site_no_ar(VERSOES["B"]) as url:
        execucao = criar_servico(url, lambda: criar_modelo(configuracao)).rodar(pedido)
    assert execucao["situacao"] == "escalado" and "GEMINI_API_KEY" in execucao["motivo"]


def test_nao_aplica_se_o_arquivo_mudou_durante_a_espera(
    criar_servico: CriarServico, pedido: Pedido, arquivo: Path
) -> None:
    with site_no_ar(VERSOES["B"]) as url:
        servico = criar_servico(url)
        execucao = servico.rodar(pedido)
        mudado = arquivo.read_text(encoding="utf-8").replace("#btn-enviar", "#mudei-na-mao")
        arquivo.write_text(mudado, encoding="utf-8")
        execucao = decidir(servico, execucao, True)
    assert execucao["situacao"] == "escalado" and "mudou depois" in execucao["motivo"]
    assert execucao["consertos"][0]["situacao"] == "nao_aplicado"
    assert arquivo.read_text(encoding="utf-8") == mudado


def test_decisao_repetida_e_decisao_contraria(criar_servico: CriarServico, pedido: Pedido) -> None:
    with site_no_ar(VERSOES["B"]) as url:
        servico = criar_servico(url)
        id: UUID = servico.rodar(pedido)["consertos"][0]["id"]
    primeira = servico.registro.decidir(id, True, "ok")
    assert servico.registro.decidir(id, True, "de novo") == primeira
    with pytest.raises(DecisaoConflitante):
        servico.registro.decidir(id, False, "")


def test_uma_execucao_nao_roda_em_dois_lugares(criar_servico: CriarServico, pedido: Pedido) -> None:
    servico = criar_servico("http://127.0.0.1:9", sem_modelo)
    id, _ = servico.registro.abrir_execucao(pedido)
    with servico.registro.exclusividade(id, 100), pytest.raises(EmUso):
        servico.continuar(id, espera_ms=100)


@pytest.mark.parametrize(
    "etapa", ["criar_conserto", "marcar_conserto", "registrar_publicacao", "atualizar_execucao"]
)
def test_retoma_de_uma_queda_em_qualquer_gravacao(
    criar_servico: CriarServico,
    pedido: Pedido,
    monkeypatch: pytest.MonkeyPatch,
    etapa: str,
) -> None:
    """R8. Cai uma vez, logo depois da gravação, e volta com um serviço novo."""

    class Queda(BaseException):
        pass

    original: Callable[..., None] = getattr(Registro, etapa)

    def gravar_e_cair(*dados: Any) -> None:
        original(*dados)
        monkeypatch.setattr(Registro, etapa, original)
        raise Queda

    monkeypatch.setattr(Registro, etapa, gravar_e_cair)
    loja = Loja()
    quedas = 0
    execucao: dict[str, Any] = {}
    with site_no_ar(VERSOES["B"], loja) as url:
        while execucao.get("situacao") != "concluido":
            servico = criar_servico(url)
            try:
                [execucao] = servico.retomar_interrompidas() or [servico.rodar(pedido)]
            except Queda:
                quedas += 1
                assert quedas == 1
                continue
            if execucao["situacao"] == "aguardando":
                servico.registro.decidir(execucao["consertos"][0]["id"], True, "")
    assert quedas == 1
    assert len(execucao["consertos"]) == 1 and len(loja.pedidos) == 1
