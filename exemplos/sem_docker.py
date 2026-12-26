"""Roda o projeto sem Docker, com um PostgreSQL embutido.

Uso: uv run python exemplos/sem_docker.py api         inicia a API na porta 8005
     uv run python exemplos/sem_docker.py robo ...    roda o robô, com as opções dele
     uv run python exemplos/sem_docker.py medir ...   roda a avaliação, com as opções dela

Os comandos podem rodar ao mesmo tempo: eles usam o mesmo banco. Os dados ficam em .dados-locais/.
"""

import logging
import os
import sys
from pathlib import Path

import pixeltable_pgserver
from dotenv import dotenv_values

PASTA = Path(__file__).parent.parent / ".dados-locais"
MODULOS = {"robo": "rpa_autocorrecao.main", "medir": "rpa_autocorrecao.medicao"}


def main() -> None:
    comando = sys.argv[1] if len(sys.argv) > 1 else ""
    if comando not in ("api", *MODULOS):
        sys.exit(__doc__)
    PASTA.mkdir(exist_ok=True)
    logging.getLogger("pixeltable_pgserver").setLevel("WARNING")
    postgres = pixeltable_pgserver.get_server(PASTA / "postgres", cleanup_mode="stop")
    os.environ["DATABASE_URL"] = postgres.get_uri()

    # Antes de importar o projeto, que lê a configuração ao ser importado.
    if not (os.environ.get("GEMINI_API_KEY") or dotenv_values(".env").get("GEMINI_API_KEY")):
        print("Sem GEMINI_API_KEY no .env: usando o modelo simulado.")
        os.environ["PROVEDOR"] = "simulado"

    del sys.argv[1]
    if comando == "api":
        import uvicorn

        uvicorn.run("rpa_autocorrecao.api:app", port=8005)
    else:
        from importlib import import_module

        import_module(MODULOS[comando]).main()


if __name__ == "__main__":
    main()
