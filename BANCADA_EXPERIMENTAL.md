# Bancada experimental da Frente 6

A bancada usa os gerentes do projeto, os caminhos das Frentes 1–3 e os operadores das Frentes 4–5. Execute na raiz de uma revisão que integre essas implementações. A CLI usa a biblioteca padrão do Python. Cada cenário reúne os resultados de uma carga independente, com as mesmas linhas no SQLite.

## Esquema e amostra

Todos os campos da base sintética são obrigatórios. CPF é um identificador fictício de 11 caracteres.

| Relação | Chave primária | Chaves estrangeiras | Outros campos | Volume de referência |
| --- | --- | --- | --- | ---: |
| Curso | `curso_id INT` | — | `nome_curso VARCHAR` | 15 |
| Disciplina | `disciplina_id INT` | `curso_id INT → Curso` | `nome_disciplina VARCHAR` | 75 |
| Turma | `turma_id INT` | `disciplina_id INT → Disciplina` | `periodo CHAR(6)` | 300 |
| Aluno | `cpf CHAR(11)` | `curso_id INT → Curso` | `nome_aluno VARCHAR`, `perfil_academico VARCHAR` | 5.000 |
| Inscricao_Aluno_Turma | `inscricao_id INT` | `cpf CHAR(11) → Aluno`, `turma_id INT → Turma` | `nota INT`, `observacao VARCHAR` | 25.000 |
| Detalhes_do_Aluno | `cpf CHAR(11)` | `cpf CHAR(11) → Aluno` | `email VARCHAR` | 5.000 |

A semente padrão é 480. Cada relação tem uma sequência pseudoaleatória própria. As notas percorrem permutações independentes de 0 a 99, com duplicatas e cardinalidade conhecida para comparar as faixas de 1% e 50%. As colunas textuais de Aluno e Inscricao dão volume físico às tabelas. O perfil amostral usa 500 inscrições nas seleções. Os joins pequenos usam 100 alunos e 300 inscrições. No perfil amostral, os lados grandes têm 650 alunos ou 1.000 inscrições. A classificação é verificada após a carga com o limite de 20 blocos.

A primeira tupla de Curso é `{"curso_id": 1, "nome_curso": "Curso 01"}`. O codec armazena os bytes `00 01 00 00 00 09 00 08 00 43 75 72 73 6f 20 30 31`. A tupla ocupa o slot 0 na primeira página de dados do heap. `SELECT curso_id, nome_curso FROM Curso WHERE curso_id = 1` retorna uma linha com os valores `1` e `Curso 01`. Os testes verificam os bytes e as chaves estrangeiras da amostra.

## Execução

```powershell
python -B -m unittest discover -s tests -v
python -B -m src.benchmark --suite dataset --profile sample --output resultados/base
python -B -m src.benchmark --suite smoke --maintenance --output resultados/fumaca
python -B -m src.benchmark --suite join --profile sample --output resultados/juncoes-amostra
python -B -m src.benchmark --suite selection --profile sample --case 1 --output resultados/consulta-amostra
```

A matriz de joins tem 45 casos de `Aluno NATURAL JOIN Inscricao_Aluno_Turma`. O caminho primário dos joins usa B+ sobre CPF. O caminho secundário usa B+ sobre heap. As seleções expandem os casos básicos em 52 variantes, incluindo as quatro desigualdades, as duas seletividades, as B+ secundárias sobre heap, hash e B+ primária e a varredura exigida pelo hash para faixas. A igualdade opera sobre a chave única `inscricao_id`; a faixa usa `nota`.

`--policy LRU|MRU|both` e `--cache cold|warm|both` comparam condições mantendo semente, cenário e perfil. A opção `--case` é repetível e permite executar posições específicas da suíte. Os joins aceitam `--algorithm` e `--size`. O perfil de referência pode demorar, especialmente nas junções BNLJ grandes. O perfil amostral permite validar a matriz com classes de tamanho reais e menos tuplas.

## Protocolo e resultados

1. O executor gera as tuplas, carrega o espelho SQLite com PKs e FKs e constrói a organização solicitada. A carga tem seus próprios contadores. A opção `--maintenance` remove e reinsere uma ocorrência em cada relação física, compacta o heap e atualiza as referências secundárias. O CSV inclui a ocupação antes e depois.
2. Cada repetição cria um buffer novo. Para cache quente, executa a mesma operação antes de zerar os contadores. O intervalo inclui abrir os caminhos, consumir o operador e executar o flush final. A comparação SQLite roda após o fechamento dos contadores e verifica colunas e multiplicidade.
3. A CLI grava `medicoes.csv` por repetição, `resumo.csv` com média, estimativa e CV, `custos.svg` e `relatorio_tecnico.md`. Cenários que apresentem erro entram em `falhas.csv`. A saída do processo é diferente de zero se houver falhas ou grupos com CV de 5% ou mais. Séries com zero constante ficam explícitas com CV indefinido.

Os contadores são do FileManager e do BufferPoolManager. Cache frio significa iniciar com buffer lógico vazio. As gravações físicas são as transferências observadas pela infraestrutura do projeto, que não mede a cache do sistema operacional. O relatório confronta a estimativa de blocos com a medida e mantém seeks, hits, expulsões sujas e gravações forçadas disponíveis para interpretar as diferenças.

O campo `operator_stats` registra os lotes e varreduras internas do BNLJ. Sort-merge e partition-hash exportam as estatísticas fornecidas pelo respectivo operador, incluindo pico de WORK, passes e temporários quando aplicáveis.

## Clustering físico da B+ secundária (§4.2)

Nas seleções por faixa, a variante clustering usa `nota` como campo físico da organização primária NOT UNIQUE. A PK lógica continua sendo `inscricao_id`. A B+ secundária é um arquivo separado com uma entrada por nota nas folhas e uma lista de RIDs. O controle usa a mesma organização primária e a mesma B+ secundária, com distribuição física por PK. Ambos recebem as mesmas tuplas e usam as mesmas cotas e a mesma semente de hash.

Na árvore primária, a carga em massa ordena por nota. Valores iguais ocupam um intervalo de folhas na ordem de percurso e podem atravessar uma fronteira de página. No hash, a carga agrupada por nota envia todas as ocorrências de um valor para a mesma cadeia de balde. Colisões e overflow permitem compartilhar ou atravessar páginas. Valores de notas vizinhas podem cair em baldes distantes. A ordem global da faixa vem do percurso da B+ secundária.

Para reproduzir a evidência, execute na raiz:

```powershell
python -B -m src.benchmark.clustering --profile sample --output resultados/clustering/amostra.csv
```

Com 500 inscrições e semente 480, cada arranjo executa uma igualdade para cada uma das 100 notas e uma faixa de 50% (`nota <= 49`). Repete-se o conjunto após remover e reinserir uma ocorrência pela rotina da bancada. Cada consulta começa com um novo buffer LRU e contadores zerados. O script compara todas as colunas e multiplicidades com SQLite antes de exportar a linha. Os blocos distintos vêm dos RIDs resolvidos e as leituras físicas vêm dos contadores separados dos arquivos de dados e de índice.

| Organização | Campo físico | Blocos de dados por igualdade (média) | Blocos distintos na faixa | Leituras de dados na faixa |
| --- | --- | ---: | ---: | ---: |
| B+ | inscricao_id | 4,96 | 27 | 46 |
| B+ | nota | 1,23 | 14 | 14 |
| Hash | inscricao_id | 4,70 | 36 | 36 |
| Hash | nota | 1,11 | 28 | 28 |

As duas fases apresentaram os valores da tabela. Na faixa, o controle B+ releu páginas, o que explica as 46 leituras para 27 blocos distintos. O agrupamento por nota concentrou a igualdade nos dois arquivos; na faixa, a árvore primária também aproveitou a ordem das folhas. As 808 observações individuais estão no [CSV amostral](resultados/clustering/amostra.csv). A medição quantifica a localidade desta carga e de um ciclo de manutenção. O perfil de referência pode ser medido pelo mesmo comando com `--profile reference` e outro destino.

## Reproduzir a matriz de avaliação

Execute na raiz do repositório. Os dois perfis executam 52 seleções e 45 junções, cada caso com LRU e MRU e três repetições por política. A configuração usa cache frio, semente 480, 100 frames e uma operação de remoção e reinserção antes das consultas. O CSV registra separadamente os indicadores da carga, manutenção e consulta.

```powershell
python -B -m src.benchmark.matrix --profile sample --output resultados/amostra --batches ../lotes-cbd --workers 4
python -B -m src.benchmark.matrix --profile reference --output resultados/referencia --batches ../lotes-cbd --workers 4
```

Cada lote cobre um caso. Uma nova execução com a mesma pasta de lotes reaproveita os casos concluídos para a mesma revisão e configuração. O arquivo `proveniencia.json` identifica o código por hashes SHA-256 e registra a versão do Python e os parâmetros. Cada perfil produz os CSVs de medições, resumo e falhas, um gráfico SVG e uma tabela detalhada em Markdown. As posições das seleções e das junções são independentes e começam em 1.

## Resultados consolidados

| Perfil | Seleções | Junções | Medições validadas no SQLite | Grupos | CV do custo em blocos |
| --- | ---: | ---: | ---: | ---: | ---: |
| Amostral | 52 | 45 | 582 | 194 | 0% |
| Referência | 52 | 45 | 582 | 194 | 0% |

As duas matrizes terminaram sem falhas. A auditoria conferiu a cobertura de LRU e MRU, as três repetições por grupo, as classes de tamanho, as seletividades efetivas, as transferências de blocos e a ocupação antes e depois da manutenção. O pico observado nas junções foi de 20 frames WORK. Os manifestos dos dois perfis correspondem aos hashes SHA-256 do código executado.

- Amostra. [Medições](resultados/amostra/medicoes.csv) · [Resumo](resultados/amostra/resumo.csv) · [Gráfico](resultados/amostra/custos.svg) · [Proveniência](resultados/amostra/proveniencia.json)
- Referência. [Medições](resultados/referencia/medicoes.csv) · [Resumo](resultados/referencia/resumo.csv) · [Gráfico](resultados/referencia/custos.svg) · [Proveniência](resultados/referencia/proveniencia.json)
