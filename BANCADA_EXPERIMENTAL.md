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
python -B -m src.benchmark --suite all --profile reference --output resultados/referencia
```

A matriz de joins tem 45 casos de `Aluno NATURAL JOIN Inscricao_Aluno_Turma`. O caminho primário dos joins usa B+ sobre CPF. O caminho secundário usa B+ sobre heap. As seleções expandem os casos básicos em 52 variantes, incluindo as quatro desigualdades, as duas seletividades, as B+ secundárias sobre heap, hash e B+ primária e a varredura exigida pelo hash para faixas. A igualdade opera sobre a chave única `inscricao_id`; a faixa usa `nota`.

`--policy LRU|MRU|both` e `--cache cold|warm|both` comparam condições mantendo semente, cenário e perfil. A opção `--case` é repetível e permite executar posições específicas da suíte. Os joins aceitam `--algorithm` e `--size`. O perfil de referência pode demorar, especialmente nas junções BNLJ grandes. O perfil amostral permite validar a matriz com classes de tamanho reais e menos tuplas.

## Protocolo e resultados

1. O executor gera as tuplas, carrega o espelho SQLite com PKs e FKs e constrói a organização solicitada. A carga tem seus próprios contadores. A opção `--maintenance` remove e reinsere uma ocorrência em cada relação física, compacta o heap e atualiza as referências secundárias. O CSV inclui a ocupação antes e depois.
2. Cada repetição cria um buffer novo. Para cache quente, executa a mesma operação antes de zerar os contadores. O intervalo inclui abrir os caminhos, consumir o operador e executar o flush final. A comparação SQLite roda após o fechamento dos contadores e verifica colunas e multiplicidade.
3. A CLI grava `medicoes.csv` por repetição, `resumo.csv` com média, estimativa e CV, `custos.svg` e `relatorio_tecnico.md`. Cenários que apresentem erro entram em `falhas.csv`. A saída do processo é diferente de zero se houver falhas ou grupos com CV de 5% ou mais. Séries com zero constante ficam explícitas com CV indefinido.

Os contadores são do FileManager e do BufferPoolManager. Cache frio significa iniciar com buffer lógico vazio. As gravações físicas são as transferências observadas pela infraestrutura do projeto, que não mede a cache do sistema operacional. O relatório confronta a estimativa de blocos com a medida e mantém seeks, hits, expulsões sujas e gravações forçadas disponíveis para interpretar as diferenças.

O campo `operator_stats` registra os lotes e varreduras internas do BNLJ. Sort-merge e partition-hash exportam as estatísticas fornecidas pelo respectivo operador, incluindo pico de WORK, passes e temporários quando aplicáveis.
