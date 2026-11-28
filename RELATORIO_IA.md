# Relatório de uso de IA — Avaliação 2

## Paulo César Vaz

### Prompt de planejamento

> Vamos fazer um plano de implementação que seja independente, para que várias pessoas possam trabalhar na implementação ao mesmo tempo. Primeiramente, vamos mapear as nossas possibilidades. Ainda precisamos cumprir os requisitos de avaliação do PDF

### Motivo do prompt

O grupo precisava dividir a implementação entre equipes que pudessem trabalhar ao mesmo tempo. Para isso, era preciso identificar o que cada frente poderia desenvolver sozinha e quais interfaces de comunicação teriam de ser combinadas antes da integração. Por exemplo, a equipe de junções pode testar um algoritmo assim que souber como percorrer uma relação por blocos. Enquanto isso, as equipes de armazenamento podem implementar heap, B+ e hash seguindo esse mesmo contrato.

O pedido de conferir o PDF teve uma finalidade prática. Ao distribuir as tarefas, o grupo precisava atribuir também a responsabilidade por testar cada caminho de acesso, medir seu custo e produzir as evidências exigidas na avaliação. O resultado do planejamento foi um mapa de seis frentes apoiadas nos gerentes de arquivos e de buffer desenvolvidos por Arthur.

### Prompt de organização do esqueleto das seis frentes

> Para cada frente, crie o esqueleto, incompleto, mas suficientemente implementado para que a organização de arquivos esteja pronta para cada uma das frentes começar as implementações em seus devidos arquivos, a intenção é organizar o diretório pre-definindo a estrutura de arquivos que vamos seguir.
>
> Referencie a localização desses arquivos onde estao definidas e descritas as frentes. E explique como cada função entra no plano.

### Motivação e aplicação

O mapa de trabalho já definia seis frentes. Faltava traduzir essa divisão em arquivos nos quais os integrantes pudessem começar a programar. O prompt pediu à IA que definisse onde cada componente seria desenvolvido, quais dados receberia e o que entregaria à próxima camada. O esqueleto deveria ser incompleto de propósito. As assinaturas permitiriam iniciar o trabalho em paralelo, enquanto cada equipe ficaria responsável por implementar, revisar e testar os algoritmos de sua frente conforme o plano de Arthur.

Um exemplo é a seleção por igualdade. A equipe de armazenamento ficou com a tarefa de localizar os registros e disponibilizá-los por um cursor. A equipe de seleções pôde implementar o consumo desse cursor e testar seu fechamento com um leitor de exemplo, antes de integrar o heap, a B+ ou o hash. Esse acordo ficou expresso no [contrato compartilhado](src/contracts.py) e no [módulo de seleção](src/operators/selection.py).

A segunda parte do pedido ligou o planejamento ao código. Para cada frente, o grupo passou a poder consultar o arquivo de implementação, o papel de cada função e o teste correspondente. As operações ainda pendentes ficaram identificadas no código. Assim, quem assume uma tarefa consegue distinguir uma interface já disponível de um algoritmo que ainda precisa desenvolver. As referências estão no [guia das frentes](AGENTS.MD) e no [mapa de trabalho paralelo](MAPA_TRABALHO_PARALELO.md).

### Prompt de implementação da Frente 1

> Sua meta é implementar a frente 1. Estime o tempo necessário para conclusão e a cada ciclo retorne a porcentagem de conclusão da meta. As outras frentes não são sua responsabilidade, utilize os arquivos .md do projeto como guia, especificamente AGENTS.MD.

### Motivação e aplicação

A Frente 1 precisava entregar a camada de registros sobre os gerentes de arquivos e de buffer já existentes. O prompt delimitou a implementação ao formato dos registros, às páginas com slots, ao catálogo e ao heap. Também pediu uma estimativa de duração e atualizações percentuais por ciclo para acompanhar a implementação e os testes.

A IA usou o AGENTS.MD e o plano de implementação para definir o formato em disco e as operações do heap. A validação verificou a preservação dos RIDs após compactação, a reabertura do catálogo e do heap e os resultados das consultas por igualdade e por faixa em comparação com o SQLite. A suíte passou com 32 testes. Os testes da manutenção de índices usaram implementações simuladas de B+ e hash. A validação após o merge exercitou os caminhos com B+ e hash reais, incluindo a faixa pela B+ secundária sobre hash após manutenção. Os detalhes estão no [pós-mortem](POST_MORTEM.md).

### Prompt de implementação da Frente 2

> Sua meta é implementar a frente 2. Estime o tempo necessário para conclusão e a cada ciclo retorne a porcentagem de conclusão da meta. As outras frentes não são sua responsabilidade, utilize os arquivos .md do projeto como guia, especificamente AGENTS.MD.

### Motivação e aplicação

A Frente 2 precisava construir a B+ primária e secundária sobre a infraestrutura existente. O prompt orientou a implementação do armazenamento, da manutenção e dos cursores, com atualizações por ciclo e testes dos contratos com a camada de registros. A validação usou o heap e a B+ primária reais e exercitou o ponto de integração com o hash por meio do contrato de busca por RID. O [pós-mortem](POST_MORTEM.md#frente-2--árvore-b-primária-e-secundária) registra o formato físico e a correção identificada no teste de estresse do buffer.

### Prompt de implementação da Frente 3

> Sua meta é implementar a frente 3. Estime o tempo necessário para conclusão e a cada ciclo retorne a porcentagem de conclusão da meta. As outras frentes não são sua responsabilidade, utilize os arquivos .md do projeto como guia, especificamente AGENTS.MD.

### Motivação e aplicação

A Frente 3 precisava entregar o hash externo sobre os gerentes de arquivo e de buffer existentes. O prompt delimitou o trabalho às organizações primárias UNIQUE e NOT UNIQUE e ao índice secundário UNIQUE sobre heap. A validação usou colisões controladas, reabertura com buffer novo, integração com a manutenção de índices e conferência de resultados com SQLite. O [pós-mortem](POST_MORTEM.md) registra o formato, a revisão do tratamento de overflow e os resultados dos testes.

### Prompt de implementação da Frente 4

> Sua meta é implementar a frente 4. Estime o tempo necessário para conclusão e a cada ciclo retorne a porcentagem de conclusão da meta. As outras frentes não são sua responsabilidade, utilize os arquivos .md do projeto como guia, especificamente AGENTS.MD.

### Motivação e aplicação

O prompt delimitou a entrega às seleções e à junção por blocos. A seleção consome o cursor escolhido pelo executor. A junção usa o tamanho físico informado pelos caminhos para escolher a relação externa e reserva frames WORK para o lote. Os testes com heap e SQLite verificam a fronteira de 18 para 19 blocos, as duas ordens de entrada e as faixas de 1% e 50%. O [pós-mortem](POST_MORTEM.md) registra a interface e os resultados.

### Prompt de implementação da Frente 5

> Sua meta é implementar a frente 5. Estime o tempo necessário para conclusão e a cada ciclo retorne a porcentagem de conclusão da meta. As outras frentes não são sua responsabilidade, utilize os arquivos .md do projeto como guia, especificamente AGENTS.MD.

### Motivação e aplicação

A Frente 5 implementou sort-merge e partition-hash com os caminhos de acesso do grupo e páginas temporárias no buffer WORK. A revisão comparou o multiconjunto do natural join com o SQLite, mediu o pico de frames e reproduziu uma falha de realocação quando o buffer ficava cheio. O [pós-mortem](POST_MORTEM.md#frente-5--sort-merge-e-partition-hash) registra a correção e o contrato de métricas para a bancada.

### Prompt de implementação da Frente 6

> Sua meta é implementar a frente 6. Estime o tempo necessário para conclusão e a cada ciclo retorne a porcentagem de conclusão da meta. As outras frentes não são sua responsabilidade, utilize os arquivos .md do projeto como guia, especificamente AGENTS.MD.

### Motivação e aplicação

A Frente 6 precisava reproduzir as cargas acadêmicas, escolher caminhos físicos para os operadores e conferir as respostas completas com SQLite. O prompt delimitou a implementação à bancada e solicitou atualizações de progresso por ciclo. O commit `fbc53af` preserva a geração inicial para comparação com a revisão.

Os primeiros experimentos mostraram que a cardinalidade proposta para o detalhe pequeno ocupava 26 blocos. A revisão separou a massa amostral de seleção da massa de junção pequena, manteve a classificação pela ocupação medida e voltou a executar a consulta. Os detalhes e o procedimento de reprodução constam do [pós-mortem](POST_MORTEM.md) e da [documentação da bancada](BANCADA_EXPERIMENTAL.md).

## Evidências de revisão

Os diagnósticos, refatorações e testes de cada frente estão no [pós-mortem](POST_MORTEM.md). O [guia de integração](AGENTS.MD) registra o estado da validação conjunta e os itens de entrega ainda pendentes. Os resultados citados em cada prompt correspondem à revisão daquela frente.

### Paulo César Vaz — validação do clustering da integração

> Sua meta é fechar o item 2

O item 2 solicitava demonstrar o agrupamento físico exigido no §4.2. A IA ajustou a escolha do campo primário nas variantes clustering, preservou o arranjo anterior como controle e implementou o experimento com RIDs, contadores por arquivo e comparação com SQLite. O método e os resultados estão na seção de clustering da [bancada experimental](BANCADA_EXPERIMENTAL.md).

### Paulo César Vaz — execução da matriz

> Ok, agora o item 1

O item 1 solicitava executar a matriz de avaliação após a revisão de clustering. O executor mede cada caso com LRU e MRU, salva lotes retomáveis e reúne as medições brutas, seus resumos e a identificação da revisão executada. O procedimento de reprodução está na [documentação da bancada](BANCADA_EXPERIMENTAL.md).
