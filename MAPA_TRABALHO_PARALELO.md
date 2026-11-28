# Mapa de trabalho paralelo da Avaliação 2

Base de planejamento: commit `3708b63`, enunciado v2 e `PLANO_IMPLEMENTACAO.md`. Os gerentes de arquivos e de buffer e seus 16 testes formam a infraestrutura existente. As decisões do plano do Arthur orientam as novas camadas. As medições finais devem corresponder à implementação integrada.

## Opções de divisão

| Organização da equipe | Quando faz sentido | Principal dependência |
| --- | --- | --- |
| Por componente físico e operador | Vários integrantes disponíveis ao mesmo tempo. É a proposta detalhada abaixo. | Acordar página, RID e interface de leitura logo no início. |
| Por cenário experimental | Depois de integrar armazenamento e operadores, distribuir baterias de junção, seleção e manutenção entre integrantes. | Todos executam a mesma revisão do código e usam o mesmo protocolo de medição. |
| Por pares | Quando a familiaridade com árvores ou junções estiver concentrada em poucas pessoas. Um implementa e outro verifica invariantes e evidências. | Escalonar revisões para evitar concentrar todas as integrações em uma pessoa. |

## Acordos iniciais

1. Usar os serviços de arquivo e buffer existentes, blocos de 4 KiB, 100 frames e 20 frames de trabalho. O código de acesso a registros e índices obtém as páginas pelo buffer. Reservar e liberar blocos pela interface de arquivos.
2. Adotar o cabeçalho de 16 bytes, o diretório de slots e o formato de registro do plano. Compartilhar um exemplo binário com campo nulo e campo variável. O RID é (bloco, slot) dentro de uma relação. Definir quem atualiza as referências secundárias quando uma divisão ou fusão deslocar uma tupla.
3. Combinar uma interface mínima de relação para abrir uma varredura reiniciável por blocos, buscar um RID e abrir cursores de igualdade e faixa. Cada caminho informa se entrega ordem de chave e qual é a organização física. Especificar a posse do pin e o momento de liberá-lo.
4. Definir o esquema universitário lógico, PKs e FKs, nomes dos atributos comuns à junção, semente e campos de seleção. Contar os blocos efetivamente ocupados depois da carga para classificar as relações pelo limite de 20 frames.
5. Fixar as colunas do resultado antes de integrar os módulos: operação, algoritmo, organização, caminho, tamanhos em blocos, seletividade real, política, repetição, custo estimado, leituras, gravações, métricas do buffer e ocupação por estrutura. Registrar a política de cache inicial e de flush.

## Seis frentes que podem começar juntas

| Frente | Primeira tarefa independente | Entrega integrada e critério de aceite |
| --- | --- | --- |
| 1. Registros, catálogo e heap<br>[src/records/codec.py](src/records/codec.py) · [src/records/page.py](src/records/page.py) · [src/records/catalog.py](src/records/catalog.py) · [src/records/heap.py](src/records/heap.py) · [src/records/maintenance.py](src/records/maintenance.py) · [tests/test_records.py](tests/test_records.py) | Implementar o codec e testar uma página isolada com campos fixos, variáveis e nulos. | Catálogo, slotted page, RID, tombstone, compactação, diretório de espaço livre e heap. Demonstrar que uma compactação preserva os RIDs vivos e que o heap reabre pelo catálogo. |
| 2. B+ primária e secundária<br>[src/bplus/tree.py](src/bplus/tree.py) · [tests/test_bplus.py](tests/test_bplus.py) | Implementar a estrutura dos nós e testar divisão com chaves conhecidas usando o contrato de página. | Primária UNIQUE e NOT UNIQUE com registros nas folhas duplamente encadeadas. Secundária com uma entrada por chave e lista de RIDs, inclusive overflow. Testar divisão até a raiz, fusão, busca por faixa e validade dos RIDs após manutenção. |
| 3. Hash primário e secundário<br>[src/hash_index/buckets.py](src/hash_index/buckets.py) · [tests/test_hash_index.py](tests/test_hash_index.py) | Testar MurmurHash3 de 32 bits e construir uma amostra de colisões para uma quantidade fixa de baldes. | Baldes estáticos de 4 KiB com overflow encadeado. Testar primário UNIQUE e NOT UNIQUE e secundário UNIQUE sobre heap, incluindo busca e remoção no último bloco da cadeia. |
| 4. Seleções e block nested-loop<br>[src/operators/selection.py](src/operators/selection.py) · [src/operators/nested_loop.py](src/operators/nested_loop.py) · [tests/test_selection_nested.py](tests/test_selection_nested.py) | Usar uma relação pequena de teste com leitor reiniciável e contagem de blocos. | Igualdade e faixa com caminho explícito. Junção PK–FK com até 18 frames de entrada externa, um de entrada interna e um de saída. Conferir duplicatas e ausência de correspondência. |
| 5. Sort-merge e partition-hash<br>[src/operators/work.py](src/operators/work.py) · [src/operators/sort_merge.py](src/operators/sort_merge.py) · [src/operators/partition_hash.py](src/operators/partition_hash.py) · [tests/test_external_joins.py](tests/test_external_joins.py) | Criar as primitivas de temporários na área WORK e testar entradas que excedam seu limite. | Ordenação externa e merge, particionamento em 19 partes e construção pela menor partição. Medir I/O dos temporários, prever partições desbalanceadas e demonstrar o limite de memória. Os dois algoritmos podem ter responsáveis diferentes. |
| 6. Base universitária, SQLite e bancada<br>[src/benchmark/dataset.py](src/benchmark/dataset.py) · [src/benchmark/reference.py](src/benchmark/reference.py) · [src/benchmark/scenarios.py](src/benchmark/scenarios.py) · [src/benchmark/runner.py](src/benchmark/runner.py) · [tests/test_benchmark.py](tests/test_benchmark.py) | Gerar a base, montar consultas SQLite e enumerar a matriz de cenários. Exercitar o exportador com um resultado de teste identificado. | Executor reproduzível com parâmetros reais, CSV, comparações do multiconjunto de respostas, tabelas e gráficos. Cada integrante entrega decisões e evidências do próprio módulo para compor os relatórios. |

## Ordem de integração

- **Primeiro percurso completo:** página → heap → seleção por varredura → comparação com SQLite → uma linha do CSV. Essa execução verifica os contratos e separa I/O de carga e de consulta.
- **Armazenamento e operadores em paralelo:** ligar os índices ao heap e às demais organizações, enquanto os três operadores de junção passam a consumir a relação real. A B+ secundária é compartilhada pelas organizações que precisam dela.
- **Bateria final:** executar as combinações após validar os caminhos físicos. Repetir pelo menos três vezes e verificar o critério de estabilidade abaixo de 5% escolhido no plano. Registrar variações de um fator por vez e confrontar os custos com os parâmetros medidos.

## Cobertura do enunciado

| Seção | Evidência para a avaliação |
| --- | --- |
| §§2–4 | Cinco organizações primárias. Heap com varredura, hash secundário UNIQUE e B+ secundária NOT UNIQUE. B+ e hash com acesso primário e B+ secundária clustering para campo NOT UNIQUE. Registrar agrupamento físico, contadores e ocupação incluindo auxiliares. |
| §5.1 | Natural join mestre–detalhe PK–FK. Três algoritmos × cinco pares de acesso × três pares de tamanho = 45 cenários básicos, antes das repetições. Acessos: sem/sem, primário/sem, primário/primário, primário/secundário e secundário/secundário. Tamanhos: menor/menor, menor/maior e maior/maior. |
| §5.2 | Seleção por igualdade UNIQUE e seleção por faixa NOT UNIQUE. Exercitar sem índice, primário e secundário. Medir faixas próximas de 1% e 50%. Registrar a seletividade efetiva de cada consulta. Igualdade em chave única devolve até uma linha. Explicitar a varredura para faixa em hash. Os dois equijoins adicionais e a faixa UNIQUE são opcionais. |
| §6 | Ocupação dos arquivos e auxiliares antes e depois da manutenção. Leituras e gravações físicas, requisições, acertos, faltas, taxa de acerto, expulsões sujas, gravações forçadas e seeks disponíveis. Custos estimados e medidos lado a lado, com explicação das diferenças. |
| §7 | Repositório com scripts da base e execução e resultados. Relatório técnico com justificativas, tabelas, gráficos e recomendações por carga. Relatório de IA com prompts, código bruto, revisão crítica, refatorações e testes de estresse comparativos. Cada frente conserva essas evidências desde o primeiro código gerado. Consolidar POST_MORTEM.md na raiz, PDFs com nomes completos e DREs, folha de rosto avulsa, slides e apresentação oral. Um integrante posta os produtos e os demais postam a folha de rosto. |

Os responsáveis e as datas ficam para a distribuição das tarefas pelo grupo.
