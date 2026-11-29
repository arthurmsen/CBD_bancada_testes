# Resultados experimentais da Frente 6

A unidade de custo é uma transferência de bloco de 4.096 bytes. Cada linha agrega as repetições de uma combinação de cenário, semente, política, cache e manutenção.

| Caso | Média física | Estimativa | Diferença | Seeks médios | CV | Validação |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1 · equal · scan/heap · LRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 2 · equal · scan/heap · LRU/warm | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 3 · equal · primary/hash · LRU/cold | 3.00 | 1.11 | +1.89 | 2.00 | 0.00% | estável |
| 4 · equal · primary/hash · LRU/warm | 0.00 | 1.11 | -1.11 | 0.00 | — | zero constante; CV indefinido |
| 5 · equal · primary/bplus · LRU/cold | 3.00 | 3.00 | +0.00 | 3.00 | 0.00% | estável |
| 6 · equal · primary/bplus · LRU/warm | 0.00 | 3.00 | -3.00 | 0.00 | — | zero constante; CV indefinido |
| 7 · equal · secondary/heap · LRU/cold | 3.00 | 2.00 | +1.00 | 3.00 | 0.00% | estável |
| 8 · equal · secondary/heap · LRU/warm | 0.00 | 2.00 | -2.00 | 0.00 | — | zero constante; CV indefinido |
| 9 · between · primary/bplus · <= · 1% · LRU/cold | 15.00 | 16.00 | -1.00 | 3.00 | 0.00% | estável |
| 10 · between · primary/bplus · <= · 1% · LRU/warm | 1.00 | 16.00 | -15.00 | 1.00 | 0.00% | estável |
| 11 · between · secondary/heap · <= · 1% · LRU/cold | 249.00 | 253.00 | -4.00 | 240.00 | 0.00% | estável |
| 12 · between · secondary/heap · <= · 1% · LRU/warm | 248.00 | 253.00 | -5.00 | 239.00 | 0.00% | estável |
| 13 · between · primary/bplus · <= · 50% · LRU/cold | 651.00 | 653.00 | -2.00 | 4.00 | 0.00% | estável |
| 14 · between · primary/bplus · <= · 50% · LRU/warm | 651.00 | 653.00 | -2.00 | 4.00 | 0.00% | estável |
| 15 · between · secondary/heap · <= · 50% · LRU/cold | 12446.00 | 12527.00 | -81.00 | 11968.00 | 0.00% | estável |
| 16 · between · secondary/heap · <= · 50% · LRU/warm | 12446.00 | 12527.00 | -81.00 | 11968.00 | 0.00% | estável |
| 17 · block_nested_loop · scan/scan · small/small · LRU/cold | 21.00 | 21.00 | +0.00 | 2.00 | 0.00% | estável |
| 18 · block_nested_loop · scan/scan · small/small · LRU/warm | 0.00 | 21.00 | -21.00 | 0.00 | — | zero constante; CV indefinido |
| 19 · block_nested_loop · primary/primary · small/large · LRU/cold | 1308.00 | 1306.00 | +2.00 | 6.00 | 0.00% | estável |
| 20 · block_nested_loop · primary/primary · small/large · LRU/warm | 1306.00 | 1306.00 | +0.00 | 4.00 | 0.00% | estável |
| 21 · sort_merge · primary/primary · small/small · LRU/cold | 23.00 | 63.00 | -40.00 | 12.00 | 0.00% | estável |
| 22 · sort_merge · primary/primary · small/small · LRU/warm | 0.00 | 63.00 | -63.00 | 0.00 | — | zero constante; CV indefinido |
| 23 · partition_hash · scan/scan · small/small · LRU/cold | 332.00 | 63.00 | +269.00 | 222.00 | 0.00% | estável |
| 24 · partition_hash · scan/scan · small/small · LRU/warm | 311.00 | 63.00 | +248.00 | 209.00 | 0.00% | estável |

## Comparação LRU e MRU

Nenhum par medido com as duas políticas nesta execução.

## Interpretação

- O cache quente parte de uma execução de aquecimento. O CSV informa o número de páginas residentes e os acertos observados em cada repetição.
- Igualdade por hash usa o overflow médio estrutural. O encadeamento consultado pode ter comprimento diferente. Faixa em hash primário percorre os baldes.
- A estimativa da B+ secundária usa folhas proporcionais à seletividade e uma leitura por RID. RIDs da mesma página e páginas já residentes podem reduzir as transferências.
- O custo do BNLJ pressupõe lotes físicos de até 18 páginas. Cursores secundários podem revisitar a mesma página de dados em mais de um lote para preservar a ordem. Os contadores de varreduras internas ficam no CSV.
- Sort-merge e partition-hash usam os modelos do plano. Ordem da entrada, materialização, novos passes e partições grandes alteram o I/O observado. As métricas WORK e as gravações ajudam a interpretar a diferença.
