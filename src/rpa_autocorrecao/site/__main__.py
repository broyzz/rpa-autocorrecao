"""Roda o site de demonstração.

Uso: uv run python -m rpa_autocorrecao.site [--versao A] [--porta 8010] [--quebras ARQUIVO]
"""

import argparse
from pathlib import Path

import uvicorn

from rpa_autocorrecao.site.app import criar_site
from rpa_autocorrecao.site.versoes import ler_versoes


def main() -> None:
    parser = argparse.ArgumentParser(description="Site de demonstração")
    parser.add_argument("--versao", default="A")
    parser.add_argument("--porta", type=int, default=8010)
    parser.add_argument("--quebras", type=Path, help="usa as quebras da avaliação como versões")
    opcoes = parser.parse_args()
    versoes = ler_versoes(opcoes.quebras)
    if opcoes.versao not in versoes:
        parser.error(f"versão desconhecida. Opções: {', '.join(versoes)}")
    print(f"Site na versão {opcoes.versao}: http://127.0.0.1:{opcoes.porta}")
    uvicorn.run(
        criar_site(versoes[opcoes.versao]),
        host="127.0.0.1",
        port=opcoes.porta,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
