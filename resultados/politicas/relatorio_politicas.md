# Resultados experimentais da Frente 6

A unidade de custo é uma transferência de bloco de 4.096 bytes. Cada linha agrega as repetições de uma combinação de cenário, semente, política, cache e manutenção.

| Caso | Média física | Estimativa | Diferença | Seeks médios | CV | Validação |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1 · equal · primary/bplus · LRU/cold | 3.00 | 3.00 | +0.00 | 3.00 | 0.00% | estável |
| 2 · equal · primary/bplus · MRU/cold | 3.00 | 3.00 | +0.00 | 3.00 | 0.00% | estável |
| 3 · equal · primary/bplus · FIFO/cold | 3.00 | 3.00 | +0.00 | 3.00 | 0.00% | estável |
| 4 · equal · primary/bplus · CLOCK/cold | 3.00 | 3.00 | +0.00 | 3.00 | 0.00% | estável |
| 5 · equal · secondary/heap · LRU/cold | 3.00 | 2.00 | +1.00 | 3.00 | 0.00% | estável |
| 6 · equal · secondary/heap · MRU/cold | 3.00 | 2.00 | +1.00 | 3.00 | 0.00% | estável |
| 7 · equal · secondary/heap · FIFO/cold | 3.00 | 2.00 | +1.00 | 3.00 | 0.00% | estável |
| 8 · equal · secondary/heap · CLOCK/cold | 3.00 | 2.00 | +1.00 | 3.00 | 0.00% | estável |
| 9 · between · secondary/heap · <= · 50% · LRU/cold | 12446.00 | 12527.00 | -81.00 | 11968.00 | 0.00% | estável |
| 10 · between · secondary/heap · <= · 50% · MRU/cold | 11990.00 | 12527.00 | -537.00 | 11547.00 | 0.00% | estável |
| 11 · between · secondary/heap · <= · 50% · FIFO/cold | 12446.00 | 12527.00 | -81.00 | 11968.00 | 0.00% | estável |
| 12 · between · secondary/heap · <= · 50% · CLOCK/cold | 12446.00 | 12527.00 | -81.00 | 11968.00 | 0.00% | estável |
| 13 · between · secondary/bplus · <= · 50% · LRU/cold | 677.00 | 12527.00 | -11850.00 | 54.00 | 0.00% | estável |
| 14 · between · secondary/bplus · <= · 50% · MRU/cold | 698.00 | 12527.00 | -11829.00 | 54.00 | 0.00% | estável |
| 15 · between · secondary/bplus · <= · 50% · FIFO/cold | 677.00 | 12527.00 | -11850.00 | 54.00 | 0.00% | estável |
| 16 · between · secondary/bplus · <= · 50% · CLOCK/cold | 677.00 | 12527.00 | -11850.00 | 54.00 | 0.00% | estável |
| 17 · block_nested_loop · scan/scan · large/large · LRU/cold | 16980.00 | 16980.00 | +0.00 | 26.00 | 0.00% | estável |
| 18 · block_nested_loop · scan/scan · large/large · MRU/cold | 16596.00 | 16980.00 | -384.00 | 26.00 | 0.00% | estável |
| 19 · block_nested_loop · scan/scan · large/large · FIFO/cold | 16980.00 | 16980.00 | +0.00 | 26.00 | 0.00% | estável |
| 20 · block_nested_loop · scan/scan · large/large · CLOCK/cold | 16980.00 | 16980.00 | +0.00 | 26.00 | 0.00% | estável |
| 21 · sort_merge · scan/scan · large/large · LRU/cold | 23784.00 | 4536.00 | +19248.00 | 15973.00 | 0.00% | estável |
| 22 · sort_merge · scan/scan · large/large · MRU/cold | 23763.00 | 4536.00 | +19227.00 | 14278.00 | 0.00% | estável |
| 23 · sort_merge · scan/scan · large/large · FIFO/cold | 23784.00 | 4536.00 | +19248.00 | 15973.00 | 0.00% | estável |
| 24 · sort_merge · scan/scan · large/large · CLOCK/cold | 23784.00 | 4536.00 | +19248.00 | 15973.00 | 0.00% | estável |
| 25 · partition_hash · scan/scan · large/large · LRU/cold | 9325.00 | 4536.00 | +4789.00 | 7207.00 | 0.00% | estável |
| 26 · partition_hash · scan/scan · large/large · MRU/cold | 9326.00 | 4536.00 | +4790.00 | 5671.00 | 0.00% | estável |
| 27 · partition_hash · scan/scan · large/large · FIFO/cold | 9325.00 | 4536.00 | +4789.00 | 7207.00 | 0.00% | estável |
| 28 · partition_hash · scan/scan · large/large · CLOCK/cold | 9325.00 | 4536.00 | +4789.00 | 7207.00 | 0.00% | estável |

## Comparação LRU e MRU

Nenhum par medido com as duas políticas nesta execução.

## Interpretação

- O cache quente parte de uma execução de aquecimento. O CSV informa o número de páginas residentes e os acertos observados em cada repetição.
- Igualdade por hash usa o overflow médio estrutural. O encadeamento consultado pode ter comprimento diferente. Faixa em hash primário percorre os baldes.
- A estimativa da B+ secundária usa folhas proporcionais à seletividade e uma leitura por RID. RIDs da mesma página e páginas já residentes podem reduzir as transferências.
- O custo do BNLJ pressupõe lotes físicos de até 18 páginas. Cursores secundários podem revisitar a mesma página de dados em mais de um lote para preservar a ordem. Os contadores de varreduras internas ficam no CSV.
- Sort-merge e partition-hash usam os modelos do plano. Ordem da entrada, materialização, novos passes e partições grandes alteram o I/O observado. As métricas WORK e as gravações ajudam a interpretar a diferença.
