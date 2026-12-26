"""Roda o robô.

Uso: uv run python -m rpa_autocorrecao.main --pedido pedido.json
"""

import argparse
import logging
import sys
from pathlib import Path

from rpa_autocorrecao import localizadores
from rpa_autocorrecao.classificacao import classificar
from rpa_autocorrecao.config import settings
from rpa_autocorrecao.operacao import Passada, rodar_no_site
from rpa_autocorrecao.pedido import Pedido


def rodar(pedido: Pedido) -> Passada:
    return rodar_no_site(localizadores.ler(settings.arquivo_localizadores), pedido)


def main() -> None:
    parser = argparse.ArgumentParser(description="Cadastra um pedido no site")
    parser.add_argument("--pedido", type=Path, required=True)
    opcoes = parser.parse_args()
    logging.basicConfig(level=settings.log_level)
    passada = rodar(Pedido.model_validate_json(opcoes.pedido.read_text(encoding="utf-8")))
    if passada.evidencia:
        classe, motivo = classificar(passada.evidencia)
        print(f"O robô parou no passo {passada.evidencia.passo}. Causa: {classe} ({motivo}).")
        print(f"Evidências: {passada.evidencia.pasta}")
        sys.exit(1)
    execucao = passada.execucao
    assert execucao
    print(f"Pedido {execucao.numero}{' já existia' if execucao.ja_existia else ' criado'}.")


if __name__ == "__main__":
    main()
