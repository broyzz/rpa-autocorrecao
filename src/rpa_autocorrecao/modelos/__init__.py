from rpa_autocorrecao.config import Settings
from rpa_autocorrecao.modelos.base import Modelo


class SemChave(Exception):
    """Falta a chave do provedor escolhido."""


def criar_modelo(configuracao: Settings) -> Modelo:
    """Importa só o provedor usado: o SDK do Gemini demora para carregar."""
    if configuracao.provedor == "simulado":
        from rpa_autocorrecao.modelos.simulado import ModeloSimulado

        return ModeloSimulado()
    chave = configuracao.gemini_api_key.get_secret_value()
    if not chave:
        raise SemChave("preencha GEMINI_API_KEY no .env ou use PROVEDOR=simulado")
    from rpa_autocorrecao.modelos.gemini import ModeloGemini

    return ModeloGemini(chave, configuracao.modelo)
