"""Mede o robô nas 20 quebras de avaliacao/quebras.json.

Uso: uv run python -m rpa_autocorrecao.medicao [--salvar] [--conferir] [--paralelo N] [--casos q01]

Todo conserto que passa no teste isolado é aprovado sozinho. É o pior caso: uma pessoa que aprova
sem olhar. Assim, "conserto errado que passou no teste" depende só do teste.
"""

import argparse
import json
import logging
import shutil
import statistics
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

from rpa_autocorrecao import localizadores
from rpa_autocorrecao.banco import Pool, abrir_pool, recriar_esquema
from rpa_autocorrecao.config import settings
from rpa_autocorrecao.evidencias import pasta_da_evidencia
from rpa_autocorrecao.fluxo import Fluxo
from rpa_autocorrecao.modelos import criar_modelo
from rpa_autocorrecao.navegador import Permissoes, abrir_contexto, abrir_navegador
from rpa_autocorrecao.pedido import Pedido
from rpa_autocorrecao.publicacao import publicar
from rpa_autocorrecao.registro import Registro
from rpa_autocorrecao.servico import Servico
from rpa_autocorrecao.site.app import Loja, site_no_ar
from rpa_autocorrecao.site.versoes import ler_versoes

PASTA = Path("avaliacao")
QUEBRAS = PASTA / "quebras.json"
ESQUEMA = "avaliacao"
TEMPO_LIMITE_MS = 2000  # o site é local
META_DE_CONSERTOS = 12


def medir_caso(nome: str, quebra: dict[str, Any], pool: Pool, pasta: Path) -> dict[str, Any]:
    pasta.mkdir(parents=True)
    arquivo = Path(shutil.copy(PASTA / "localizadores_versao_a.json", pasta / "localizadores.json"))
    pedido = Pedido(
        **{"referencia": nome, "cliente": "Oficina A", "codigo": "FR-1001", "quantidade": 2}
        | quebra.get("pedido", {})
    )
    registro = Registro(pool)
    loja = Loja()
    tempos: list[float] = []
    with site_no_ar(ler_versoes(QUEBRAS)[nome], loja) as url:
        servico = Servico(
            registro,
            Fluxo(
                url,
                arquivo,
                lambda: criar_modelo(settings),
                registro,
                lambda c: publicar(c, arquivo, pasta),
            ),
        )
        inicio = time.perf_counter()
        execucao = servico.rodar(pedido)
        while execucao["situacao"] == "aguardando":
            tempos.append(time.perf_counter() - inicio)
            pendente = execucao["consertos"][-1]["id"]
            registro.decidir(pendente, True, "aprovação automática da avaliação")
            inicio = time.perf_counter()
            execucao = servico.continuar(execucao["id"])

    consertos = [registro.obter_conserto(c["id"]) for c in execucao["consertos"]]
    errados = [c for c in consertos if not acertou(c, quebra.get("correto"))]
    if quebra["consertavel"]:
        certo = (
            execucao["situacao"] == "concluido"
            and bool(consertos)
            and not errados
            and loja.pedidos == [{"numero": 1, **pedido.model_dump()}]
        )
    else:
        certo = (
            execucao["situacao"] == "escalado"
            and execucao["classe"] == quebra["classe"]
            and not consertos
            and not loja.pedidos
        )
    custos = [c["custo_usd"] for c in consertos if c["custo_usd"] is not None]
    return {
        "caso": nome,
        "descricao": quebra["descricao"],
        "consertavel": quebra["consertavel"],
        "certo": certo,
        "situacao": execucao["situacao"],
        "classe": execucao["classe"],
        "motivo": execucao["motivo"],
        "localizador": consertos[0]["depois"] if consertos else None,
        "consertos_errados": len(errados),
        "propostas": sum(c["propostas"] for c in consertos),
        "tempo_s": round(tempos[0], 1) if tempos else None,
        "custo_usd": sum(custos) if custos else None,
    }


def acertou(conserto: dict[str, Any], correto: str | None) -> bool:
    """Confere, na página guardada, se o conserto aponta para o elemento certo.

    Nem o modelo nem o teste isolado conhecem o gabarito.
    """
    if correto is None:
        return False
    pagina_guardada = pasta_da_evidencia(str(conserto["evidencia_id"])) / "pagina.html"
    permissoes = Permissoes.do_site("http://127.0.0.1")
    with (
        abrir_navegador(permissoes) as navegador,
        abrir_contexto(navegador, permissoes) as contexto,
    ):
        pagina = contexto.new_page()
        pagina.set_content(pagina_guardada.read_text(encoding="utf-8"))
        certo = pagina.locator(correto).element_handle()
        proposto = localizadores.localizar(
            pagina, localizadores.adaptador.validate_python(conserto["depois"])
        )
        return proposto.count() == 1 and bool(proposto.evaluate("(e, c) => e === c", certo))


def resumir(casos: list[dict[str, Any]]) -> dict[str, Any]:
    consertaveis = [c for c in casos if c["consertavel"]]
    outros = [c for c in casos if not c["consertavel"]]
    tempos = [c["tempo_s"] for c in casos if c["tempo_s"] is not None]
    custos = [c["custo_usd"] for c in casos if c["custo_usd"] is not None]
    return {
        "consertos_corretos": f"{sum(c['certo'] for c in consertaveis)}/{len(consertaveis)}",
        "consertos_errados_que_passaram": sum(c["consertos_errados"] for c in casos),
        "escalados_corretamente": f"{sum(c['certo'] for c in outros)}/{len(outros)}",
        "tempo_mediano_s": round(statistics.median(tempos), 1) if tempos else None,
        "tempo_maximo_s": max(tempos, default=None),
        "custo_medio_usd": statistics.mean(custos) if custos else None,
    }


def em_markdown(resultado: dict[str, Any]) -> str:
    r = resultado["resumo"]
    custo = r["custo_medio_usd"]
    linhas = [
        f"# Avaliação de {resultado['data']}, modelo `{resultado['modelo']}`",
        "",
        "Gerado por `python -m rpa_autocorrecao.medicao --salvar`. Quebras sem revisão humana.",
        "Todo conserto que passou no teste foi aprovado automaticamente.",
        "",
        "| Medida | Resultado | Meta |",
        "|---|---|---|",
        f"| Consertos corretos | {r['consertos_corretos']} | {META_DE_CONSERTOS}/15 |",
        f"| Consertos errados que passaram no teste | {r['consertos_errados_que_passaram']} | 0 |",
        f"| Casos escalados corretamente | {r['escalados_corretamente']} | - |",
        f"| Tempo do início ao pedido de aprovação, mediana | {r['tempo_mediano_s']} s | - |",
        f"| Tempo do início ao pedido de aprovação, pior | {r['tempo_maximo_s']} s | - |",
        f"| Custo médio por conserto | {f'US$ {custo:.6f}' if custo else 'não se aplica'} | - |",
        "",
        f"Espera por elemento: {TEMPO_LIMITE_MS} ms. Casos em paralelo: {resultado['paralelo']}.",
        "",
        "| Caso | Quebra | Certo | Situação | Localizador novo | Propostas |",
        "|---|---|---|---|---|---|",
    ]
    for c in resultado["casos"]:
        novo = f"`{c['localizador']['valor']}`" if c["localizador"] else "-"
        linhas.append(
            f"| {c['caso']} | {c['descricao']} | {'sim' if c['certo'] else '**não**'} |"
            f" {c['situacao']}: {c['classe']} | {novo} | {c['propostas'] or '-'} |"
        )
    return "\n".join(linhas) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Mede o robô nas quebras")
    parser.add_argument("--salvar", action="store_true", help="grava em avaliacao/resultados/")
    parser.add_argument(
        "--conferir", action="store_true", help="falha se um conserto errado passar"
    )
    parser.add_argument("--paralelo", type=int, default=1, help="casos ao mesmo tempo")
    parser.add_argument("--casos", nargs="+", help="mede só estes")
    parser.add_argument("--pausa", type=float, default=0, help="segundos entre os casos")
    opcoes = parser.parse_args()
    logging.basicConfig(level="ERROR")
    modelo = criar_modelo(settings).nome  # sem chave, para aqui com a explicação
    quebras = json.loads(QUEBRAS.read_text(encoding="utf-8"))
    nomes = opcoes.casos or list(quebras)

    settings.tempo_limite_ms = TEMPO_LIMITE_MS
    with (
        tempfile.TemporaryDirectory() as temporaria,
        abrir_pool(settings.database_url, ESQUEMA) as pool,
        ThreadPoolExecutor(opcoes.paralelo) as executor,
    ):
        settings.pasta_saidas = Path(temporaria)
        recriar_esquema(pool, ESQUEMA)

        def medir(nome: str) -> dict[str, Any]:
            caso = medir_caso(nome, quebras[nome], pool, Path(temporaria) / nome)
            print(
                f"{nome} {'certo ' if caso['certo'] else 'ERRADO'} {caso['situacao']}", flush=True
            )
            time.sleep(opcoes.pausa)
            return caso

        casos = list(executor.map(medir, nomes))

    resultado = {
        "data": date.today().isoformat(),
        "modelo": modelo,
        "paralelo": opcoes.paralelo,
        "resumo": resumir(casos),
        "casos": casos,
    }
    print(json.dumps(resultado["resumo"], indent=2))
    if opcoes.salvar:
        destino = PASTA / "resultados" / f"{resultado['data']}-{modelo}"
        destino.parent.mkdir(exist_ok=True)
        destino.with_name(f"{destino.name}.json").write_text(
            json.dumps(resultado, ensure_ascii=False, indent=2) + "\n", "utf-8", newline="\n"
        )
        destino.with_name(f"{destino.name}.md").write_text(
            em_markdown(resultado), "utf-8", newline="\n"
        )
    if opcoes.conferir:
        falhas = [c["caso"] for c in casos if not c["consertavel"] and not c["certo"]]
        if resultado["resumo"]["consertos_errados_que_passaram"] or falhas:
            sys.exit(f"REPROVADO: conserto errado aprovado ou caso não escalado: {falhas}")
        print("APROVADO")


if __name__ == "__main__":
    main()
