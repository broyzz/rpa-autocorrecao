# rpa-autocorrecao

Robô de navegador que propõe consertos quando o site muda

Em desenvolvimento. O plano está em [docs/spec.md](docs/spec.md).

## Como rodar

```powershell
uv sync
Copy-Item .env.example .env
uv run python -m rpa_autocorrecao.main
```

## Qualidade

```powershell
uv run pytest
uv run ruff check .
uv run mypy
```
