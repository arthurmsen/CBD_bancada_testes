# Avaliação experimental dos caminhos de acesso

Construção de Banco de Dados · COS480 · Avaliação 2 · Frente 6

## Base e método

A bancada gerou uma base universitária com seis relações e semente 480. O natural join usa Aluno e Inscricao_Aluno_Turma sobre CPF. O perfil de referência tem 5.000 alunos e 25.000 inscrições. A amostra também inclui relações com mais de 20 blocos para testar a fronteira de tamanho sem ampliar o custo quadrático do BNLJ.

A página de 4.096 bytes alinha o bloco do FileManager ao frame do BufferPoolManager. Páginas de 2 KiB reduziriam a quantidade de registros ou separadores por página. Páginas de 8 KiB reduziriam a quantidade de frames sob o mesmo orçamento de 400 KiB. O cenário usa 100 frames, com 20 reservados a WORK.

Cada grupo teve três repetições. A carga e a manutenção têm contadores próprios. O intervalo de consulta mede abertura dos caminhos, execução e flush de saída. Depois do intervalo, o SQLite verifica as colunas e a multiplicidade do resultado. A estabilidade é medida pelo coeficiente de variação das transferências físicas. Séries de custo zero são apresentadas com CV indefinido.

## Cobertura e custo físico

| Bateria | Cenários e condições | Medições |
| --- | --- | ---: |
| Seleção amostral | 52 variantes, LRU e cache frio | 156 |
| Junção amostral | 45 combinações, LRU e cache frio | 135 |
| Smoke e índices | LRU/MRU, manutenção, cache frio ou quente conforme a bateria | 66 |
| Carga de referência | Duas seleções e dois joins por caminhos primários B+ | 12 |
| Total | 123 grupos de três repetições | 369 |

## Transferências observadas

| Cenário representativo | Estimativa | Transferências físicas | Seeks |
| --- | ---: | ---: | ---: |
| Igualdade UNIQUE no heap amostral | 26 | 26 | 1 |
| Faixa 50% por B+ secundária sobre heap, cache frio | 253 | 28 | 28 |
| BNLJ amostral grande/grande sem índices | 135 | 135 | 4 |
| BNLJ amostral grande/grande com duas B+ secundárias | 135 | 322 | 291 |
| Sort-merge de referência com duas entradas ordenadas | 4.572 | 1.526 | 452 |
| Partition-hash de referência com as mesmas entradas | 4.572 | 9.339 | 7.266 |

## Interpretação

A faixa de 50% por B+ secundária retornou 250 inscrições. Os RIDs reaproveitaram páginas do mesmo heap. Com cache quente, as três repetições registraram zero transferências nesse caso. A igualdade por varredura percorreu os 26 blocos do heap e o hash primário UNIQUE precisou de duas transferências na mesma amostra.

No BNLJ sem índices, a medida grande/grande coincidiu com a fórmula baseada em blocos. Com duas B+ secundárias, o cursor agrupa sequências de RIDs em ordem do índice e pode retornar à mesma página física em lotes distintos. A execução fez três varreduras internas, com pico de 18 frames para a externa, e elevou a contagem de seeks.

O sort-merge de referência aproveitou a ordenação dos índices, produziu 25.000 linhas e fez 1.526 leituras sem gravações. Em uma junção pequena com dois heaps, o mesmo operador gerou duas runs e transferiu 128 blocos diante de uma estimativa de 63. O partition-hash de referência criou 19 pares, realizou 4.661 gravações e atingiu pico de 19 frames WORK. A diferença para o modelo inclui a materialização e as transferências de metadados registradas pelo FileManager.

Nas cinco comparações LRU/MRU da bateria smoke, o número de transferências ficou igual. Nesta amostra, as leituras da varredura pequena, a busca pontual e o BNLJ pequeno não distinguiram as duas políticas. Para os caminhos e tamanhos medidos, a igualdade seletiva favoreceu hash, a faixa dependeu da localidade dos RIDs e o sort-merge aproveitou as duas entradas ordenadas.

## Evidências e escopo

Os CSVs por repetição, os resumos e os gráficos de cada bateria estão no pacote resultados_frente_6.zip. Os casos e os perfis podem ser reproduzidos com os comandos em BANCADA_EXPERIMENTAL.md. Os 45 casos de junção foram exercitados no perfil amostral. A matriz integral no perfil de referência e os elementos institucionais da entrega coletiva permanecem para a consolidação do grupo.
