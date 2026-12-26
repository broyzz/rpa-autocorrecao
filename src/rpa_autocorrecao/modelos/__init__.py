from rpa_autocorrecao.modelos.base import Modelo
from rpa_autocorrecao.modelos.simulado import ModeloSimulado


def criar_modelo() -> Modelo:
    return ModeloSimulado()
