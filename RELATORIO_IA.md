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
