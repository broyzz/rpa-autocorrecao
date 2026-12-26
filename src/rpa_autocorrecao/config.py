"""Configurações lidas do ambiente ou do arquivo .env."""

from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    log_level: str = "INFO"

    # Navegador: "msedge" ou "chrome" usam o instalado. Vazio usa o Chromium do Playwright.
    navegador_canal: str = "msedge"
    headless: bool = True
    tempo_limite_ms: int = 3000  # espera por cada elemento ou página

    # O robô só abre endereços da mesma origem (protocolo, host e porta) deste site ou dos extras.
    site_url: str = "http://127.0.0.1:8010"
    enderecos_permitidos: list[str] = []
    site_usuario: str = "robo"
    site_senha: SecretStr = SecretStr("senha-de-teste")  # do site de demonstração

    arquivo_localizadores: Path = Path("localizadores.json")
    pasta_saidas: Path = Path("saidas")  # evidências e diferenças

    database_url: str = "postgresql://rpa:rpa@127.0.0.1:5445/rpa"
    banco_esquema: str = "public"
    api_url: str = "http://127.0.0.1:8005"  # só para montar o link da aprovação

    # Repositório (dono/nome) que recebe o pull request. Vazio, só grava as diferenças em arquivo.
    github_repositorio: str = ""

    # Quem aprova consertos usa este token. Vazio, ninguém aprova.
    aprovador_token: SecretStr = SecretStr("")

    # Só é usado quando um elemento do site muda.
    provedor: Literal["gemini", "simulado"] = "gemini"
    gemini_api_key: SecretStr = SecretStr("")
    modelo: str = "gemini-3.5-flash-lite"


settings = Settings()
