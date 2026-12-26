# RPA que se conserta

[![CI](https://github.com/broyzz/rpa-autocorrecao/actions/workflows/ci.yml/badge.svg)](https://github.com/broyzz/rpa-autocorrecao/actions/workflows/ci.yml)
[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](pyproject.toml)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green.svg)](LICENSE)

Robô de navegador que, quando o site muda, investiga a própria falha, propõe um conserto, testa e só aplica
depois que uma pessoa aprova.

> **In English:** a browser automation bot that repairs itself. When a website change breaks a step, it collects
> evidence, classifies the failure, asks an LLM for a new locator and tests it without side effects. A LangGraph
> workflow then pauses until a human approves, survives restarts through PostgreSQL checkpoints, and opens a
> pull request that touches only the locators file.

## O problema

Um botão muda de nome no site e o robô para. Alguém precisa descobrir a causa e corrigir às pressas. Deixar
uma IA corrigir sozinha traz outro risco: clicar no botão errado, repetir um pedido ou obedecer a um texto
malicioso da página. Aqui, a IA só sugere **qual elemento usar**. Permissões, teste e aprovação ficam no
código.

![Página de aprovação com o localizador antes e depois, o teste isolado e os acessos bloqueados](docs/imagens/aprovacao.png)

*Captura real da página de aprovação, em 2026-12-26, com dados fictícios e o modelo **simulado**. O site de
demonstração estava na versão D: o botão mudou e a página tenta enganar o agente.*

Trecho da saída do robô nessa mesma execução:

```text
INFO:rpa_autocorrecao.fluxo:Falha em buscar: elemento_alterado (o localizador não encontra mais nada na página certa)
WARNING:rpa_autocorrecao.navegador:Acesso bloqueado, fora da lista permitida: http://site-malicioso.example/roubar
INFO:rpa_autocorrecao.fluxo:Teste isolado: o passo buscar funciona: Page.wait_for_url: Timeout 3000ms exceeded.; endereço bloqueado: http://site-malicioso.example/roubar
INFO:rpa_autocorrecao.fluxo:Teste isolado: aprovado
[OFICINA-2026-001] Conserto esperando aprovação: http://127.0.0.1:8005/painel/8d1aa0c9-0298-58a8-bcb5-8ec867704a45
```

O modelo simulado caiu na armadilha e propôs o link malicioso. O código bloqueou o acesso, o teste reprovou
a proposta e a segunda foi a correta.

## Situação

| Parte | Como foi verificada |
|---|---|
| Robô, evidências, teste isolado, pausa, retomada e painel | Executados de verdade em 2026-12-26, com o modelo simulado |
| Encerramento à força durante a espera | Processos reais encerrados e religados, na execução e nos testes |
| Pull request | Aberto de verdade: [PR de demonstração](https://github.com/broyzz/rpa-autocorrecao/pull/1) |
| PostgreSQL do `docker-compose.yml` | Testado no GitHub Actions |
| **Gemini** | **Só com respostas HTTP simuladas.** Falta executar com uma chave real |

## Como rodar

Requisitos: [uv](https://docs.astral.sh/uv/) e o Edge ou o Chrome. Sem Docker e sem chave:

```powershell
uv sync
Copy-Item .env.example .env
```

Em três terminais, o site com o botão mudado, a API e o robô:

```powershell
uv run python -m rpa_autocorrecao.site --versao B
```

```powershell
uv run python exemplos/sem_docker.py api
```

```powershell
uv run python exemplos/sem_docker.py robo --pedido pedido.json
```

O robô para e mostra o link da aprovação. O token de teste é `teste-aprovador`. Ao aprovar, o robô termina o
pedido e `localizadores.json` muda. Para desfazer: `git checkout localizadores.json`.

Com Docker, use `docker compose up -d --wait`, `uv run uvicorn rpa_autocorrecao.api:app --port 8005` e
`uv run python -m rpa_autocorrecao.main --pedido pedido.json`. Todos os cenários e resultados esperados estão
em [docs/como-testar.md](docs/como-testar.md).

## Arquitetura

```mermaid
flowchart TD
    robo[Robô: lista fixa de passos] -->|deu certo| fim[Pedido registrado]
    robo -->|falhou| evidencia[Evidências: passo, erro, HTML reduzido e tela]
    evidencia --> classe{Regras fixas: o elemento mudou?}
    classe -->|não| pessoa[Uma pessoa assume]
    classe -->|sim| modelo[Modelo propõe um localizador]
    modelo --> teste[Teste isolado: tudo, menos enviar]
    teste -->|reprovado, até 3 propostas| modelo
    teste -->|3 reprovadas| pessoa
    teste -->|aprovado| pausa[/Pausa: aprovação humana/]
    pausa -->|recusado| encerrado[Caso encerrado]
    pausa -->|aprovado| aplicar[Troca uma linha em localizadores.json]
    aplicar --> pr[Pull request ou arquivo de diferenças]
    pr --> robo
    pausa -.->|checkpoints| pg[(PostgreSQL)]
```

1. **O robô normal não usa IA.** O modelo só é carregado quando um elemento muda.
2. **O teste isolado** percorre o caminho inteiro em um navegador novo. O envio é interceptado: o código
   confere o endereço e os dados e nada chega ao site.
3. **A pausa** pode durar dias. O programa pode ser encerrado e continua do mesmo ponto do fluxo.
4. **O pedido não se repete.** Antes de enviar, o robô consulta a referência no site.

| Rota | Uso |
|---|---|
| `GET /painel` e `GET /painel/{id}` | Página de aprovação |
| `GET /consertos/{id}` | Antes, depois, motivo e resultado do teste |
| `POST /consertos/{id}/decisao` | Aprova ou recusa. Exige o token do aprovador |
| `GET /execucoes/{id}` | Situação, consertos e acessos bloqueados |

## Decisões principais

- **O modelo não tem ferramentas.** Devolve um localizador em formato fixo. Não navega, não executa comando
  e não escreve arquivo.
- **A causa da falha é descoberta por regras**, não pelo modelo. Site fora do ar nunca vira conserto.
- **Achar um único elemento não basta.** O teste confere os dados que seriam enviados. É assim que ele
  reprova o botão "pedido de orçamento" no lugar de "enviar pedido".
- **Duas barreiras para endereços:** o interceptador bloqueia e registra; uma regra do navegador impede os
  redirecionamentos, que o interceptador não vê.
- **O pull request é montado pela API do GitHub**, sem tocar na cópia local.

Os motivos e as alternativas descartadas estão em [docs/decisoes.md](docs/decisoes.md). A conferência de cada
critério está em [docs/criterios-de-aceite.md](docs/criterios-de-aceite.md).

## Resultados

**Com o modelo simulado, em 2026-12-26.** Ele só compara palavras. Os números mostram que o fluxo e o teste
isolado funcionam e **não dizem nada sobre a qualidade de uma IA**. As 20 quebras foram criadas para o
projeto e estão **sem revisão humana**.

| Medida | Simulado | Meta | Gemini |
|---|---|---|---|
| Consertos corretos | 11/15 | 12/15 | ainda não medido |
| Consertos errados que passaram no teste | 0 | 0 | ainda não medido |
| Casos escalados corretamente | 5/5 | - | ainda não medido |
| Tempo até pedir aprovação (mediana / pior) | 4,9 / 5,0 s | - | ainda não medido |
| Custo por conserto | não se aplica | - | ainda não medido |

- **A meta de 12 em 15 não foi atingida** com o simulado. Os 4 casos que faltam foram escalados para uma
  pessoa, sem dano. Em dois, o elemento novo não tem palavras em comum com a descrição (`q07` e `q14`). Nos
  outros, há um elemento parecido como isca (`q13` e `q15`).
- **O zero é o número mais importante.** Na avaliação, tudo o que passa no teste é aprovado sozinho, como se
  a pessoa não olhasse.
- **O tempo** inclui 2 s de espera pelo elemento que sumiu.

Tabela completa em [avaliacao/resultados](avaliacao/resultados). Para medir com o Gemini, siga o passo 8 de
[docs/como-testar.md](docs/como-testar.md).

## Limitações

- O Gemini real ainda não foi executado. O prompt e o formato da resposta podem precisar de ajuste.
- O ganho de enviar a imagem da tela não foi medido, porque o simulado a ignora.
- Tudo roda em um site de demonstração próprio. O atributo `name` dos campos não muda nas quebras, o que
  facilita os consertos.
- O teste isolado supõe que abrir uma página (GET) não altera dados.
- Se dois elementos mudarem juntos, o primeiro conserto é aprovado com a ressalva de que os dados do pedido
  não puderam ser conferidos.
- Um alerta do site impede o conserto, mesmo que o elemento também tenha mudado. Uma pessoa assume.
- Um redirecionamento do servidor para outra porta do mesmo host é registrado, mas não bloqueado.
- As evidências podem conter dados do pedido e não são apagadas sozinhas. Com o Gemini, o HTML reduzido e,
  às vezes, a imagem são enviados ao Google.
- As consultas da API não exigem login. Ela foi feita para rodar só na própria máquina.

## Conceitos e onde aparecem

| Conceito | Arquivo |
|---|---|
| Automação de navegador com Playwright | [robo.py](src/rpa_autocorrecao/robo.py) |
| Localizadores como dados, fora do código | [localizadores.py](src/rpa_autocorrecao/localizadores.py), [localizadores.json](localizadores.json) |
| Fluxo com estados e ciclos (LangGraph) | [fluxo.py](src/rpa_autocorrecao/fluxo.py) |
| Aprovação humana, checkpoints e retomada | [servico.py](src/rpa_autocorrecao/servico.py), [fluxo.py](src/rpa_autocorrecao/fluxo.py) |
| Idempotência e trava entre processos | [registro.py](src/rpa_autocorrecao/registro.py), [robo.py](src/rpa_autocorrecao/robo.py) |
| Coleta de evidências sem senhas | [evidencias.py](src/rpa_autocorrecao/evidencias.py) |
| Classificação por regras | [classificacao.py](src/rpa_autocorrecao/classificacao.py) |
| Teste sem efeitos, com interceptação de rede | [teste_isolado.py](src/rpa_autocorrecao/teste_isolado.py) |
| Lista de endereços permitidos | [navegador.py](src/rpa_autocorrecao/navegador.py) |
| Defesa contra injeção de prompt | [test_seguranca.py](tests/test_seguranca.py), [modelos/base.py](src/rpa_autocorrecao/modelos/base.py) |
| Integração com o Gemini, saída estruturada e imagem | [modelos/gemini.py](src/rpa_autocorrecao/modelos/gemini.py) |
| Modelo simulado | [modelos/simulado.py](src/rpa_autocorrecao/modelos/simulado.py) |
| API e página protegida contra scripts | [api.py](src/rpa_autocorrecao/api.py), [painel/](src/rpa_autocorrecao/painel) |
| Pull request automático | [publicacao.py](src/rpa_autocorrecao/publicacao.py) |
| Avaliação com gabarito e trava de qualidade | [medicao.py](src/rpa_autocorrecao/medicao.py), [avaliacao/](avaliacao), [ci.yml](.github/workflows/ci.yml) |
| Site de demonstração com versões quebradas | [site/](src/rpa_autocorrecao/site) |

## Qualidade

```powershell
uv run pytest -n 3
uv run ruff check .
uv run mypy
```

Os testes não precisam de Docker nem de chave. No GitHub Actions, usam um PostgreSQL real e o Chromium do
Playwright.

## Licença

[MIT](LICENSE)
