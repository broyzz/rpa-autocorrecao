import pytest
from conftest import ORIGINAIS, RAIZ
from pydantic import ValidationError

from rpa_autocorrecao import localizadores
from rpa_autocorrecao.localizadores import LocalizadorMudou, PorCss, PorPapel, adaptador
from rpa_autocorrecao.robo import PASSOS

NOVO = PorPapel(tipo="papel", papel="button", valor="Entrar")
ANTIGO = PorCss(tipo="css", valor="#btn-entrar")


@pytest.mark.parametrize("arquivo", [RAIZ / "localizadores.json", ORIGINAIS])
def test_arquivo_tem_todos_os_elementos_do_robo(arquivo) -> None:  # type: ignore[no-untyped-def]
    assert {p.elemento for p in PASSOS} == set(localizadores.ler(arquivo))


@pytest.mark.parametrize(
    "dados",
    [
        {"tipo": "css", "valor": "xpath=//button"},
        {"tipo": "css", "valor": "//button"},
        {"tipo": "css", "valor": "form >> button"},
        {"tipo": "css", "valor": "text=Entrar"},
        {"tipo": "css", "valor": ""},
        {"tipo": "css", "valor": "a" * 201},
        {"tipo": "css", "valor": "#a", "script": "alert(1)"},
        {"tipo": "javascript", "valor": "alert(1)"},
        {"tipo": "papel", "papel": "document", "valor": "x"},
    ],
)
def test_recusa_localizador_fora_do_formato(dados: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        adaptador.validate_python(dados)


def test_aceita_css_com_atributo() -> None:
    adaptador.validate_python({"tipo": "css", "valor": "input[name='usuario']"})


def test_troca_muda_uma_unica_linha() -> None:
    texto = ORIGINAIS.read_text(encoding="utf-8")
    novo = localizadores.trocar_no_texto(texto, "botao_entrar", ANTIGO, NOVO)
    pares = zip(texto.splitlines(), novo.splitlines(), strict=True)
    assert [(a, d) for a, d in pares if a != d] == [
        (
            '    "localizador": { "tipo": "css", "valor": "#btn-entrar" }',
            '    "localizador": { "tipo": "papel", "papel": "button", "valor": "Entrar" }',
        )
    ]
    # Repetir, como acontece depois de uma queda, não muda nada.
    assert localizadores.trocar_no_texto(novo, "botao_entrar", ANTIGO, NOVO) == novo


def test_nao_troca_se_o_arquivo_mudou_depois_da_proposta() -> None:
    texto = ORIGINAIS.read_text(encoding="utf-8")
    with pytest.raises(LocalizadorMudou):
        localizadores.trocar_no_texto(
            texto, "botao_entrar", PorCss(tipo="css", valor="#outro"), NOVO
        )
