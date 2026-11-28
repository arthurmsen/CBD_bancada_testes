# Pós-mortem da Avaliação 2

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
