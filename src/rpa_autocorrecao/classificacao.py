"""Descobre o tipo da falha com regras fixas, antes de qualquer chamada a modelo."""

from typing import Literal

from rpa_autocorrecao.evidencias import Evidencia

Classe = Literal["elemento_alterado", "site_fora_do_ar", "dado_invalido", "causa_desconhecida"]


def esta_na_pagina(caminho: str, esperado: str) -> bool:
    """O passo que lê o número acontece em /pedidos/<número>. Os outros têm o caminho completo."""
    if esperado.endswith("/"):
        return caminho.startswith(esperado) and caminho.removeprefix(esperado).isdigit()
    return caminho == esperado


def classificar(e: Evidencia) -> tuple[Classe, str]:
    """Devolve a classe e o motivo. Na dúvida, a causa é desconhecida e uma pessoa assume."""
    if e.caminho == "erro-do-navegador:" and e.bloqueados:
        return "causa_desconhecida", "o site levou a um endereço fora da lista permitida"
    if e.status_http is not None and e.status_http >= 500:
        return "site_fora_do_ar", f"o site respondeu com o erro {e.status_http}"
    if e.caminho == "erro-do-navegador:" or e.status_http is None:
        return "site_fora_do_ar", "o site não respondeu"
    if e.alertas:
        return "dado_invalido", f"o site avisou: {' '.join(e.alertas)}"
    if not esta_na_pagina(e.caminho, e.caminho_esperado):
        return "causa_desconhecida", f"página inesperada: {e.caminho}"
    if e.encontrados == 0:
        return "elemento_alterado", "o localizador não encontra mais nada na página certa"
    if e.encontrados > 1:
        return "elemento_alterado", f"o localizador encontra {e.encontrados} elementos"
    return "causa_desconhecida", f"o elemento existe, mas o passo falhou: {e.erro}"
