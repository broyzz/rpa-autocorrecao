from rpa_autocorrecao.localizadores import Localizador
from rpa_autocorrecao.modelos.base import Caso, Modelo, Proposta, Resposta


def sem_modelo() -> Modelo:
    raise AssertionError("o modelo não deveria ser usado")


class ModeloFixo:
    """Responde o que o teste mandar, na ordem, e guarda o que recebeu."""

    nome = "fixo"

    def __init__(self, *respostas: Localizador | Exception | None, motivo: str = "teste") -> None:
        self.respostas = respostas
        self.casos: list[Caso] = []
        self._motivo = motivo

    def propor(self, caso: Caso) -> Resposta:
        self.casos.append(caso)
        resposta = self.respostas[len(self.casos) - 1]
        if isinstance(resposta, Exception):
            raise resposta
        return Resposta(Proposta(localizador=resposta, motivo=self._motivo))
