# Roteiro de Fala Completo (Aprofundado) — Apresentação Oral (Avaliação 2 — COS480)
**Base:** [slides.pdf](slides.pdf) (14 slides) · **Objetivo:** texto pronto para leitura/fala natural em apresentação acadêmica, aprofundando decisões técnicas, justificativas teóricas ([SKS]/[EN]) e explicações causais dos resultados experimentais.

---

## Slide 1 — Capa
> "Bom dia/boa tarde, professor Milton e colegas. Nós somos o grupo composto por Arthur Monteiro Senra, Carolina Falcão Fernandez dos Santos, Paulo César Vaz, Pedro Nunes de Oliveira Pessanha, Raphaela Barbosa e Ryan Domingos dos Santos Saraiva.
> Hoje vamos apresentar a nossa **Bancada de Testes de Sistema de Banco de Dados** desenvolvida para a Avaliação 2 de Construção de Banco de Dados.
> Estruturamos a apresentação em dois blocos bem claros: na primeira parte, mostramos exatamente **o que foi implementado** em cada uma das quatro camadas da arquitetura e por que tomamos cada decisão física diante das alternativas da literatura; na segunda parte, apresentamos os **resultados experimentais** confrontando os modelos teóricos de Silberschatz e Elmasri & Navathe com as medições reais da nossa bancada, explicando as divergências observadas e fechando com um **guia prático de recomendação** de configuração física do SBD por perfil de carga."

---

## Slide 2 — Objetivo, Invariantes e Arquitetura em 4 Camadas
> "O objetivo central do projeto é responder empiricamente à pergunta da disciplina: *qual configuração física do SBD — envolvendo organização primária de arquivos, índices auxiliares, política de buffer pool e algoritmo de execução — é mais adequada para processar eficientemente uma dada carga de trabalho sobre uma determinada base de dados?*
> Como o gargalo dominante em SGBDs é a transferência entre memória secundária e memória principal, nossa métrica primária é o **número de blocos de 4 KiB transferidos** entre o disco simulado e o *buffer pool* — complementada por *seeks*, taxa de acerto (*hit ratio*) e ocupação em disco.
>
> Para que essas medições sejam comparáveis e fiéis a um SGBD real, construímos o sistema em **quatro camadas estritamente desacopladas**, seguindo quatro invariantes arquiteturais obrigatórias:
> - **Primeira invariante — Isolamento de camadas:** cada camada consome exclusivamente a interface da camada imediatamente inferior. A Bancada (Camada 4) aciona o Mini Monitor de Execução (Camada 3), que consome caminhos de acesso do Gerente de Armazenamento (Camada 2), que por sua vez opera apenas sobre páginas fixadas pelo Gerente de Buffer Pool e pelo Gerente de Arquivos (Camada 1).
> - **Segunda invariante — Acesso exclusivo via Buffer Pool:** nenhuma organização de arquivo, índice ou operador de junção pode ler ou escrever blocos diretamente em disco. Inclusive, implementamos uma auditoria automatizada por AST em `tests/test_stress.py` que garante zero chamadas a `open()`, `read_block()` ou `write_block()` nas camadas superiores.
> - **Terceira invariante — Sem parser nem otimizador SQL:** os algoritmos e caminhos de acesso são escolhidos explicitamente pelo orquestrador de experimentos, para podermos variar exatamente um fator por vez.
> - **Quarta invariante — Limite rígido de memória:** nenhum algoritmo de junção ou ordenação pode alocar listas ou dicionários ilimitados em RAM do Python; todos operam estritamente dentro dos **20 frames** reservados à partição `WORK`."

---

## Slide 3 — Camada 1: Gerente de Arquivos e Gerente de Buffer Pool
> "Começando pela base do sistema, na **Camada 1** temos dois componentes fundamentais: o **Gerente de Arquivos** (`src/storage/`) e o **Gerente de Buffer Pool** (`src/buffer/`).
>
> No **Gerente de Arquivos**, nossa primeira decisão crítica foi adotar **blocos fixos de 4 KiB (4.096 bytes)**. Por quê? Primeiro, porque 4 KiB coincide nativamente com o tamanho de página de memória virtual dos sistemas operacionais modernos e com setores físicos 4Kn, evitando *overhead* de desalinhamento. Segundo, porque 4 KiB oferece o melhor compromisso entre *fan-out* e granularidade de memória: na nossa Árvore B+, obtivemos um *fan-out* de **186 filhos** por nó interno, permitindo indexar dezenas de milhares de registros com altura 3; enquanto no *buffer pool* de 400 KiB temos **100 frames** disponíveis. Preterimos **2 KiB** porque dobraria o número de transferências em varreduras e aumentaria o desperdício percentual de cabeçalho; e preterimos **8 KiB** porque cortaria pela metade o número de frames simultâneos no buffer, reduzindo os lotes do BNLJ e o número de partições do Partition-Hash.
>
> Para alocação, adotamos **offset direto em $O(1)$** (`block_id * 4096`), um arquivo por relação ou índice, descartando alocação encadeada (que exigiria $k$ leituras para alcançar o bloco $k$) e contígua pré-fixada (que inviabilizaria crescimento dinâmico). O **Bloco 0 (`FileHeader`)** concentra todos os metadados do arquivo e é carregado em exatamente 1 I/O físico na abertura. Blocos desalocados são gerenciados por uma **Free List LIFO em $O(1)$**, que consome **zero bytes adicionais** em disco por gravar o ponteiro nos primeiros 4 bytes do próprio bloco livre. Por fim, o `FileManager` instrumenta contadores locais e globais separando **leituras/gravações sequenciais** — quando o bloco solicitado é exatamente o sucessor do último acessado no mesmo arquivo — de **acessos aleatórios (*seeks*)**, incluindo a alternância entre arquivos diferentes no barramento global.
>
> Acima dele, o **Buffer Pool Manager** trabalha com **100 frames na proporção 1:1** com os blocos de disco, divididos em **quatro cotas fixas rígidas**: **5 frames para `CATALOG`**, **25 para `INDEX`**, **50 para `DATA`** e **20 para `WORK`**. Escolhemos cotas rígidas em vez de um *pool* compartilhado por dois motivos: primeiro, eliminar o fenômeno de ***buffer pollution***, onde uma varredura sequencial em tabela grande expulsaria nós internos de B+ ou metadados de catálogo; segundo, garantir o determinismo analítico exigido pelas fórmulas dos livros, onde o parâmetro de memória $B = 20$ precisa ser constante durante toda a junção.
> Implementamos as **quatro políticas clássicas de substituição**: **`LRU`**, **`MRU`**, **`FIFO`** e **`Clock` (Segunda Chance)** — todas respeitando **`toss_immediate`** (descarte prioritário após varreduras de passagem única) e **retenção preferencial hierárquica** (prioridade 3 para catálogo, 2 para nós internos e diretório hash, 1 para folhas e 0 para dados/trabalho). E para erradicar um dos bugs mais clássicos de SGBDs — vazamento de *pins* ou esquecimento de *dirty bit* — encapsulamos todo acesso a páginas no *context manager* **`pin_guard`**, que garante `unpin` atômico mesmo diante de exceções."

---

## Slide 4 — Camada 2: Registros, Organizações Primárias e Índices
> "Subindo para a **Camada 2**, implementamos a representação física dos dados, as **5 organizações primárias** exigidas e todos os **índices auxiliares** da matriz do enunciado.
>
> No nível interno da página, adotamos **blocagem não estendida (*unspanned*)** — nenhuma tupla cruza a fronteira de 4 KiB — sobre uma ***slotted page*** com cabeçalho de 16 bytes, diretório de slots de 4 bytes `(offset, length)` crescendo do início para o meio e corpo de registros crescendo do fim para o meio. Isso nos dá endereçamento universal por **`RID = (block_id, slot_num)`**. O codec serializa campos fixos (`INT`, `FLOAT`, `CHAR`), variáveis (`VARCHAR` UTF-8), multivalorados com prefixo de contagem, *Null Bitmap* de 1 a 2 bytes e campos derivados computados na leitura. Na deleção, aplicamos um ***tombstone* (`0xFFFF`)** no slot em vez de renumerar os slots vizinhos: assim, quando a página passa por **compactação sob demanda (*lazy defragmentation*)**, todos os RIDs vivos permanecem 100% válidos sem invalidar ponteiros de índices secundários.
>
> Sobre essa base, implementamos as três famílias de organização primária:
> 1. **Heap File:** arquivo não ordenado apoiado por um **diretório de espaço livre (FSM)** persistido em disco a partir do Bloco 1 (2.048 entradas por página) e indexado por um bitmap de capacidades em memória, permitindo localizar uma página com espaço suficiente em $O(1)$ sem varrer blocos cheios. O esquema e os caminhos físicos são registrados no catálogo versionado `catalog.cbd`, com um coordenador (`maintenance.update_indexes`) que propaga inclusões, remoções e movimentações de RID para os índices secundários com *rollback* em caso de falha.
> 2. **Árvore B+ Primária (`UNIQUE` e `NOT UNIQUE`) e Secundária (`NOT UNIQUE`):** na primária, os registros completos residem nas folhas duplamente encadeadas (`prev`/`next`), com *fan-out* de 186 filhos (ocupação mínima estrita de 50%, ou seja, 93 filhos em nós internos), *bulk loading bottom-up*, propagação de *splits* até a raiz, redistribuição/fusão e tratamento de separadores UTF-8 longos (> 13 bytes) sem estourar o buffer de índice. Na **B+ Secundária**, garantimos **ausência de repetição de chave nas folhas**: cada chave aponta para uma *posting list* compacta de RIDs (6 bytes cada) com encadeamento de blocos de *overflow* (681 RIDs por bloco), funcionando tanto sobre Heap quanto como índice *clustering* sobre B+ primária e Hash primário.
> 3. **Hash Externo Estático (`UNIQUE`, `NOT UNIQUE` e Secundário `UNIQUE` sobre Heap):** usa a função **MurmurHash3 x86 de 32 bits** (pela ótima dispersão avalanche), diretório estático multipágina dimensionado para fator de carga alvo **0,75** e resolução de colisões por encadeamento de blocos de *overflow* de 4 KiB."

---

## Slide 5 — Camadas 3 e 4: Operadores Relacionais, Base Universitária e Validação
> "Na **Camada 3**, o Mini Monitor de Execução implementa as duas famílias de operações do escopo:
> - **Seleções:** igualdade pontual em chave `UNIQUE` (`inscricao_id`) e seleção por faixa com os quatro comparadores (`<`, `<=`, `>`, `>=`) em campo `NOT UNIQUE` (`nota`) calibrados para seletividades exatas de **1%** e **50%**.
> - **Três algoritmos de Junção Natural PK–FK (`Aluno` $\bowtie_{\text{cpf}}$ `Inscricao_Aluno_Turma`):**
>   1. **Block Nested-Loop Join (BNLJ):** escolhe automaticamente a menor relação física como externa, carrega lotes de até $B - 2 = 18$ frames `WORK` reais (reservando 1 frame para entrada interna e 1 para saída/empacotamento) e varre a interna bloco a bloco.
>   2. **Sort-Merge Join (SMJ):** verifica se o caminho de acesso já entrega ordem na chave de junção (caso da B+); quando não entrega, gera *runs* ordenadas com *heapsort* in-page no diretório de slots usando 19 frames `WORK` e executa intercalação multi-vias em arquivos temporários (`FILE_TYPE_WORK`) contabilizados integralmente pelo `FileManager` e pelo `BufferPoolManager`.
>   3. **Partition-Hash Join (PHJ):** particiona ambas as relações em $B - 1 = 19$ pares temporários usando $h_1$ (`blake2s`) e, na fase de sondagem, escolhe a menor partição de cada par para construir a tabela hash ($h_2$). Um ponto arquitetural forte: **até os cabeçalhos e nós da tabela hash em memória são paginados dentro dos frames `WORK`**, então mesmo sob *skew* extremo (quando uma única chave não cabe em 18 frames), o operador divide a construção em múltiplos lotes sem jamais violar o limite de 20 frames!
>
> Na **Camada 4**, geramos a base universitária reproduzível com semente 480 e 6 tabelas — destacando no perfil de referência **5.000 alunos** (223 blocos no Heap) e **25.000 inscrições** (1.289 blocos no Heap), e para o porte pequeno ($\le 20$ blocos) 100 alunos (5 blocos) e 300 inscrições (16 blocos).
> Executamos **1.164 medições principais** (582 amostrais + 582 de referência), além de **808 consultas de clustering**, **84 medições das 4 políticas**, **72 de cache frio/quente** e **18 de prefetching** — **100% validadas contra o oráculo SQLite** (conferindo colunas e multiplicidade), com **CV = 0,00%** em todos os grupos e **78/78 testes automatizados** (unitários, de estresse e de guardrails) passando sem falhas."

---

## Slide 6 — Resultados: Ocupação Detalhada em Memória Secundária
> "Entrando agora na parte experimental, o primeiro indicador obrigatório é a **ocupação em memória secundária** de `Inscricao_Aluno_Turma` (25.000 registros), antes e depois da manutenção, discriminando blocos de dados, estruturas auxiliares e *overflow*.
>
> Observem três comportamentos muito claros na tabela:
> - Primeiro, o **Heap** ocupa **1.291 blocos** (1.289 de dados + Bloco 0 + 1 bloco de diretório FSM). Quando organizamos os mesmos 25.000 registros em uma **Árvore B+ Primária**, o custo sobe para apenas **1.308 a 1.310 blocos** — ou seja, apenas **8 a 9 nós internos** (um acréscimo mínimo de **1,3%** de espaço!), o que mostra a altíssima eficiência do *fan-out* de 186 em páginas de 4 KiB.
> - Segundo, vejam o contraste no **Hash Primário**: para a chave `UNIQUE` (`inscricao_id`), ele ocupa **1.872 blocos** (1.691 baldes dimensionados para fator de carga 0,75 + 2 de diretório + 178 de *overflow*). Porém, quando usamos Hash Primário na chave **`NOT UNIQUE` (`nota`)**, a ocupação dispara para **2.908 blocos** (mais que o dobro do Heap!), com **1.214 blocos de *overflow***. Por quê? Porque `nota` tem apenas 100 valores distintos — todas as 250 ocorrências de cada nota colidem obrigatoriamente no mesmo balde, formando cadeias de até 25 blocos de *overflow*! Isso demonstra empiricamente por que **hashing estático sobre atributo de baixa cardinalidade desperdiça espaço e degrada o desempenho**.
> - Terceiro, os **índices secundários**: o Hash secundário `UNIQUE` ocupa 199 blocos, enquanto a **B+ secundária `NOT UNIQUE`** ocupa apenas **52 blocos (208 KiB)** — 50 folhas, 1 nó interno e o Bloco 0 — justamente porque nossa implementação armazena cada chave uma única vez seguida de sua *posting list* compacta de RIDs.
> - Por fim, na matriz principal a manutenção remove e reinsere uma tupla, razão pela qual apenas a B+ `NOT UNIQUE` variou de 1.308 para 1.310 blocos; cargas pesadas de manutenção (400 a 600 operações forçando *splits*, *merges* e compactações) foram validadas em separado na suíte de estresse."

---

## Slide 7 — Resultados: Seleção Pontual em Chave `UNIQUE` (`inscricao_id`)
> "Na **seleção pontual por igualdade** em chave única (`inscricao_id`), o gráfico em escala logarítmica deixa evidente o abismo entre ausência e presença de índice.
>
> - Sem índice, o **Heap** transferiu **1.289 blocos** (com 1 *seek* e 0% de *hit ratio*), coincidindo exatamente com o modelo $b = 1.289$. Vale destacar uma nuance importante em relação à literatura: Silberschatz e Elmasri citam custo médio $b/2 \approx 645$ blocos assumindo parada antecipada assim que a chave única é encontrada; nossa primitiva `selection.equal` percorre o cursor completo de varredura do Heap, por isso mede $b$ integralmente.
> - Com índice, todos os três caminhos — **B+ Primária**, **Hash Primário** e **Hash Secundário sobre Heap** — caíram de 1.289 para apenas **3 blocos** em cache frio (uma redução de **430 vezes**!).
> - Na **B+ Primária**, os 3 blocos coincidem exatamente com a altura da árvore ($h = 3$, com 40% de *hit ratio* em acessos repetidos a nós durante a descida).
> - Já no **Hash Primário**, o modelo teórico simplificado estimou $1 + \overline{\text{overflow}} = 1{,}11$ blocos, mas medimos **3 blocos**. Por que essa divergência? Porque em **cache frio**, o primeiro acesso precisa ler também a página do **diretório estático** (1 bloco), depois o **balde primário** (1 bloco) e, para a chave sorteada, **1 bloco de *overflow*** na cadeia — somando 3 transferências. Em cache quente, como veremos adiante, o diretório permanece retido com prioridade 2 na cota `INDEX` e o custo cai a zero.
> - **Conclusão prática deste slide:** para cargas OLTP puras de busca por igualdade, **Hash** (primário ou secundário) é excelente; mas a **B+ Primária** entrega exatamente os mesmos 3 blocos a frio e ainda atende buscas por faixa e ordenação."

---

## Slide 8 — Resultados: Seleção por Faixa (`nota`: 1% vs. 50%)
> "Quando passamos para **seleção por faixa** em campo `NOT UNIQUE` (`nota <= 0` para 1% e `nota <= 49` para 50%), o cenário muda radicalmente — e aqui vemos um dos resultados mais didáticos de toda a disciplina.
>
> - A **Árvore B+ Primária** vence em **ambas** as seletividades: em 1%, transfere apenas **15 blocos** (teórico 16) com 3 *seeks*; em 50%, transfere **651 blocos** (teórico 653) com apenas 4 *seeks*. Isso acontece porque, após descer os 3 níveis da árvore, ela simplesmente percorre o encadeamento sequencial das folhas (`next_leaf`), lendo apenas os blocos que realmente contêm registros qualificados.
> - O **Hash Primário** vai muito mal nos dois casos (**2.907 blocos** e 1.317 *seeks*): como hashing destrói a ordenação, ele é obrigado a fazer uma varredura completa de todos os baldes e cadeias de *overflow* — ficando mais que o dobro mais lento que o próprio Heap Scan (1.289 blocos)!
> - E o resultado mais impressionante está na **B+ Secundária sobre Heap**: em **1% de seletividade**, ela ainda vence o Heap Scan (**249 blocos** vs. 1.289, muito próximo do teórico 253). Mas em **50% de seletividade**, ela **colapsa para 12.446 blocos** (quase **10 vezes pior** do que ignorar o índice e varrer o Heap inteiro!), com **11.968 *seeks*** e taxa de acerto de apenas **0,6%**. Por quê? Porque os 12.500 registros qualificados estão espalhados aleatoriamente pelos 1.289 blocos do Heap; como a cota `DATA` só tem 50 frames, o índice secundário lê, expulsa e relê as mesmas páginas do Heap dezenas de vezes — exatamente como prevê a fórmula $h + \lceil s \cdot b_{\text{folhas}} \rceil + s \cdot N = 12.527$ de Elmasri & Navathe."

---

## Slide 9 — Resultados: Efeito do Clustering Físico (25.000 inscrições)
> "Mas reparem nas duas últimas barras do slide anterior: quando usamos a **mesma B+ Secundária** sobre B+ Primária ou Hash Primário **clusterizados por `nota`**, o custo da faixa de 50% despencou de 12.446 para cerca de **680 blocos**!
>
> Para isolar e provar rigorosamente esse fenômeno exigido no §3.4 do enunciado, executamos um experimento dedicado de **clustering físico** com **808 consultas validadas no SQLite** sobre as 25.000 inscrições (100 igualdades + faixa de 50%, antes e depois da manutenção), comparando o arranjo **controle** (tabela base organizada fisicamente pela PK `inscricao_id`) contra o arranjo **clustering** (tabela base organizada fisicamente por `nota`).
>
> Os números no gráfico falam por si:
> - No **controle**, uma única igualdade por nota precisava visitar em média **248 blocos distintos** na B+ e **233** no Hash; na faixa de 50%, a B+ secundária gerava **12.410 leituras físicas** sobre B+ e **11.664** sobre Hash.
> - Com o **clustering físico**, a média por igualdade cai para apenas **13,9 blocos** na B+ e **13,1** no Hash. E na faixa de 50%, a taxa de acerto do Buffer Pool salta de **0,6% para 94,6%** (11.850 *hits* em 12.527 requisições!), fazendo as leituras físicas despencarem para **649 blocos na B+ (-94,8%, ou 19,1× menos I/O)** e **654 blocos no Hash (-94,4%, ou 17,8× menos I/O)**.
> Isso comprova que o desempenho de um índice secundário em consultas por faixa não depende só da árvore do índice, mas sobretudo da **localidade física dos RIDs** na organização primária."

---

## Slide 10 — Resultados: Junções por Porte das Relações (`P×P`, `P×G`, `G×G`)
> "Passando agora para a operação central do trabalho — **Junção Natural (`Aluno` $\bowtie_{\text{cpf}}$ `Inscricao_Aluno_Turma`)** — este slide mostra como o **porte das relações frente aos 20 frames da cota `WORK`** determina qual algoritmo deve ser escolhido.
>
> Olhando primeiro o gráfico da esquerda (**sem índices**, `scan/scan`):
> - Nos portes **`Pequena × Pequena`** (5 e 16 blocos) e **`Pequena × Grande`** (5 e 1.290 blocos), o **Block Nested-Loop Join (BNLJ)** vence com enorme vantagem: apenas **21 blocos** em `P×P` e **1.295 blocos** em `P×G`, contra **8.032** do Partition-Hash e **21.289** do Sort-Merge em `P×G`. Por quê? Porque a tabela menor (`Aluno`, com 5 blocos) **cabe inteira nos $B - 2 = 18$ frames** reservados à relação externa! Assim, o BNLJ carrega `Aluno` uma única vez e faz uma única varredura sequencial de `Inscricao` ($b_R + b_S = 5 + 1.290 = 1.295$), sem pagar o custo de gravar nem reler arquivos temporários em disco.
> - Porém, assim que ambas as tabelas excedem o buffer (**`Grande × Grande`**, 223 e 1.289 blocos), a vantagem do BNLJ desaparece: ele precisa de $\lceil 223 / 18 \rceil = 13$ varreduras completas da interna, subindo para **16.980 blocos** — valor que coincidiu **no bloco exato** com a fórmula teórica $b_R + \lceil b_R / (B-2) \rceil \cdot b_S$! Nesse porte, o **Partition-Hash** assume a liderança sem índices com **9.325 blocos**.
>
> E olhando o gráfico da direita (**com B+ primária em ambas**, `primary/primary`), vemos uma virada espetacular em `Grande × Grande`: o **Sort-Merge** despenca de 23.784 para apenas **1.526 blocos**, vencendo todos os outros algoritmos!"

---

## Slide 11 — Resultados: Junção `Grande × Grande` nos 5 Pares de Acesso
> "Este slide aprofunda justamente a junção **`Grande × Grande`** nos **5 pares de acesso** da matriz experimental (`scan/scan`, `primary/scan`, `primary/primary`, `primary/secondary` e `secondary/secondary`), e resume as **três grandes lições** do confronto teórico vs. medido:
>
> 1. **Primeira lição — Sort-Merge `primary/primary` é o campeão absoluto da bancada (1.526 blocos, 0 gravações):** a fórmula genérica de duas passadas estima $3(b_R + b_S) = 4.572$ blocos, mas o custo medido foi 3 vezes menor. Por quê? Porque nosso operador inspeciona o descritor dos caminhos: como ambas as entradas vêm de Árvores B+ primárias sobre `cpf`, ele **dispensa integralmente a ordenação externa** e executa uma única mescla linear ($b_R + b_S = 225 + 1.299 = 1.524$, mais 2 blocos de navegação).
> 2. **Segunda lição — Sem índices (`scan/scan`), o Partition-Hash vence (9.325 blocos):** ele supera tanto o BNLJ (16.980) quanto o Sort-Merge (23.784). Por que ambos ficaram acima do modelo simplificado de $3(b_R+b_S) = 4.536$? No **Sort-Merge**, com $b_S = 1.289$ blocos e $M = 20$ frames, o número de *runs* iniciais exige $\lceil \log_{19}(1.289 / 19) \rceil = 2$ níveis reais de intercalação (mais a contabilização dos Bloco 0 dos arquivos temporários). Já no **Partition-Hash**, a diferença sobre 4.536 vem da criação/flush dos **38 descritores temporários** (19 pares) e de múltiplos lotes de *build* quando uma partição + tabela hash paginada excedem 18 frames `WORK`. Mesmo assim, o PHJ permanece muito superior ao SMJ sem ordenação prévia.
> 3. **Terceira lição — Nunca usar B+ secundária não clusterizada como entrada de BNLJ:** nos cenários `primary/secondary` e `secondary/secondary`, o BNLJ explode para **313.722** e **458.464 blocos** (com mais de 450 mil *seeks*!), porque o cursor secundário percorre RIDs fora da ordem física do Heap e revisita as mesmas páginas em cada uma das 13 varreduras internas. Já Sort-Merge e Partition-Hash pagam esse acesso aleatório apenas uma vez na leitura inicial (~24k–32k blocos)."

---

## Slide 12 — Resultados: Comparação das 4 Políticas (`LRU`, `MRU`, `FIFO`, `Clock`)
> "Neste slide apresentamos o experimento controlado comparando as **quatro políticas de substituição do Buffer Pool** (`LRU`, `MRU`, `FIFO` e `Clock`) mantendo fixos base, semente, cotas e algoritmos.
>
> O resultado confirma com precisão o que Silberschatz descreve sobre o fenômeno de ***sequential flooding***:
> - No **BNLJ `scan/scan` Grande $\times$ Grande**, a tabela interna (`Inscricao`, 1.289 blocos) é muito maior que os 50 frames da cota `DATA` e é varrida ciclicamente 13 vezes. Sob **`LRU`, `FIFO` e `Clock`**, cada nova página lida expulsa justamente as páginas mais antigas — que são exatamente as primeiras páginas da próxima iteração do laço! Como consequência, a taxa de acerto cai a zero e todas as três políticas empatam em **16.980 blocos**.
> - Sob **`MRU`**, ao expulsar a página que acabou de ser lida, as primeiras páginas da tabela permanecem residentes no buffer e viram *hits* na iteração seguinte — economizando **384 blocos** em `scan/scan` (e até **600 blocos** em `primary/scan` e **456 blocos** na faixa 50% secundária sobre Heap!).
> - Por outro lado, o `MRU` não é sempre melhor: quando existe **localidade temporal ou espacial** — como na faixa de 50% sobre **B+ secundária clustering** — **`LRU` e `Clock` vencem o `MRU`** (**677 blocos** contra **698**), porque páginas recém-acessadas são reutilizadas logo em seguida. E o **`Clock` (Segunda Chance)** igualou o desempenho do `LRU` em todos os cenários com menor custo de manutenção de metadados."

---

## Slide 13 — Resultados: Cache Frio vs. Quente e Prefetching em Lote
> "Para fechar a avaliação do Buffer Pool, isolamos dois mecanismos adicionais: **aquecimento de cache** e ***prefetching* em lote**.
>
> - À esquerda, comparamos **Cache Frio (`cold`) vs. Cache Quente (`warm`)** sob política `LRU`. Sempre que o conjunto de trabalho (*working set*) cabe nas cotas `INDEX` e `DATA` — como em todas as buscas pontuais indexadas e nas junções `Pequena × Pequena` (BNLJ e Sort-Merge) — o *hit ratio* salta para **100%** e o I/O físico cai para **zero transferências**. Na faixa de 1% em B+ primária, o custo cai de **15 para apenas 1 bloco** (93,3% de redução). Já em varreduras muito maiores que o buffer (Heap Scan de 1.289 blocos ou faixa 50% de 651 blocos), o cache quente não evita *misses* porque as páginas são expulsas antes de serem relidas.
> - À direita, avaliamos **`prefetch_blocks`** em lotes de 1 (desligado), 4 e 8 blocos. Em uma varredura simples de arquivo único, o acesso já é contíguo (1 *seek*). Mas em uma **leitura intercalada de duas tabelas** (`Aluno` + `Inscricao`, somando 1.512 blocos) — simulando consultas concorrentes ou leitura alternada de relações — desligar o prefetch gera **446 *seeks*** por alternância no barramento global. Ativando *prefetching*, o total de blocos lidos permanece 1.512, mas as leituras aleatórias são convertidas em rajadas sequenciais: os ***seeks* caem de 446 para 112 (-74,9%) com lote 4 e para 56 (-87,4%) com lote 8**."

---

## Slide 14 — Conclusão: Qual Configuração do SBD Escolher? *(Fala Principal — ~2 a 2,5 min)*
> "Chegamos então à conclusão, respondendo de forma direta e fundamentada à pergunta central da nossa pesquisa: **qual configuração física do SBD devemos escolher para cada carga de trabalho?**
>
> A primeira grande conclusão empírica do trabalho é que **não existe uma configuração física universalmente ótima**: uma estrutura que é 400 vezes melhor em uma consulta pode ser 10 vezes pior em outra — como vimos na B+ secundária sobre Heap, que reduz o custo em 5 vezes na faixa de 1% mas piora o desempenho em quase 10 vezes na faixa de 50%. Portanto, a escolha correta deve ser guiada por **quatro dimensões**: o tipo de predicado (igualdade vs. faixa), a seletividade, o porte das tabelas em relação ao buffer e a existência de ordenação física.
>
> Sintetizando nosso guia de recomendações linha a linha na tabela:
>
> 1. **Para cargas OLTP dominadas por buscas pontuais em chave `UNIQUE`:** a escolha ideal é **Hash Estático** (primário ou secundário sobre Heap) ou **Árvore B+ Primária**, combinados com política **`LRU` ou `Clock`**. Ambos reduzem o custo de 1.289 blocos no Heap para apenas **3 blocos a frio** e **zero blocos em cache quente** (100% *hit ratio*). A regra de desempate é clara: escolha **Hash** se a carga for exclusivamente de igualdade em atributo de alta cardinalidade (lembrando que Hash em atributo de baixa cardinalidade como `nota` gera 1.214 blocos de *overflow*); escolha **B+ Primária** se houver qualquer necessidade de consultas ordenadas ou por faixa, pois ela entrega o mesmo custo de 3 blocos na igualdade com apenas 1,3% de overhead de espaço.
> 2. **Para consultas por faixa seletiva ($\approx 1\%$):** a **Árvore B+ Primária** é a recomendação inequívoca (**15 blocos** e apenas 3 *seeks*), superando em 16 vezes a B+ secundária sobre Heap (249 blocos) e em quase 200 vezes o Hash primário (2.907 blocos), que perde totalmente sua utilidade em desigualdades.
> 3. **Para consultas por faixa ampla ($\approx 50\%$):** use **Árvore B+ Primária** (**651 blocos**) ou, se a tabela não puder ser ordenada nesse atributo, prefira a **varredura sequencial do Heap** (1.289 blocos com 1 único *seek*) — **jamais** uma B+ secundária sobre Heap não clusterizado (12.446 blocos e quase 12 mil *seeks*). Caso um índice secundário seja necessário para faixas amplas, o **clustering físico** da tabela base no atributo filtrado é decisivo, pois eleva o *hit ratio* de 0,6% para 94,6% e reduz o I/O em até **19 vezes**.
> 4. **Para junções `Grande × Grande` (onde nenhuma relação cabe no buffer de trabalho):**
>    - Se as tabelas forem frequentemente juntadas pela mesma chave PK–FK, mantenha ambas organizadas em **Árvore B+ Primária** nessa chave e execute **Sort-Merge Join**: foi o **melhor resultado absoluto de toda a bancada** (**1.526 blocos** e zero gravações temporárias — 6× menor que Partition-Hash e 11× menor que BNLJ).
>    - Se **não houver índices** ou a junção ocorrer em atributos não ordenados, escolha **Partition-Hash Join** (**9.325 blocos**), que mantém custo linear e supera confortavelmente o BNLJ quadrático (16.980) e o Sort-Merge com múltiplos passes de intercalação (23.784). E, novamente, evite alimentar o BNLJ com índices secundários não clusterizados, cujo custo explodiu para até 458 mil blocos.
> 5. **Para junções assimétricas `Pequena × Grande`** (quando a tabela menor cabe nos $B - 2 = 18$ frames de trabalho): **não use Sort-Merge nem Partition-Hash** — o **Block Nested-Loop Join** é muito mais eficiente (**1.295 blocos** em uma única passada, sem nenhum custo de materialização temporária), especialmente combinado à política **`MRU`**, que protege contra *sequential flooding* quando a tabela interna excede o buffer.
> 6. **Por fim, nas configurações do Buffer Pool e de E/S:** o **particionamento em cotas fixas** foi essencial para proteger índices e catálogo contra poluição por varreduras; **`LRU` e `Clock`** são as políticas recomendadas para cargas com localidade temporal (com `Clock` oferecendo desempenho equivalente ao `LRU` com menor custo de controle), enquanto **`MRU`** deve ser escolhido especificamente para varreduras cíclicas maiores que o buffer; e, em ambientes com **leituras intercaladas em disco**, habilitar ***prefetching* em lotes de 4 a 8 blocos** reduz drasticamente os *seeks* físicos em até **87,4%**.
>
> Com isso, nossa bancada validou experimentalmente — com 100% de corretude verificada contra o SQLite e estabilidade total (CV = 0%) — os fundamentos teóricos de Silberschatz e Elmasri & Navathe, explicando de forma quantitativa onde e por que o comportamento real de um SGBD diverge dos modelos analíticos simplificados. Muito obrigado pela atenção, e ficamos à disposição para as perguntas."
