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

Os testes usam heaps reais nos dois papéis e comparam a multiplicidade da saída com `NATURAL JOIN` no SQLite, incluindo FKs duplicadas, nulas e sem correspondência. A seleção verifica resultados e seletividade efetiva de 1% e 50% no heap, com os quatro operadores de faixa. A validação dos caminhos com B+ e hash reais depende da integração das Frentes 2 e 3. A matriz de medições e a avaliação de prefetch ficam para a bancada integrada.
