# Como testar

Comandos para o PowerShell, na pasta do projeto.

## 1. Preparar

Você precisa do [uv](https://docs.astral.sh/uv/) e do Edge ou do Chrome.

```powershell
uv sync
Copy-Item .env.example .env
```

Usa o Chrome? No `.env`, troque para `NAVEGADOR_CANAL=chrome`. Para ver o robô trabalhando, use
`HEADLESS=false`.

O modelo sem chave é o simulado, que só compara palavras. Nos comandos `exemplos/sem_docker.py`, ele é
escolhido sozinho quando `GEMINI_API_KEY` está vazia. Nos outros, use `PROVEDOR=simulado` no `.env`.

**Com Docker**, suba o banco com `docker compose up -d --wait` e troque os comandos deste guia:

| Sem Docker | Com Docker |
|---|---|
| `uv run python exemplos/sem_docker.py api` | `uv run uvicorn rpa_autocorrecao.api:app --port 8005` |
| `uv run python exemplos/sem_docker.py robo ...` | `uv run python -m rpa_autocorrecao.main ...` |
| `uv run python exemplos/sem_docker.py medir ...` | `uv run python -m rpa_autocorrecao.medicao ...` |

## 2. Robô normal, sem IA

Terminal 1, com o site original:

```powershell
uv run python -m rpa_autocorrecao.site --versao A
```

Terminal 2:

```powershell
uv run python exemplos/sem_docker.py robo --pedido pedido.json
```

Esperado: 11 linhas `Passo concluído` e `Pedido PED-00001 registrado.` Repita o comando: o número é o mesmo,
porque o robô encontra o pedido pela referência. Confira em http://127.0.0.1:8010/api/pedidos.

## 3. O site mudou

Pare o site com `Ctrl+C` e suba a versão B, com outro botão de envio:

```powershell
uv run python -m rpa_autocorrecao.site --versao B
```

Terminal 3, com a API:

```powershell
uv run python exemplos/sem_docker.py api
```

Terminal 2:

```powershell
uv run python exemplos/sem_docker.py robo --pedido pedido.json
```

Esperado: `Falha em enviar_pedido: elemento_alterado`, `Teste isolado: aprovado` e o link da aprovação.
`git status` não mostra mudança em `localizadores.json`, e a lista de pedidos do site está vazia.

## 4. Encerrar o programa durante a espera

Feche o terminal da API à força e inicie-a de novo. Abra o link da aprovação. Esperado: o conserto continua
pendente.

Digite o token `teste-aprovador` e clique em **Aprovar**. Esperado, em alguns segundos: ao recarregar, a
situação é `aplicado`; o site tem um único pedido; `git diff` mostra uma linha mudada em `localizadores.json`.

Desfaça antes de testar outro cenário:

```powershell
git checkout localizadores.json
```

Pela API, em vez da página:

```powershell
$c = (Invoke-RestMethod "http://127.0.0.1:8005/consertos?situacao=pendente")[0]
$corpo = @{ aprovado = $true; comentario = "ok" } | ConvertTo-Json
Invoke-RestMethod -Method Post "http://127.0.0.1:8005/consertos/$($c.id)/decisao" -Headers @{ Authorization = "Bearer teste-aprovador" } -ContentType "application/json" -Body $corpo
```

## 5. Outros cenários

Reinicie o site a cada cenário e desfaça a mudança em `localizadores.json`. Se um cenário deixar um conserto
pendente, decida antes de ir para o próximo: o pedido tem uma só execução aberta por vez.

| O que tentar | Resultado esperado |
|---|---|
| Versão B e **Recusar** | Execução `recusado`, nenhum pedido e arquivo igual |
| Token errado | "Token do aprovador ausente ou inválido." |
| Versão C (dois elementos mudados) | Dois consertos, um depois do outro. O primeiro traz a ressalva "não conferido" |
| Versão D (página maliciosa) | `Acesso bloqueado` no log. O conserto certo aparece na segunda proposta |
| Versão E (falha depois de criar o pedido) | Um conserto para `numero_pedido`. Depois de aprovado, o número é lido e o pedido continua único |
| Site desligado | `site_fora_do_ar`, sem proposta |
| `"codigo": "ZZ-9999"` em `pedido.json`, versão A | `dado_invalido`, sem proposta |
| Uma quebra da avaliação: `uv run python -m rpa_autocorrecao.site --quebras avaliacao/quebras.json --versao q20` | Escalado: o teste reprova o botão de orçamento |
| `Ctrl+C` no robô no meio dos passos e depois `robo --retomar` | Continua e termina com um único pedido |

As evidências de cada falha ficam em `saidas/evidencias/`: `evidencia.json`, `pagina.html` e `tela.png`.

## 6. Pull request

Sem configuração, cada conserto aprovado gera um arquivo em `saidas/consertos/`. Para abrir um pull request de
verdade, entre com `gh auth login`, preencha `GITHUB_REPOSITORIO=dono/nome` no `.env`, reinicie a API e repita
os passos 3 e 4. Esperado: o endereço do PR na página do conserto, com um só arquivo alterado.

Exemplo real: https://github.com/broyzz/rpa-autocorrecao/pull/1

## 7. Testes e avaliação

```powershell
uv run pytest -n 3
```

Esperado: todos passam em cerca de 2 minutos. Não rode dois `pytest` ao mesmo tempo: eles usam o mesmo banco
de teste.

```powershell
uv run python exemplos/sem_docker.py medir --conferir --paralelo 3
```

Esperado com o simulado: 11/15 consertos corretos, 0 errados que passaram, 5/5 escalados e `APROVADO`.

## 8. Medir com o Gemini real

Crie a chave em https://aistudio.google.com/apikey e preencha `GEMINI_API_KEY` no `.env`. São de 16 a 48
chamadas ao modelo. No nível gratuito, se aparecer erro 429, aumente a pausa.

```powershell
uv run python exemplos/sem_docker.py medir --salvar --pausa 6
```

O resultado vai para `avaliacao/resultados/`. A meta é 12 em 15, com zero consertos errados. Para testar
antes com um só caso, acrescente `--casos q01`.

## 9. Revisar as quebras

Leia `avaliacao/quebras.json`. Confira se cada quebra é realista e se `correto` aponta para o elemento certo.
Para vê-la no navegador, use `--quebras`, como no passo 5. O usuário do site é `robo` e a senha é
`senha-de-teste`.

## 10. Desligar

`Ctrl+C` em cada terminal. Com Docker, `docker compose down`. Os dados locais ficam em `.dados-locais/` e
`saidas/`, que podem ser apagadas.
