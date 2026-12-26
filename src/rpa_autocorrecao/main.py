"""Roda o robô.

Uso: uv run python -m rpa_autocorrecao.main --pedido pedido.json
     uv run python -m rpa_autocorrecao.main --retomar

Códigos de saída: 0 concluído, 1 precisa de uma pessoa, 3 esperando aprovação.
"""

import argparse
import logging
import sys
from pathlib import Path
from typing import Any

from rpa_autocorrecao.config import settings
from rpa_autocorrecao.montagem import servico_no_ar
from rpa_autocorrecao.pedido import Pedido


def descrever(execucao: dict[str, Any]) -> tuple[str, int]:
    motivo = (execucao["motivo"] or "").rstrip(".")
    match execucao["situacao"]:
        case "concluido":
            return f"Pedido {execucao['numero']} registrado.", 0
        case "aguardando":
            id = next(c["id"] for c in execucao["consertos"] if c["situacao"] == "pendente")
            return f"Conserto esperando aprovação: {settings.api_url}/painel/{id}", 3
        case "recusado":
            return f"Encerrado: {motivo}.", 1
        case _:
            return f"Uma pessoa precisa assumir ({execucao['classe']}): {motivo}.", 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Cadastra um pedido no site")
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--pedido", type=Path, help="arquivo JSON com o pedido")
    grupo.add_argument(
        "--retomar", action="store_true", help="continua o que foi interrompido ou já decidido"
    )
    opcoes = parser.parse_args()
    logging.basicConfig(level=settings.log_level)
    pedido = opcoes.pedido and Pedido.model_validate_json(opcoes.pedido.read_text("utf-8"))
    with servico_no_ar() as servico:
        execucoes = [servico.rodar(pedido)] if pedido else servico.retomar_interrompidas()
    codigo = 0
    for execucao in execucoes:
        texto, saida = descrever(execucao)
        print(f"[{execucao['referencia']}] {texto}")
        codigo = max(codigo, saida)
    if not execucoes:
        print("Nada para retomar.")
    sys.exit(codigo)


if __name__ == "__main__":
    main()
