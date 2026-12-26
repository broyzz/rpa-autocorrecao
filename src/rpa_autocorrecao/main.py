"""Roda o robô.

Uso: uv run python -m rpa_autocorrecao.main --pedido pedido.json
"""

import argparse
import logging
import sys
from pathlib import Path

from rpa_autocorrecao import localizadores
from rpa_autocorrecao.config import settings
from rpa_autocorrecao.navegador import Permissoes, abrir_contexto, abrir_navegador
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.robo import Execucao, FalhaNoPasso, executar


def rodar(pedido: Pedido) -> Execucao:
    permissoes = Permissoes.do_site(settings.site_url)
    with abrir_navegador(permissoes) as navegador:
        pagina = abrir_contexto(navegador, permissoes).new_page()
        return executar(
            pagina, settings.site_url, localizadores.ler(settings.arquivo_localizadores), pedido
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Cadastra um pedido no site")
    parser.add_argument("--pedido", type=Path, required=True)
    opcoes = parser.parse_args()
    logging.basicConfig(level=settings.log_level)
    try:
        execucao = rodar(Pedido.model_validate_json(opcoes.pedido.read_text(encoding="utf-8")))
    except FalhaNoPasso as falha:
        sys.exit(f"O robô parou no passo {falha.passo.nome}: {falha.motivo}")
    print(f"Pedido {execucao.numero}{' já existia' if execucao.ja_existia else ' criado'}.")


if __name__ == "__main__":
    main()
