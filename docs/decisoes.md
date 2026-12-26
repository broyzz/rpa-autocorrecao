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
