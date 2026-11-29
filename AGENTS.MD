# Planejamento das frentes da Avaliação 2

Este documento orienta o desenvolvimento paralelo a partir da infraestrutura do Arthur. O enunciado v2 define os requisitos acadêmicos. O [plano de implementação](PLANO_IMPLEMENTACAO.md) especifica o desenho físico. O [mapa de trabalho paralelo](MAPA_TRABALHO_PARALELO.md) registra a divisão das frentes. Os arquivos indicados abaixo identificam as implementações integradas e seus contratos. O estado da validação e da entrega está no início deste guia.

## Estado da integração e próximos passos

- [x] As seis frentes estão reunidas na pasta principal. O código da base validada corresponde ao conteúdo sincronizado da `main` remota em `0d67de1`.
- [x] A suíte integrada passou com 78 testes na execução final. Na revisão de clustering, o teste de expulsão MRU falhou uma vez na execução conjunta e foi corrigido com uma sequência monotônica de desfixações. O teste de clustering passou.
- [x] A bancada validou 42 medições contra SQLite no perfil amostral, com zero falhas. Foram 30 medições de cinco cenários básicos com manutenção em LRU e MRU, nove dos três joins com índices secundários nos dois lados e três da faixa de 1% via B+ secundária sobre hash com manutenção.
- [x] Os registros de revisão e o log de prompts foram reorganizados nas seções das seis frentes.
- [x] Executar e auditar a [matriz amostral](resultados/amostra/relatorio_tecnico.md) na revisão final. As 52 seleções e 45 junções totalizaram 582 medições validadas no SQLite, com três repetições para LRU e MRU, cache frio e manutenção. Os 194 grupos tiveram CV de 0% e o pico observado foi de 20 frames WORK. A suíte integrada passou com 78 testes.
- [x] Concluir e auditar a [matriz de referência](resultados/referencia/relatorio_tecnico.md). As 52 seleções e 45 junções totalizaram 582 medições validadas no SQLite, sem falhas. Os 194 grupos tiveram CV de 0% e o pico observado foi de 20 frames WORK. A auditoria confirmou as classes de tamanho, seletividades, métricas de I/O e ocupação antes e depois da manutenção. Os manifestos dos dois perfis correspondem ao código medido.
- [x] Demonstrar o clustering físico do §4.2 sobre B+ e hash. O [experimento da bancada](BANCADA_EXPERIMENTAL.md) compara os RIDs e as leituras por arquivo antes e depois da manutenção. As [808 consultas amostrais](resultados/clustering/amostra.csv) foram conferidas com SQLite.
- [x] Consolidar os itens do §7.2. O relatório técnico (`relatorio/relatorio_tecnico.pdf`, fonte em `relatorio/relatorio_tecnico.tex`) reúne custos estimados e medidos e recomendações por carga, com tabelas e figuras geradas dos resultados. O [relatório de IA](RELATORIO_IA.md) e o [pós-mortem](POST_MORTEM.md) reúnem prompts, código bruto e comparações antes/depois.
- [x] Fechar a entrega do §7.3. Já existem em `relatorio/` o PDF do relatório técnico, a folha de rosto avulsa (`Folha_Rosto.pdf`), os slides e o roteiro. Falta exportar o relatório de IA (`RELATORIO_IA.md` e `POST_MORTEM.md`) em PDF, conferir nomes completos e DREs nos PDFs.

## Base comum

Usar o FileManager para arquivos, cabeçalhos, alocação e liberação de blocos. Acessar o conteúdo de páginas pelo BufferPoolManager. O perfil de referência tem 100 frames de 4 KiB, com 5 para catálogo, 25 para índices, 50 para dados e 20 para trabalho. Registrar a política LRU ou MRU de cada experimento. A suíte de referência roda na raiz com `python -B -m unittest discover -s tests -v`.

### Como usar a infraestrutura de Arthur (§§1 e 2 do plano)

| Seção do plano | Decisão que as frentes precisam observar |
| --- | --- |
| §1.1 · Blocagem | Um frame corresponde a um bloco de 4.096 bytes. No relatório, justificar a escolha diante das alternativas de 2 e 8 KiB considerando alinhamento, fan-out e quantidade de frames disponíveis. |
| §1.2 · Alocação | Um arquivo por relação ou índice. O endereço físico é `block_id × 4096` e a chave no buffer é `(file_id, block_id)`. O FileManager já resolve o offset e o crescimento do arquivo. |
| §1.3 · Descritor | O bloco 0 é reservado. Reusar o layout binário existente, incluindo assinatura, tipo, tamanho e contagem de blocos, cabeça da lista livre, primeiro e último blocos de dados, raiz ou diretório, contagem de registros e versão do esquema. A tabela de offsets e a área reservada estão no §1.3. |
| §1.4 · Blocos livres | Usar a lista LIFO existente. Os primeiros quatro bytes de um bloco livre apontam ao próximo e `0xFFFFFFFF` representa o fim. O gerenciador reutiliza a cabeça em O(1) e estende o arquivo quando a lista esgota. Distinguir essa lista de blocos inteiros do diretório de espaço livre dentro de páginas do heap. |
| §1.5 · I/O | Coletar contadores por arquivo e globais. A sequência é o bloco imediatamente seguinte do mesmo arquivo. Saltos e trocas de arquivo contam como acesso aleatório no barramento. Registrar leituras e gravações sequenciais e aleatórias, `total_seeks`, `seek_distance_sum` e `total_blocks_transferred`. Isolar o intervalo com `reset_counters()`. |
| §§2.1–2.2 · Partições | As quatro cotas são rígidas e cada frame contém um bloco. O perfil soma 400 KiB. Para junções, classificar o tamanho pela cota WORK. Os exemplos de escala do §2.1 ilustram pressão sobre o pool inteiro. |
| §2.3 · Substituição | Comparar LRU e MRU com a mesma consulta, dados e configuração. Incluir busca com reutilização e varredura interna repetida de BNLJ. Apresentar a conclusão com os contadores observados. As justificativas sobre FIFO e Clock constam do plano. |
| §§2.4–2.5 · Desfixação | Para uma página de passagem única, `toss_immediate=True` dá preferência à expulsão no próximo miss. Usar `pin_guard` e sinalizar o dirty bit ao alterar a página. Verificar proteção contra expulsão enquanto houver pins e liberação inclusive na saída antecipada. |
| §2.6 · Persistência | Usar `force_page` para gravação explícita de página e `flush_all` no fechamento do intervalo definido para carga, checkpoint ou medição. Registrar as gravações forçadas separadamente das expulsões sujas. |
| §2.7 · Retenção | Respeitar prioridades dentro de cada cota. Nível 3 para catálogo e cabeçalhos, 2 para raiz, nós internos e diretório hash, 1 para folhas de índice e 0 para heap e temporários. |
| §2.8 · Prefetch | Em trechos fisicamente contíguos de scan ou de BNLJ, avaliar `prefetch_blocks` com lotes como 4 ou 8 blocos. A implementação percorre os blocos do lote. Registrar as leituras e seeks que o gerenciador realmente contar. |
| §2.9 · Métricas | Por operação, coletar `requests`, `hits`, `misses`, `hit_ratio` em porcentagem, `dirty_page_evictions` e `forced_writes`. Comparar o nível de `pinned_count_current` antes e depois para detectar pins órfãos. |

O plano completo conserva as justificativas, opções preteridas e layouts de referência. Para conferir o comportamento disponível, consultar [gerente de arquivos](IMPLEMENTACAO_GERENTE_ARQUIVOS.md) e [gerente de buffer](IMPLEMENTACAO_GERENTE_BUFFER.md).

## Contrato compartilhado no código

Os seis módulos usam [src/contracts.py](src/contracts.py). `Schema` e `Field` descrevem a tupla, `RID` localiza o slot e `Located` associa o RID à linha. `StorageContext` transporta os dois gerentes existentes. `RelationFile` identifica a relação aberta, `IndexSpec` identifica o índice e `Descriptor` informa as propriedades do caminho ao operador. `Bounds` permite extremos abertos, fechados ou ausentes.

Cada chamada a `AccessPath.scan()` abre uma varredura nova por blocos. `equal()` abre o cursor de igualdade e `between()` abre o cursor de faixa. Todos retornam contextos para liberação dos recursos mesmo em caso de exceção. Para consumir parcialmente uma seleção, fechar seu gerador. `Mutation` contém o RID afetado e os pares de RIDs realocados pela primária. A coordenação dos secundários consome essa informação.

## Interfaces entre equipes

| Contrato proposto | Quem publica → quem consome | Semântica a combinar |
| --- | --- | --- |
| Esquema e amostra de dados | 6 e 1 → todas | Uma descrição compartilhada dos campos, tipos, nulabilidade, PK e FK. Entregar um exemplo com valores lógicos, bytes esperados e resultado SQL. |
| Página e RID | 1 → 2 e 3 | RID é (bloco, slot) no contexto de uma relação. A compactação preserva o slot vivo. A leitura valida limites antes de decodificar. A relação resolve o RID no arquivo correto. |
| Caminho de acesso | 1, 2 e 3 → 4 e 5 | Um descritor informa relação, campo, organização, tipo de acesso e ordenação garantida. Abrir uma varredura reiniciável por blocos ou um cursor de igualdade/faixa. Especificar limites inclusivos e exclusivos. Um caminho secundário resolve RIDs para tuplas. |
| Posse de páginas e temporários | 1 e 5 → operadores | Quem abre o guard libera o pin também em interrupção ou exceção. As vistas de bytes valem durante o guard. Operadores que retêm páginas contabilizam os frames usados. Temporários têm tipo WORK e entram na medição. |
| Manutenção dos secundários | 1, 2 e 3 entre si | Proposta: a organização primária informa inclusões, remoções e deslocamentos de RID ao coordenador da relação. O coordenador atualiza os secundários antes de disponibilizar a relação para nova consulta. Testar isso também em splits e fusões. |
| Operação e medição | 4 e 5 → 6 | O executor fornece os caminhos e o predicado. O operador produz uma sequência de tuplas, preservando multiplicidade. A bancada coleta os deltas de contadores pelo mesmo protocolo para todos os operadores e compara a saída completa com SQLite. |

As frentes podem iniciar com a mesma amostra pequena em memória para testar seus contratos. A integração usa páginas e contadores reais. Ao mudar uma interface compartilhada, registrar o exemplo atualizado e indicar quais consumidores precisam ser ajustados.

## Frente 1 — Registros, catálogo e heap

**Estado da frente.** Os testes integrados exercitam registros, páginas, catálogo, heap e manutenção.

**Primeira tarefa.** Preparar uma página de referência e um teste de ida e volta que as equipes de índices possam executar antes do heap completo.

**Entregas e requisitos.** Implementar codec com campos fixos, variáveis, multivalorados e bitmap de nulos conforme o plano. Implementar slotted page com cabeçalho de 16 bytes, registro inteiro dentro do bloco, tombstone e compactação sob demanda. Entregar catálogo de esquemas e índices, heap com diretório de espaço livre, abertura, inserção, leitura por RID, exclusão e varredura reiniciável. Desenvolver a camada de registros em `src/records/`.

**Interface.** Consumir os dois gerentes do Arthur e o esquema da frente 6. Publicar o codec, operações de página, descritor da relação e leitor de blocos para as frentes 2–5. Fornecer à bancada as cardinalidades e a ocupação física.

**Testes de aceite.** Reabrir a relação e conferir registros e metadados. Cobrir nulo, UTF-8 multibyte, página cheia, registro grande demais e offset inválido. Remover uma tupla, compactar, reler as vizinhas pelos RIDs anteriores e comprovar que o RID removido não devolve uma tupla viva.

**Detalhes físicos dos §§3.2–3.3.** O cabeçalho contém quatro `uint16` (tipo, quantidade de slots, offset e bytes livres) e dois `uint32` (próximo e anterior). O diretório de slots cresce do início com pares de 2 bytes para offset e 2 para comprimento. Os registros crescem do fim da página. O bitmap de nulos ocupa 1–2 bytes conforme o esquema. INT ocupa 4 bytes, FLOAT 8 e CHAR(N) N bytes. VARCHAR aponta para bytes UTF-8 por offset e comprimento de 2 bytes cada. Campos multivalorados têm contagem de 2 bytes e comprimentos individuais. Calcular campos derivados na leitura.

Marcar exclusão com offset `0xFFFF` e reservar o slot. Compactar sob demanda quando houver espaço livre total suficiente, porém fragmentado. O diretório de espaço livre classifica páginas por capacidade e permite escolher uma candidata em O(1). O §3.3 admite bloco 0 ou 1 para o diretório. O §1.3 reserva o bloco 0 ao descritor. O bloco 1 é uma opção compatível com ambas as seções. A frente 1 deve registrar onde colocou o diretório e como o localiza ao reabrir o arquivo. Cobrir as operações lógicas Open, Close, Reset, Scan, Find, FindNext, Read, Insert, Delete e Reorganize. A API Python pode expressar Reset e FindNext pela reabertura e pelo avanço de um cursor.

**Arquivos e funções desta frente**

| Arquivo | Função | Papel na integração |
| --- | --- | --- |
| [src/records/codec.py](src/records/codec.py) | `encode` | Serializar campos, bitmap de nulos e diretório de valores variáveis. |
|  | `decode` | Validar limites e reconstruir os valores de uma tupla para os operadores. |
| [src/records/page.py](src/records/page.py) | `insert` | Reservar espaço contíguo e devolver o número do slot. |
|  | `read` | Localizar os bytes de um slot vivo e verificar offset e comprimento. |
|  | `delete` | Marcar o slot como removido preservando os identificadores vizinhos. |
|  | `compact` | Reunir o espaço livre sem renumerar os slots vivos. |
| [src/records/catalog.py](src/records/catalog.py) | `register` | Persistir as informações necessárias para reabrir a relação e seus índices. |
|  | `lookup` | Recuperar do catálogo o esquema e os caminhos da relação solicitada. |
| [src/records/heap.py](src/records/heap.py) | `insert` | Escolher uma página pelo espaço livre e devolver o RID da tupla inserida. |
|  | `fetch` | Resolver um RID para os índices secundários usando o buffer. |
|  | `delete` | Aplicar tombstone e atualizar o diretório de espaço livre. |
|  | `open_scan` | Construir o caminho sem índice para seleção ou junção pelo campo indicado. |
| [src/records/maintenance.py](src/records/maintenance.py) | `update_indexes` | Aplicar inclusão, exclusão e realocações de RID aos secundários da relação. |

Os testes desta frente ficam em [tests/test_records.py](tests/test_records.py). Os critérios acima orientam a revisão e a ampliação da cobertura.

## Frente 2 — Árvore B+ primária e secundária

**Estado da frente.** Os testes da B+ passaram na suíte integrada. A bancada também resolveu os RIDs em heap e hash reais.

**Primeira tarefa.** Com o contrato de página, construir um nó interno, uma folha e um caso que force divisão da raiz.

**Entregas e requisitos.** Implementar primária UNIQUE e NOT UNIQUE, carga em massa, inserção e remoção. Guardar registros completos nas folhas primárias, com enlaces nos dois sentidos. Implementar propagação de splits, redistribuição e fusão segundo as regras de ocupação do plano. Na secundária NOT UNIQUE, manter uma entrada por chave e uma lista de RIDs com overflow quando necessário. Integrar o secundário ao heap e às primárias B+ e hash, documentando o agrupamento físico nas variantes clustering.

**Interface.** Consumir página, RID e esquema da frente 1. Publicar igualdade, faixa ordenada, manutenção da referência chave–RID e estatísticas de altura, níveis e ocupação. Informar os RIDs que mudaram após reorganização das folhas.

**Testes de aceite.** Forçar split da raiz, redistribuição e fusão. Percorrer folhas em ambas as direções. Cruzar uma fronteira de folha em uma busca por faixa. Testar rejeição de duplicata UNIQUE e recuperação de todos os registros NOT UNIQUE, inclusive uma lista de RIDs maior que uma página. Repetir busca por secundário depois de mover registros.

**Invariantes do §3.4.** Para os nós internos, usar ponteiros intercalados com chaves e medir o fan-out do layout de 4 KiB. O plano estima 170–200 entradas. Aplicar ocupação mínima de 50% (arredondada para cima), tratando separadamente a raiz. A carga em massa é bottom-up. Ao exceder uma folha secundária, encadear blocos de overflow de RIDs. Buscar a página pela árvore e fazer busca binária nas chaves ou slots da página fixada. Testar a ocupação e os dois sentidos da cadeia de folhas após manutenção.

**Arquivos e funções desta frente**

| Arquivo | Função | Papel na integração |
| --- | --- | --- |
| [src/bplus/tree.py](src/bplus/tree.py) | `open_path` | Abrir o cursor ordenado da B+ primária ou secundária indicada. |
|  | `bulk_load` | Construir os níveis e encadear folhas a partir da carga inicial. |
|  | `insert` | Inserir tupla ou referência, propagar splits e devolver realocações de RIDs vivos. |
|  | `delete` | Remover a ocorrência indicada e comunicar realocações após fusão ou redistribuição. |
|  | `fetch` | Resolver um RID da organização primária para leitura pelo índice secundário. |

Os testes desta frente ficam em [tests/test_bplus.py](tests/test_bplus.py). Os critérios acima orientam a revisão e a ampliação da cobertura.

## Frente 3 — Hash externo primário e secundário

**Estado da frente.** Os testes do hash passaram na suíte integrada. A bancada executou igualdade no primário e faixa via B+ secundária sobre hash.

**Primeira tarefa.** Validar MurmurHash3 de 32 bits com um vetor de referência e escolher chaves que colidam na configuração de teste.

**Entregas e requisitos.** Implementar diretório estático, balde de 4 KiB e cadeia de overflow. Entregar primárias UNIQUE e NOT UNIQUE e índice secundário UNIQUE sobre heap. Definir codificação de chave, semente e fator de carga para que os experimentos sejam reproduzíveis.

**Interface.** Consumir o codec e os RIDs da frente 1. Oferecer igualdade, varredura e estatísticas de baldes e overflow às frentes 4–6. Expor os RIDs da relação hash para a B+ secundária da frente 2. Marcar a saída por hash como sem ordem garantida. Para uma faixa, disponibilizar varredura e documentar o caminho efetivamente usado.

**Testes de aceite.** Construir uma cadeia com mais de um bloco de overflow, buscar e remover na cauda e reabrir o arquivo. Verificar chave ausente, duplicata rejeitada no UNIQUE e multiplicidade no NOT UNIQUE. Conferir que o secundário recupera a tupla correta no heap.

**Invariantes do §3.5.** Selecionar o balde por `MurmurHash3(chave) % quantidade_de_baldes`. O cabeçalho guarda `overflow_block_id` para o próximo bloco alocado. No primário NOT UNIQUE, agrupar as ocorrências da chave no mesmo balde e cadeia. No secundário UNIQUE sobre heap, armazenar pares (chave, RID).

**Arquivos e funções desta frente**

| Arquivo | Função | Papel na integração |
| --- | --- | --- |
| [src/hash_index/buckets.py](src/hash_index/buckets.py) | `murmur32` | Calcular MurmurHash3 x86 de 32 bits antes da redução ao número de baldes. |
|  | `create` | Alocar o diretório estático e persistir tamanho e semente para reabertura. |
|  | `open_path` | Abrir igualdade pelo balde ou varredura sem garantia de ordem. |
|  | `insert` | Inserir no balde ou overflow e devolver a localização física da entrada. |
|  | `delete` | Percorrer a cadeia e remover apenas a ocorrência identificada. |
|  | `fetch` | Resolver um RID da organização primária para leitura pelo índice secundário. |

Os testes desta frente ficam em [tests/test_hash_index.py](tests/test_hash_index.py). Os critérios acima orientam a revisão e a ampliação da cobertura.

## Frente 4 — Seleções e block nested-loop

**Estado da frente.** Seleções e block nested-loop foram conferidos contra SQLite. O BNLJ passou por varredura e por secundários nas duas entradas.

**Primeira tarefa.** Usar um leitor de teste reiniciável para conferir predicados, multiplicidade e quantas vezes a entrada interna é percorrida.

**Entregas e requisitos.** Implementar igualdade UNIQUE e faixa NOT UNIQUE por caminho explícito. Implementar natural join PK–FK em blocos. Escolher a menor relação física como externa e registrar a escolha. Reservar até 18 frames para a externa, um para a interna e um para saída.

**Interface.** Consumir os caminhos das frentes 1–3. Receber da frente 6 os atributos do predicado e tamanhos em blocos. Compartilhar com a frente 5 o mesmo esquema de saída do natural join, com uma única ocorrência do atributo comum.

**Testes de aceite.** Cobrir igualdade presente e ausente, extremos de intervalo e entradas vazias. Validar faixas próximas de 1% e 50% em dados reais. Testar externa com 18 e 19 blocos, duplicatas na FK e troca da relação externa, comparando o multiconjunto de saída com SQLite.

**Matriz dos §§3.1, 4.1 e 4.3.** Para igualdade UNIQUE, medir heap sem índice, hash primário, B+ primária e hash secundário sobre heap. Para faixa NOT UNIQUE, exercitar `<`, `<=`, `>` e `>=`, usando varredura, B+ primária e B+ secundária. Incluir os secundários clustering sobre primárias B+ e hash do §3.1. O cursor da secundária resolve os RIDs na relação correspondente. Registrar a seletividade efetiva também na igualdade, que retorna até uma tupla.

**Arquivos e funções desta frente**

| Arquivo | Função | Papel na integração |
| --- | --- | --- |
| [src/operators/selection.py](src/operators/selection.py) | `equal` | Projetar tuplas do cursor de igualdade, preservando o fechamento do cursor. |
|  | `between` | Consumir a faixa do caminho escolhido e entregar os registros à bancada. |
| [src/operators/nested_loop.py](src/operators/nested_loop.py) | `block_nested_loop` | Juntar PK e FK em lotes de até B−2 páginas da menor relação física. |

Os testes desta frente ficam em [tests/test_selection_nested.py](tests/test_selection_nested.py). Os critérios acima orientam a revisão e a ampliação da cobertura.

## Frente 5 — Sort-merge e partition-hash

**Estado da frente.** Sort-merge e partition-hash foram conferidos contra SQLite com secundários nas duas entradas.

**Primeira tarefa.** Criar leitura e gravação de runs e partições sobre WORK. As implementações dos dois algoritmos podem avançar separadamente depois desse contrato.

**Entregas e requisitos.** No sort-merge, produzir runs compatíveis com a memória, mesclar em passes quando necessário e aproveitar uma entrada ordenada quando o descritor garantir a ordem. No partition-hash, usar 19 partições na fase inicial e construir a tabela pela menor entrada de cada par. Tratar uma partição que exceda a memória, inclusive sob forte concentração de chaves. Contabilizar a memória e o I/O dos temporários nas duas fases.

**Interface.** Consumir os mesmos leitores e esquema de saída da frente 4. Publicar para a frente 6 o algoritmo usado, passes de ordenação, blocos temporários e dados necessários à estimativa de custo. Encerrar cursores e liberar temporários ao terminar ou interromper uma operação.

**Testes de aceite.** Forçar múltiplas runs, um passe de merge adicional, partição vazia, partição desbalanceada e troca do lado de construção. Comparar ambos os algoritmos com SQLite nas mesmas entradas. Registrar o pico de frames WORK, verificar o limite de 20 e conferir os pins ao fim.

**Fases do §4.2.** O cenário de referência do sort-merge forma runs de até B = 20 blocos e usa merge multiway. Na junção de entradas ordenadas, reservar um frame de entrada por relação. Indicar se o tamanho exige passes adicionais. No partition-hash, usar a função h₁ para formar B−1 = 19 partições e h₂ para organizar a tabela em memória da menor partição do par. Testar que o armazenamento de tuplas e as estruturas auxiliares dos operadores respeitam conjuntamente o orçamento WORK.

**Arquivos e funções desta frente**

| Arquivo | Função | Papel na integração |
| --- | --- | --- |
| [src/operators/work.py](src/operators/work.py) | `TemporaryRelation.append` | Materializar uma tupla em uma run ou partição contabilizada em WORK. |
|  | `TemporaryRelation.scan` | Reler blocos temporários para a etapa de merge ou sondagem. |
|  | `Workspace.temporary` | Abrir um arquivo de trabalho e liberar seus recursos ao sair do contexto. |
| [src/operators/sort_merge.py](src/operators/sort_merge.py) | `sort_merge` | Preparar runs externas quando necessário e mesclar por chave comum. |
| [src/operators/partition_hash.py](src/operators/partition_hash.py) | `partition_hash` | Particionar as entradas e construir pela menor partição de cada par. |

Os testes desta frente ficam em [tests/test_external_joins.py](tests/test_external_joins.py). Os critérios acima orientam a revisão e a ampliação da cobertura.

## Frente 6 — Base universitária, experimentos e entrega

**Estado da frente.** A CLI gerou medições, resumos e relatórios dos cenários integrados executados. As matrizes amostral e de referência foram executadas e auditadas com 582 medições por perfil.

**Primeira tarefa.** Publicar esquema lógico, semente, massa pequena e consultas SQLite. Montar a matriz de cenários enquanto as equipes desenvolvem os operadores.

**Entregas e requisitos.** Gerar a base universitária do plano e seu espelho SQLite com os mesmos registros. Preparar um executor que escolha caminhos explicitamente, dimensione as tabelas em blocos após a carga e exporte uma linha por repetição. Automatizar as comparações, tabelas e gráficos do relatório.

**Interface.** Receber das frentes 1–3 ocupação e propriedades dos caminhos e das frentes 4–5 os operadores. Registrar cenário, semente, política, estado inicial do cache, protocolo de flush, repetição, linhas retornadas, seletividade efetiva, custo estimado, leituras e gravações físicas, requisições, acertos, faltas, taxa de acerto, expulsões sujas, gravações forçadas e seeks. Registrar ocupação por arquivo e estrutura auxiliar antes e depois da manutenção.

**Testes de aceite.** Confirmar os 45 cenários básicos de junção: três algoritmos, três pares de tamanho (menor/menor, menor/maior, maior/maior) e cinco pares de acesso (sem/sem, primário/sem, primário/primário, primário/secundário e secundário/secundário). Classificar tamanho pela cota de 20 frames de trabalho. Para as seleções, cobrir acesso sem índice, primário e secundário. Medir as duas faixas e registrar até uma linha para igualdade UNIQUE. Comparar resultados com multiplicidade. Separar carga de consulta, repetir cada cenário pelo menos três vezes e verificar a variação abaixo de 5% conforme o plano. Explicar diferenças entre estimativa e medição usando parâmetros reais.

**Base e protocolo do §5.** Os números abaixo são metas de geração do §5.1. Medir os blocos reais após a carga.

| Relação | Volume de referência |
| --- | --- |
| Curso | 10–20 registros, até 2 blocos |
| Disciplina e Turma | 50–100 e 200–500 registros, respectivamente |
| Aluno | 5.000–20.000 registros, aproximadamente 200–800 blocos |
| Inscricao_Aluno_Turma | 25.000–100.000 registros, aproximadamente 1.000–4.000 blocos |
| Detalhes_do_Aluno | Relação 1:1 com Aluno por CPF para o equijoin UNIQUE opcional |

No §5.2, variar um fator por vez em torno de uma base declarada. Comparar LRU e MRU sob condições idênticas. Executar cada medição ao menos três vezes e calcular o coeficiente de variação (desvio-padrão dividido pela média) do indicador de custo. O critério é CV inferior a 5%. Para uma série só de zeros, registrar o custo zero constante e sinalizar CV indefinido. Manter as observações por repetição e confrontar as respostas com o espelho SQLite.

**Custos teóricos do §6.** Calcular com os parâmetros do cenário e confrontar com leituras + gravações físicas. Usar b para blocos de dados, h para altura da B+, s para a fração efetivamente selecionada e N para o número de tuplas.

| Operação | Estimativa em transferências de blocos |
| --- | --- |
| Varredura em heap | b |
| Igualdade por hash primário | 1 + média de blocos de overflow percorridos |
| Igualdade por B+ primária | h |
| Igualdade por hash secundário | 1 + overflow do índice + 1 acesso ao heap |
| Faixa por B+ primária | h + teto(s × b) |
| Faixa por B+ secundária | h + blocos de folhas do índice considerados + s × N |
| Block nested-loop | bR + teto(bR / (B−2)) × bS, com R externa menor e B = 20 |
| Sort-merge | 3 × (bR + bS) no modelo de duas passadas do plano |
| Partition-hash | 3 × (bR + bS) com particionamento e sondagem em uma rodada |

Explicar o efeito de cache quente, agrupamento, seeks, overflow, materialização e passes adicionais quando aplicáveis. Distinguir as hipóteses das fórmulas dos contadores coletados.

**Arquivos e funções desta frente**

| Arquivo | Função | Papel na integração |
| --- | --- | --- |
| [src/benchmark/dataset.py](src/benchmark/dataset.py) | `university_schemas` | Publicar os esquemas usados tanto na carga física quanto no espelho SQLite. |
|  | `generate` | Gerar uma relação reproduzível respeitando os domínios das PKs e FKs. |
| [src/benchmark/reference.py](src/benchmark/reference.py) | `load` | Carregar no espelho as mesmas tuplas lógicas fornecidas à bancada. |
|  | `compare` | Conferir colunas e multiplicidades com a consulta SQL, indicando divergências. |
| [src/benchmark/scenarios.py](src/benchmark/scenarios.py) | `join_cases` | Enumerar os 45 cenários básicos antes da escolha física e das repetições. |
|  | `selection_cases` | Enumerar igualdade UNIQUE e as duas faixas por classe de acesso. |
| [src/benchmark/runner.py](src/benchmark/runner.py) | `measure` | Resolver caminhos físicos e medir uma execução validada, isolando carga e consulta. |
|  | `export_csv` | Exportar as medições por repetição para a análise de custos do relatório. |

Os testes desta frente ficam em [tests/test_benchmark.py](tests/test_benchmark.py). Os critérios acima orientam a revisão e a ampliação da cobertura.

## Revisão e entregáveis do plano (§7)

No §7.1, os itens de auditoria são critérios a demonstrar nos módulos integrados. As frentes 1–3 verificam I/O via buffer, dirty bits, validade de offsets, busca em página fixada, invariantes B+ e overflow do hash. As frentes 4–5 demonstram o orçamento WORK e o encerramento dos pins. A frente 6 reúne evidências das execuções com o código bruto, revisão e refatoração de cada responsável.

No §7.2, as quatro camadas correspondem à infraestrutura (`src/storage` e `src/buffer`), armazenamento e catálogo (`src/records`, `src/bplus` e `src/hash_index`), execução (`src/operators`) e bancada (`src/benchmark`). Preparar o relatório técnico (`relatorio/relatorio_tecnico.tex` e seu PDF) com justificativas em relação às alternativas do plano, custos comparados e recomendações por carga. O relatório de IA usa o registro de prompts e a análise crítica em `POST_MORTEM.md` na raiz.

## Marcos de integração e produtos acadêmicos

1. **Contrato exercitável.** Compartilhar a amostra com bytes, esquema, RIDs e resultado lógico. Conferir que produtores e consumidores interpretam a mesma chave e a mesma página.
2. **Primeira operação medida.** Carregar heap, executar seleção por varredura, comparar com SQLite e exportar uma linha de CSV. Conferir a contagem de blocos com uma varredura de tamanho conhecido.
3. **Integração dos índices e junções.** Validar os cinco tipos de organização primária, os caminhos secundários previstos no §4.2 e a manutenção das referências. Executar os três algoritmos sobre as mesmas relações.
4. **Avaliação final.** Executar a matriz sobre uma revisão identificada do código. Entregar repositório com código, scripts de geração e execução e resultados. O relatório técnico justifica escolhas, compara custos medidos e estimados e recomenda organização, índices e configuração do buffer por carga.
5. **Autoria e apresentação.** Cada frente guarda o prompt e o código bruto antes de editar, identifica o problema encontrado e registra a alteração e a evidência antes/depois sob o mesmo teste de estresse. Consolidar o material no relatório de IA e no `POST_MORTEM.md` da raiz. Preparar os dois relatórios em PDF com folha de rosto contendo nomes completos e DREs, folha de rosto avulsa, slides e apresentação oral. Um integrante posta os produtos no AVA e os demais postam a folha de rosto.
