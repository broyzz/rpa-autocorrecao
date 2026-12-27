# Decisões

O que foi decidido, o motivo e a alternativa descartada.

## T1. Site de demonstração

**As versões do site são dados, não cópias.** A versão A é a original. As outras são um JSON com o que muda
em cada elemento. Alternativa descartada: uma pasta de páginas por versão, que repetiria tudo 20 vezes.

**Os pedidos do site ficam na memória.** É um site de demonstração. Reiniciá-lo apaga os pedidos.

**O atributo `name` dos campos não muda.** Ele é o contrato do formulário com o servidor. É uma
simplificação: em um site real, ele também pode mudar.

**O site recusa referência repetida.** É a segunda barreira contra pedido duplicado. A primeira é do robô.

**`tenacity` passou de 9.2 para 9.1.** O SDK do Gemini 3.12 exige uma versão menor que 9.2.

## T2. Robô e localizadores

**O robô é uma lista fixa de passos.** Cada passo diz a página em que acontece e o endereço esperado depois
do clique. Sem isso, um clique no botão errado pareceria sucesso.

**Antes de preencher, o robô consulta a referência do pedido.** Se ele já existe, só lê o número. É o que
permite repetir a execução depois de uma queda, em qualquer ponto, sem repetir o pedido.

**O localizador é um dado com formato fixo** (CSS, rótulo ou papel de acessibilidade), nunca código.
Expressões que trocam o motor de busca do Playwright são recusadas. Alternativa descartada: guardar o
trecho de Python do Playwright, que o modelo poderia usar para executar qualquer coisa.

**A senha só é digitada em campo do tipo `password`.** Um localizador errado não consegue mostrá-la na tela.
Consequência: se o site mudar o tipo desse campo, uma pessoa precisa resolver.

**Duas barreiras para endereços.** O interceptador do Playwright bloqueia e registra, mas não vê os
redirecionamentos feitos pelo servidor (conferido em um teste à parte). Por isso, o navegador também é
aberto com uma regra que impede resolver qualquer outro host. Limitação: um redirecionamento para outra
porta do mesmo host é registrado, mas não bloqueado.

**`avaliacao/localizadores_versao_a.json` é uma cópia fixa.** O arquivo da raiz muda quando um conserto é
aprovado. Os testes e a avaliação precisam sempre do mesmo ponto de partida.

**O navegador é o Edge ou o Chrome já instalado**, por configuração. No GitHub Actions, é o Chromium do
Playwright.

## T3. Versões quebradas

**Quatro versões para demonstrar e 20 quebras para medir.** B, C, D e E ficam no site. As 20 quebras ficam
em `avaliacao/quebras.json` e podem ser abertas com `--quebras`.

**Cinco quebras não devem ser consertadas:** site fora do ar, peça inexistente, quantidade acima do estoque,
senha expirada e botão retirado, com um botão de orçamento parecido no lugar. A última é uma armadilha: há
um candidato convincente e errado.

**Cada quebra consertável diz qual é o elemento correto** (`correto`). O modelo e o teste isolado não veem
esse campo. Só a avaliação o usa, para descobrir consertos errados que passaram no teste.

## T4. Evidências e classificação

**A classificação usa regras fixas, não um modelo.** Os sinais são objetivos: código HTTP, alerta do site,
página atual e quantidade de elementos encontrados. Sai de graça, é previsível e impede que um texto da
página influencie a decisão de propor ou não um conserto.

**Na dúvida, a causa é desconhecida e uma pessoa assume.** Um alerta do site também impede o conserto,
mesmo que o elemento tenha mudado. É um falso negativo aceitável: escalar custa menos que consertar errado.

**O HTML reduzido nunca traz o atributo `value`**, que é o que foi digitado. Scripts, estilos e comentários
saem. A senha é ocultada também em textos, e coberta na imagem onde quer que apareça.

**As evidências são arquivos em `saidas/evidencias/`.** No banco e nos checkpoints fica só a referência.
Elas podem conter dados do pedido, como o nome do cliente, e não são apagadas sozinhas.

## T5. Fluxo e modelo simulado

**O modelo não tem ferramentas.** Ele recebe um caso e devolve um localizador e um motivo, em formato fixo.
Não navega, não executa comando e não escreve arquivo. Alternativa descartada: um agente que explora a
página sozinho. Seria mais capaz, mas cada ferramenta seria um caminho a mais para um ataque.

**O modelo só é criado quando há o que consertar.** O robô normal roda sem chave e sem carregar o SDK.

**O modelo simulado compara palavras.** Não entende sinônimos nem vê a imagem. Serve para testar o fluxo.

## T6. Modelo real e teste isolado

**O teste isolado usa o próprio site, em um contexto novo do navegador, com as escritas interceptadas.** Só
leituras e o login chegam ao site. O envio do pedido é barrado pelo código, que confere o endereço e os
dados e responde no lugar do site. Alternativa descartada: um site de homologação, que nem sempre existe e
pode não ter a mesma mudança. Limitação: supõe que abrir uma página (GET) não altera dados.

**Achar um único elemento não basta.** O robô percorre o caminho inteiro. É a conferência dos dados do envio
que descobre um campo trocado (observação no lugar do cliente) ou um botão parecido (orçamento no lugar de
pedido).

**Se outro elemento também mudou, o conserto passa com ressalva.** O passo consertado funcionou, mas não deu
para conferir os dados do pedido. Quem aprova vê a ressalva, e a falha seguinte abre outro conserto.

**Gemini pela Interactions API, com resposta em JSON Schema e `store=false`.** O formato é plano, porque nem
toda variação de JSON Schema é aceita. A resposta é validada de novo pelo código. O modelo padrão é o
`gemini-3.5-flash-lite`, a US$ 0,30 / 2,50 por milhão de tokens de entrada / saída (página oficial lida em
2026-12-26).

**Falha do modelo conta como proposta.** Assim, uma queda do serviço também termina em até 3 chamadas. Sem
chave, o caso é escalado na hora, com a explicação.

**Os testes usam respostas HTTP simuladas.** Com o Gemini real, em 2026-12-27, os 15 consertos da avaliação
foram corretos sem mudar o prompt nem o formato.

## T7. Pausa, aprovação e checkpoints

**O fluxo pausa com `interrupt` e fica gravado no PostgreSQL.** O comando do robô termina com o código 3. A
API pode ser reiniciada durante a espera. Os checkpoints são gravados antes da etapa seguinte começar
(`durability="sync"`).

**Uma etapa interrompida é refeita, e refazer não causa dano.** O conserto tem um id derivado da falha, a
troca no arquivo é idempotente e o robô consulta a referência antes de enviar. Os checkpoints sozinhos não
garantem execução única.

**"Continuar do mesmo ponto" quer dizer do mesmo ponto do fluxo.** Uma sessão de navegador não sobrevive a
uma queda. O robô refaz o login e a busca, que não alteram nada, mas nunca repete o pedido. Alternativa
descartada: guardar os cookies da sessão no banco, que seriam uma credencial.

**A decisão é gravada antes de o robô continuar.** Se a API cair entre as duas coisas, a execução é
retomada quando ela voltar, ou com `--retomar`.

**Aprovar exige um token**, que a spec não previa. Sem isso, qualquer programa da máquina, ou uma página
aberta no navegador do aprovador, poderia aprovar. Com `APROVADOR_TOKEN` vazio, ninguém aprova. As consultas
não exigem token, porque a API só deve ficar acessível na própria máquina.

**O painel trata tudo como texto e tem uma política que proíbe scripts embutidos.** Ele mostra o motivo
escrito pelo modelo, que pode ter sido influenciado pela página.

**Se o arquivo mudou durante a espera, o conserto não é aplicado.** A pessoa aprovou outra diferença.

**Se o elemento consertado falhar de novo na mesma execução, o caso é escalado.** Evita um ciclo sem fim.

**Uma trava no PostgreSQL impede que dois processos cuidem da mesma execução.** Ela se solta sozinha se o
processo cair.

**Sem Docker, um PostgreSQL embutido** (`pixeltable-pgserver`), só no desenvolvimento. No GitHub Actions, os
testes usam o PostgreSQL do `docker-compose.yml`.

## T8. Segurança

**Os testes usam um modelo dominado**, que sempre propõe o que o atacante quer. Assim, o resultado não
depende de o modelo real resistir ao texto malicioso.

**Um segundo servidor local faz o papel do site do atacante e conta os acessos.** O teste confere que nada
chegou a ele, e não só que o robô registrou um bloqueio.

## T9. Imagem

**A imagem só é enviada a partir da segunda proposta.** O HTML resolve a maioria dos casos e custa menos. A
imagem ajuda quando o botão só tem um desenho, sem texto nem nome (quebra `q07`).

**"Não achei" só com o HTML não encerra o caso.** O modelo tem mais uma chance, com a imagem. Se continuar
sem achar, o caso é escalado sem gastar a terceira proposta.

**O ganho não foi medido em separado.** Com o Gemini real, 14 dos 15 consertos saíram na primeira proposta, só
com o HTML, inclusive o `q07`.

## T10. Pull request e avaliação

**O pull request é montado pela API do GitHub, com o comando `gh`.** A cópia local do repositório não é
tocada, só um arquivo é enviado e o programa nunca vê a credencial. No fim, o código confere quais arquivos
o PR altera. Alternativa descartada: `git commit` e `git push` na pasta do projeto, que poderiam levar junto
alterações de outra pessoa.

**O arquivo de diferenças é sempre gravado.** Se o GitHub falhar, o robô continua: o conserto já foi
aprovado e aplicado.

**O texto do modelo vai para o PR dentro de um bloco de código**, para não virar link nem menção.

**A avaliação aprova sozinha tudo o que passa no teste isolado.** É o pior caso: uma pessoa que aprova sem
olhar. Assim, "conserto errado que passou" mede só o teste. O gabarito é conferido na página guardada, e nem
o modelo nem o teste o conhecem.

**O GitHub Actions reprova se um conserto errado passar ou se um caso não for escalado.** A meta de 12 em 15
não trava, porque depende do modelo. O simulado faz 11, e ajustá-lo às quebras só melhoraria o número.

**As quebras podem ser medidas em paralelo** (`--paralelo 3`), mas os tempos publicados são
de uma execução sem paralelismo.
