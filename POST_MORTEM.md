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

Na revisão usada para fechar a validação, a suíte integrada passou com 68 testes. A bancada validou 369 medições no SQLite, incluindo os 45 cenários amostrais de junção e as 52 variantes amostrais de seleção. O [relatório técnico](relatorio_tecnico.md) resume os custos, incluindo a divergência entre a estimativa de BNLJ e a leitura secundária por RIDs. O pacote de evidências preserva as linhas de cada repetição, os contadores de carga e manutenção e as identidades dos módulos usados na integração.
