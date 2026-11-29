# Pós-mortem da Avaliação 2

## Frente 1 — Registros, catálogo e heap

### Prompt de implementação

> Sua meta é implementar a frente 1. Estime o tempo necessário para conclusão e a cada ciclo retorne a porcentagem de conclusão da meta. As outras frentes não são sua responsabilidade, utilize os arquivos .md do projeto como guia, especificamente AGENTS.MD.

### Contrato para integração

| Operação | Interface |
| --- | --- |
| Criar, abrir e fechar | `heap.create(context, path, schema)`, `heap.open_relation(context, nome)`, `heap.close(table)` |
| Inserir, ler e excluir | `heap.insert(table, row)`, `heap.fetch(table, rid)`, `heap.delete(table, rid)` |
| Varredura reiniciável, busca e faixa | `heap.open_scan(table, campo)` fornece os contextos `scan()`, `equal(chave)` e `between(bounds)`. Uma chamada nova reinicia o cursor. |
| Reorganizar e medir | `heap.reorganize(table)` compacta as páginas. `heap.stats(table)` mede cardinalidade, blocos e bytes. Colete essa medição fora do intervalo da consulta, pois ela percorre as páginas. |
| Esquemas e índices | `catalog.register(context, entry)` registra a versão dos metadados. `catalog.lookup(context, nome)` recupera a versão mais recente. |
| Sincronizar referências secundárias | `maintenance.update_indexes(table, entry, change, before, after)` recebe a mutação da primária. Para realocações, `change.moved` traz os pares de RIDs antigo e novo. O chamador executa a coordenação antes de expor a mutação aos leitores. |

O heap usa `pin_guard` para acessar páginas. A varredura entrega um lote por bloco físico, em ordem física, e libera seu pin no avanço ou no fechamento do contexto. Igualdade e faixa omitem chaves nulas. O heap aceita linhas conforme o esquema. A unicidade de um caminho indexado é responsabilidade do respectivo índice.

A coordenação distingue B+ e hash pelo tipo no descritor do arquivo do índice. Se uma chamada ao índice falhar, a coordenação tenta reverter as operações secundárias já concluídas. A bancada usa operações em um contexto compartilhado, sem garantia de isolamento entre escritas concorrentes ou recuperação transacional após interrupção entre gravações. Os testes da coordenação simulam os dois índices. A execução com índices reais depende das Frentes 2 e 3.

### Formato físico

- O bloco 0 é o descritor existente do FileManager. Seu `root_block_id` aponta para o diretório no bloco 1. Cada bloco de diretório guarda 2.048 capacidades de 16 bits para as páginas de dados imediatamente seguintes. O próximo bloco de diretório vem após essas 2.048 páginas. O primeiro e o último bloco de dados ficam no descritor, e os enlaces das páginas pulam os blocos do diretório.
- Na primeira operação que precisa do diretório após reabrir, apenas os blocos de diretório são lidos para carregar as categorias de capacidade. Um bitmap de tamanho limitado pela página de 4 KiB localiza a menor categoria suficiente. O custo da escolha independe da quantidade de páginas da relação. A capacidade desconta o custo do novo slot e inclui os bytes recuperáveis por compactação.
- Slots ficam reservados após exclusão, mesmo quando a página perde todos os registros. O slot removido tem offset `0xFFFF` e tamanho zero. Os RIDs vivos continuam válidos após compactação manual ou sob demanda.
- O catálogo usa `catalog.cbd`. A raiz aponta para a última versão anexada, gravada em blocos consecutivos e ligada à versão anterior. Os blocos da versão são gravados antes da atualização da raiz. O histórico permanece no arquivo.
- Os offsets do registro começam no primeiro byte da tupla. `CHAR` tem largura em bytes UTF-8, preenchimento com espaços e remoção do preenchimento na leitura. A contagem de um campo multivalorado distingue tupla vazia de nulo. O codec calcula campos derivados ao decodificar com o argumento `derived`, que recebe as funções de projeção.

### Página de referência

O esquema `amostra` tem `id INT`, `apelido VARCHAR NULL` e `nome VARCHAR`. O teste `test_reference_page_round_trip` fixa os bytes do registro `(7, NULL, 'Anaí')`, que corresponde a `SELECT 7, NULL, 'Anaí'` no SQLite.

```text
01 07000000 00000000 0d000500 416e61c3ad
```

O bitmap é `01`. O ponteiro do apelido é zero. O nome ocupa cinco bytes a partir do offset 13. A primeira inserção em página vazia gera o slot 0. No primeiro bloco de dados de um heap, o RID correspondente é `(2, 0)`.

### Revisão e evidência

O primeiro teste de varredura com registros de tamanhos diferentes falhou ao comparar a ordem de inserção com a ordem física. O diretório podia escolher uma página anterior com espaço, o que produzia as mesmas tuplas em outra ordem. A revisão passou a comparar multiplicidades com o SQLite e verificou que cada varredura solicitava exatamente um frame por bloco. O teste também verifica que a contagem de pins volta a zero após saída antecipada ou exceção.

A carga de 2.050 páginas valida a passagem para o segundo bloco de diretório e a reutilização de espaço após reabrir com quatro frames. O teste de esgotamento do buffer verifica que a tentativa seguinte reaproveita o bloco reservado e que uma exclusão bloqueada pela cota de catálogo preserva o RID e a cardinalidade.

```powershell
python -B -m unittest discover -s tests -v
```

A suíte completa passou com 32 testes. Em uma execução adicional com as mesmas 600 inserções sob LRU e MRU, cada política preservou 368 registros vivos e os 232 RIDs excluídos continuaram inválidos após reabertura e reorganização. A contagem final de pins foi zero nos dois casos.

## Frente 2 — Árvore B+ primária e secundária

### Contrato para integração

| Operação | Interface |
| --- | --- |
| Criar e reabrir | Crie o arquivo com `FileManager.create_file(caminho, FILE_TYPE_BTREE)`. Na primária, use o mesmo arquivo em `RelationFile` e `IndexSpec`. Na secundária, indique o arquivo da relação em `RelationFile` e o arquivo da B+ em `IndexSpec`. Para reabrir, recupere o mesmo esquema e a mesma especificação. Persista o buffer com `flush_all()` antes de fechar os arquivos. |
| Carga em massa | `tree.bulk_load(table, spec, rows)` recebe objetos `Located` e exige uma árvore vazia. A primária armazena as tuplas em novas folhas e atribui novos RIDs. A secundária usa os RIDs recebidos. Para construir um secundário sobre uma nova primária, use os `Located` da varredura dessa primária. |
| Consulta | `tree.open_path(table, spec)` fornece `scan()`, `equal(chave)` e `between(bounds)`. Use `scan(reverse=True)` para percorrer chaves em ordem inversa. As faixas aceitam extremos abertos, fechados ou ausentes. A varredura primária inclui tuplas com chave nula na variante NOT UNIQUE. Igualdade e faixa usam chaves escalares e omitem nulos. |
| Manutenção | `tree.insert(table, spec, chave, tupla_ou_rid)` e `tree.delete(table, spec, chave, rid)` devolvem uma `Mutation`. Na primária, passe a mutação para `maintenance.update_indexes` antes de voltar a consultar os secundários. `tree.fetch(table, rid)` resolve um RID atual da primária. |
| Estatísticas | `tree.stats(table, spec)` mede altura, cardinalidade, blocos e ocupação por nível, RIDs em overflow e ocupação física total. Colete essa medição fora do intervalo da consulta. |

### Formato físico e ocupação

- O descritor do FileManager guarda a raiz, os extremos da cadeia de folhas e a cardinalidade. Um nó interno ocupa um bloco de 4 KiB. Após o cabeçalho, o limite inferior do primeiro filho vem antes da sequência intercalada de ponteiros, separadores e contagens de folhas descendentes. Cada entrada ocupa 22 bytes. Cabem 186 filhos, com mínimo de 93 em nós internos abaixo da raiz.
- As folhas reutilizam o cabeçalho de 16 bytes e os slots de 4 bytes da Frente 1. A primária guarda os bytes completos da tupla. A secundária guarda uma entrada por chave escalar com RIDs de 6 bytes, além de um enlace de overflow para listas que excedam o espaço de uma folha. Cada bloco auxiliar comporta 681 RIDs. Separadores de até 13 bytes ficam no próprio nó. Separadores maiores apontam à folha com o menor valor do filho.
- A ocupação mínima das folhas de entradas uniformes é metade da capacidade em slots, arredondada para cima. Nas folhas com entradas variáveis, o balanceamento tenta preencher pelo menos 2.040 dos 4.080 bytes utilizáveis, contando os slots. O corte preserva a ordem e cada registro íntegro. Há distribuições em que isso impede ocupar metade de todas as folhas. O teste com entradas de cerca de 1.100, 3.800 e 1.100 bytes demonstra uma divisão em três folhas e a fusão após remover a entrada central.
- A primária agrupa fisicamente as tuplas por sua própria chave e encadeia as folhas nas duas direções. Cada lista do secundário percorre os blocos físicos em ordem de RID. O agrupamento das tuplas pela chave do secundário depende da organização de base. No heap, depende da disposição da carga. Na B+ primária, depende da correlação entre os dois campos. No hash, o agrupamento por balde vem da chave primária usada no hash e da respectiva cadeia de overflow.
- As mutações preparam as páginas afetadas e publicam os metadados após instalá-las no buffer. A bancada opera com um escritor por vez. A persistência segue o protocolo de flush dos gerentes e a garantia de persistência cobre o encerramento com flush.

### Revisão e evidência

O primeiro teste com separadores UTF-8 longos falhou ao fixar a folha de referência enquanto o nó interno ocupava o único frame de índice. A revisão libera o nó interno antes de consultar outro bloco para comparar a chave longa. O mesmo teste então executa faixa e remoção e termina com zero pins. O código bruto anterior à correção foi copiado para `tmp/frente2_codigo_bruto` na pasta da disciplina.

Os testes também exercitam a divisão de uma raiz interna, a redistribuição e fusão, a reabertura, a reutilização de blocos, 2.041 referências em uma chave secundária e a atualização de RIDs pelo coordenador após movimentos da primária. As faixas são comparadas com SQLite. A resolução sobre hash foi exercitada com um substituto de `buckets.fetch`, pois a Frente 3 ainda precisa fornecer o leitor físico. A suíte completa passou com 41 testes, incluindo nove da Frente 2. Um teste adicional executou 600 inserções e remoções em sequência com cada política, LRU e MRU. Ambas preservaram os 168 registros finais e seus RIDs após reabrir, com zero pins ao fim do percurso.

```powershell
python -B -m unittest discover -s tests -v
```

## Frente 3 - Hash externo primário e secundário

### Contrato para integração

| Operação | Interface |
| --- | --- |
| Inicializar | Criar e abrir o arquivo pelo `FileManager` com `FILE_TYPE_HASH`. No primário, `table.file_id` e `spec.file_id` identificam esse arquivo. No secundário, `table` identifica o heap aberto e `spec.file_id` identifica o arquivo do índice. Chamar `buckets.create(table, spec, buckets, seed)` uma vez. |
| Reabrir | Executar `buffer.flush_all()` antes de fechar os arquivos. Reabrir as alças pelo `FileManager`, reconstruir `RelationFile` e `IndexSpec` e chamar `buckets.open_path(table, spec)`. O diretório conserva a semente, a quantidade de baldes, o campo e os indicadores UNIQUE e secundário. |
| Inserir e excluir | `insert(table, spec, key, value)` recebe a tupla no primário e o RID do heap no secundário. Devolve o RID físico no hash. `delete(table, spec, key, rid)` recebe o RID da tupla na organização original, inclusive para o secundário. Lança `KeyError` quando a ocorrência está ausente. |
| Ler por RID | `fetch(table, rid)` resolve uma tupla da primária hash com uma leitura lógica do balde. O B+ secundário pode usar esse método para resolver seus RIDs. As mutações do hash preservam os RIDs vivos. |
| Consultar | `equal()` sonda o balde e sua cadeia. O secundário resolve o RID no heap. `scan()` e `between()` percorrem os baldes da primária ou delegam a varredura ao heap no caminho secundário. Os três métodos retornam contextos de cursor. A ordem da saída é indefinida. |
| Medir | `buckets.stats(table, spec)` devolve o número de registros, a quantidade de baldes, a semente e os blocos do diretório e de overflow. Expõe o máximo e a média do comprimento de overflow e o fator de carga. Coletar fora do intervalo da consulta porque percorre o arquivo. |

### Formato físico e parâmetros

- O descritor no bloco 0 aponta para o diretório a partir do bloco 1. Cada página do diretório tem uma assinatura de formato, a configuração do hash e até 1.019 ponteiros de 32 bits little-endian. O índice do ponteiro é `MurmurHash3_x86_32(chave, seed) % quantidade_de_baldes`.
- A chave usa o codec de registros aplicado a um esquema de um campo. Inteiros e reais têm representação little-endian. Textos usam UTF-8 e o preenchimento de `CHAR` segue a largura do esquema. Em chaves de ponto flutuante, zeros com sinal têm a mesma representação e NaN é rejeitado. Chaves nulas podem ser armazenadas no primário NOT UNIQUE sobre campo anulável e aparecem na varredura completa. Igualdade e faixa omitem nulos.
- Cada balde ocupa 4 KiB e usa a slotted page compartilhada. O enlace `next_block_id` guarda o próximo bloco de overflow. O primário armazena a tupla codificada. O secundário armazena o RID do heap como dois inteiros de 32 bits little-endian seguidos pelos bytes da chave. A exclusão mantém os slots reservados para preservar a identidade dos RIDs. O espaço das tuplas excluídas pode ser recuperado por compactação e os blocos permanecem encadeados.
- A semente padrão é `0`. Para dimensionar uma carga inicial de referência, usar fator alvo `0,75` e arredondar para cima a razão entre a soma dos bytes previstos das entradas, incluindo quatro bytes por slot, e `0,75 × (4096 − 16)`. Usar pelo menos um balde. O fator observado mede os bytes ocupados por entradas e slots reservados, incluindo overflow, divididos pela capacidade original dos baldes. Pode ultrapassar 1 em cargas concentradas. O diretório permanece estático.
- O diretório usa a partição INDEX com prioridade 2 e os baldes secundários usam INDEX com prioridade 1. Os baldes da primária com tuplas completas usam DATA. A medição de busca deve distinguir o custo de carregar o diretório a frio do acesso ao balde. O projeto opera com um escritor por contexto e fechamento explícito do buffer.

### Revisão e evidência

O prompt de Paulo César Vaz está no [relatório de uso de IA](RELATORIO_IA.md). A primeira implementação está no commit `a7ac6a4`. O teste de falha ao inicializar um overflow mostrou que uma nova tentativa estendia o arquivo novamente. Para uma cadeia com um balde e um overflow publicado, o arquivo acabava com cinco blocos físicos. A revisão reaproveita o bloco já reservado imediatamente após o último bloco publicado. Com o mesmo teste e reabertura antes da nova tentativa, o arquivo termina com quatro blocos e as duas tuplas permanecem acessíveis.

A suíte na raiz passou com 39 testes, incluindo 7 da Frente 3. Os testes cobrem vetores MurmurHash3, diretório de duas páginas, colisões com três blocos de overflow, busca e remoção na cauda, rejeição de duplicata, multiplicidade, faixa conferida via SQLite e manutenção do secundário sobre o heap real. A mesma carga de estresse com semente 23 preservou 645 registros vivos e invalidou os 175 RIDs removidos em LRU e MRU. As duas políticas registraram 29 blocos de overflow, máximo de 7 por balde e zero pins ao final. Na validação após o merge, a faixa de 1% pela B+ secundária sobre a primária hash foi conferida contra SQLite após manutenção.

## Frente 4 - Seleções e block nested-loop

### Contrato para integração

- `selection.equal(path, key)` e `selection.between(path, bounds)` entregam linhas do cursor fornecido pelo caminho. O chamador escolhe o caminho e fecha o gerador caso interrompa a leitura. Os índices que resolvem referências secundárias fazem essa resolução no próprio cursor.
- `block_nested_loop(master, detail, key, work, stats=stats)` recebe caminhos com `scan()` reiniciável. Cada lote de `scan()` representa um bloco de dados e deve caber em uma página com o codec da relação. Preencha `stats` com uma instância de `JoinStats` para coletar o nome e o tamanho da externa, o tamanho da interna, o número de varreduras internas e o pico de frames externos.
- A menor relação em blocos de dados é a externa. Em empate, escolhe-se a mestra. A projeção mantém a ordem da mestra seguida pelos campos exclusivos do detalhe. O predicado compara os atributos comuns e ignora pares com nulo em qualquer um deles.
- Os lotes ocupam até `min(work.frames, buffer.work_capacity, 20) - 2` frames WORK reais de 4 KiB. O cursor lê um bloco interno por vez na partição do caminho de acesso. O resultado é transmitido uma linha por vez. A reserva WORK em memória participa da cota e da contagem de pins, sem gerar leituras de um arquivo temporário.

### Revisão e evidência

A revisão acrescentou um teste com quatro frames de trabalho, dois atributos comuns e uma página externa vazia. O teste verificou que as páginas vazias também entram no orçamento, que a interna é reaberta para o segundo lote e que as duas varreduras são encerradas. A interrupção da junção e a falha de leitura simulada liberam ambos os cursores e os frames WORK.

| Blocos externos | Blocos internos | Varreduras internas | Solicitações DATA | Pico de frames WORK externos |
| --- | --- | --- | --- | --- |
| 18 | 21 | 1 | 39 | 18 |
| 19 | 21 | 2 | 61 | 18 |

Os testes usam heaps reais nos dois papéis e comparam a multiplicidade da saída com `NATURAL JOIN` no SQLite, incluindo FKs duplicadas, nulas e sem correspondência. A seleção verifica resultados e seletividade efetiva de 1% e 50% no heap, com os quatro operadores de faixa. Após o merge, a bancada validou seleções com hash real e três junções com B+ secundária nos dois lados. A matriz ampla e a avaliação de prefetch foram executadas depois (`resultados/amostra`, `resultados/referencia` e `resultados/prefetch`).

## Frente 5 — Sort-merge e partition-hash

### Contrato para integração

| Operação | Interface |
| --- | --- |
| Sort-merge | `sort_merge(master, detail, campo, Workspace(context), stats=stats)` usa a ordem anunciada pelo caminho quando ela coincide com o campo da junção. |
| Partition-hash | `partition_hash(master, detail, campo, Workspace(context), stats=stats)` usa 19 partições com a configuração de referência e escolhe o lado de construção por blocos físicos de cada partição. |
| Consumo do resultado | Os dois operadores devolvem um iterador. As colunas do mestre vêm primeiro. As colunas comuns aparecem uma vez e integram o predicado de natural join. Feche o iterador explicitamente em caso de consumo parcial. |
| Medição | Passe uma instância de `ExternalJoinStats` de `src.operators.work`. Após consumir ou fechar o operador, `dataclasses.asdict(stats)` inclui os contadores por fase, os blocos físicos de entrada e o pico de frames fixados em WORK. |

### Formato e orçamento

- Os temporários usam um descritor de arquivo do tipo WORK e páginas de slots de 4 KiB com o codec da Frente 1. O FileManager contabiliza a inicialização e os acessos ao descritor. O BufferPoolManager lê e grava o conteúdo das páginas. Ao finalizar uma run ou partição, as páginas sujas são materializadas. O fechamento invalida as páginas residentes antes de apagar o arquivo.
- No sort-merge, uma run usa até 19 frames para ordenar dados em páginas e um frame para gravar. O merge intermediário lê até 19 runs e usa um frame de saída. A junção lê uma página de cada fluxo ordenado por vez. Se houver várias ocorrências da mesma chave no mestre, o grupo é paginado e relido para preservar a multiplicidade.
- No partition-hash, a primeira fase usa até um frame de saída por partição. A segunda usa um frame de sondagem e divide os demais entre páginas de dados da menor partição e a tabela hash. As cabeças e os nós da tabela ocupam frames WORK. Se as páginas e o índice ultrapassarem o orçamento, novos lotes retomam a posição física exata e voltam a percorrer a partição maior. Esse caminho funciona mesmo quando todas as linhas têm a mesma chave.
- `initial_runs` e `merge_passes` seguem a ordem mestre e detalhe. A contagem de passes exclui a geração inicial e registra a maior profundidade de merge de cada lado. `probe_blocks` inclui as releituras lógicas da partição sondada. `phases` registra blocos de dados alocados e transferências físicas dos temporários, incluindo descritores, nas fases `run_generation`, `merge_runs`, `join`, `partition` e `probe`, conforme aplicável. Os contadores globais dos gerentes incluem também as relações de entrada.
- A estimativa de três transferências por bloco do plano descreve o caso de referência. A ordenação reaproveitada, os passes adicionais e os lotes de uma partição grande alteram o número de passagens. O cache, a alocação física e o descritor podem alterar o custo físico observado em relação ao modelo.

### Revisão e evidência

O código bruto foi preservado em `tmp/frente5_codigo_bruto.patch` na pasta da disciplina. Com o único frame WORK fixado, o teste `test_temporary_can_retry_block_allocation_after_buffer_exhaustion` provocou uma falha na fixação do bloco recém-alocado. Na primeira versão, a tentativa seguinte usava o bloco 2 e deixava o bloco 1 sem uma página válida. A revisão devolve o bloco à lista livre do FileManager quando o pin falha. O mesmo teste usa novamente o bloco 1 e lê a tupla com zero pins ao fechar.

Os testes comparam os dois operadores com SQLite, incluindo passes adicionais de merge, reutilização de ordem, partições vazias, concentração de chaves, troca do lado de construção e retomada no interior de uma página. As execuções com heap físico usam LRU e MRU. A verificação inclui o limite de 20 frames, o fechamento após interrupção e a correspondência entre os totais globais e o I/O dos temporários quando as entradas vêm de leitores em memória.

A suíte da branch passou com 40 testes. Na bancada amostral com semente 5, os dois operadores retornaram 300 linhas validadas pelo SQLite com varredura de heap nos dois lados. O sort-merge atingiu 17 frames WORK e o partition-hash atingiu 19. Os testes amostrais com B+ também retornaram 300 linhas por operação. Com primária no mestre e secundária no detalhe, o sort-merge aproveitou as duas ordens e dispensou temporários. O partition-hash usou 19 frames com caminhos secundários nos dois lados.

```powershell
python -B -m unittest discover -s tests -v
```

## Frente 6 — Banco de experimentos

### Paulo César Vaz

O commit `fbc53af` conserva a primeira geração do esquema, do executor e dos adaptadores físicos. A revisão manteve o gerador e a validação de multiconjuntos com SQLite. Acrescentou a CLI, a agregação por repetição, os gráficos e os testes do protocolo.

### Revisão e evidência

Com a semente 480, o BNLJ pequeno/pequeno sem índices teve a carga rejeitada por um motivo físico. O detalhe com 500 inscrições ocupava 26 blocos de 4 KiB e ultrapassava os 20 frames WORK. A revisão reduziu a entrada desse cenário a 300 inscrições, que ocuparam 16 blocos. O BNLJ passou a produzir 300 linhas verificadas pelo SQLite e a medir 21 transferências em cada uma das três repetições, tanto com LRU quanto com MRU.

O primeiro teste da tupla Curso também revelou que a previsão manual omitia o bitmap de nulos. O deslocamento do VARCHAR era 9 bytes. A amostra documentada foi corrigida para corresponder ao codec e o teste agora fixa os 17 bytes completos.

```powershell
python -B -m src.benchmark --suite smoke --maintenance --output resultados/fumaca
python -B -m src.benchmark --suite join --profile sample --policy LRU --output resultados/juncoes
python -B -m unittest tests.test_benchmark -v
```

Na revisão usada para fechar a validação, a suíte integrada passou com 78 testes. A bancada validou 582 medições por perfil no SQLite (1.164 nos perfis amostral e de referência), incluindo os 45 cenários de junção e as 52 variantes de seleção de cada perfil. O [relatório técnico da Frente 6](relatorio_tecnico_frente_6.md) resume os custos, incluindo a divergência entre a estimativa de BNLJ e a leitura secundária por RIDs. O pacote de evidências preserva as linhas de cada repetição, os contadores de carga e manutenção e as identidades dos módulos usados na integração.

### Revisão durante a execução da matriz

O teste MRU falhou intermitentemente. O trecho original `self._timestamps[frame_id] = time.monotonic()` podia atribuir o mesmo valor a duas desfixações consecutivas. A sequência inteira da versão revisada registra a ordem de cada desfixação. A suíte integrada, hoje com 78 testes, passou depois da alteração.

O BNLJ comparava todos os campos comuns por meio de um gerador para cada par de tuplas. Agora ele compara primeiro o CPF e só verifica os demais campos quando há igualdade. O gerenciador de arquivos também reaproveita o caminho canônico dos arquivos já abertos. As duas mudanças visam reduzir o trabalho de CPU e do sistema de arquivos durante a execução. As leituras e gravações de blocos continuam contabilizadas pela bancada.

Nas entradas secundárias, o cursor pode produzir grupos com poucas tuplas ao alternar os RIDs entre páginas. O BNLJ anterior decodificava a parte externa para cada grupo. A revisão reúne esses grupos em uma página WORK de 4.096 bytes e reaproveita a decodificação externa para todas as tuplas do bloco de trabalho. O lote externo continua limitado a 18 frames. As comparações continuam sendo de laço aninhado, e o cursor continua resolvendo todos os RIDs.
