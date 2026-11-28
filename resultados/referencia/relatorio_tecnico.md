# Resultados experimentais da Frente 6

A unidade de custo é uma transferência de bloco de 4.096 bytes. Cada linha agrega as repetições de uma combinação de cenário, semente, política, cache e manutenção.

| Caso | Média física | Estimativa | Diferença | Seeks médios | CV | Validação |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1 · equal · scan/heap · LRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 2 · equal · scan/heap · MRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 3 · between · scan/heap · < · 1% · LRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 4 · between · scan/heap · < · 1% · MRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 5 · between · scan/heap · <= · 1% · LRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 6 · between · scan/heap · <= · 1% · MRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 7 · between · scan/heap · > · 1% · LRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 8 · between · scan/heap · > · 1% · MRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 9 · between · scan/heap · >= · 1% · LRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 10 · between · scan/heap · >= · 1% · MRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 11 · between · scan/heap · < · 50% · LRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 12 · between · scan/heap · < · 50% · MRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 13 · between · scan/heap · <= · 50% · LRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 14 · between · scan/heap · <= · 50% · MRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 15 · between · scan/heap · > · 50% · LRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 16 · between · scan/heap · > · 50% · MRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 17 · between · scan/heap · >= · 50% · LRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 18 · between · scan/heap · >= · 50% · MRU/cold | 1289.00 | 1289.00 | +0.00 | 1.00 | 0.00% | estável |
| 19 · equal · primary/hash · LRU/cold | 3.00 | 1.11 | +1.89 | 2.00 | 0.00% | estável |
| 20 · equal · primary/hash · MRU/cold | 3.00 | 1.11 | +1.89 | 2.00 | 0.00% | estável |
| 21 · equal · primary/bplus · LRU/cold | 3.00 | 3.00 | +0.00 | 3.00 | 0.00% | estável |
| 22 · equal · primary/bplus · MRU/cold | 3.00 | 3.00 | +0.00 | 3.00 | 0.00% | estável |
| 23 · between · primary/bplus · < · 1% · LRU/cold | 15.00 | 16.00 | -1.00 | 3.00 | 0.00% | estável |
| 24 · between · primary/bplus · < · 1% · MRU/cold | 15.00 | 16.00 | -1.00 | 3.00 | 0.00% | estável |
| 25 · between · primary/bplus · <= · 1% · LRU/cold | 15.00 | 16.00 | -1.00 | 3.00 | 0.00% | estável |
| 26 · between · primary/bplus · <= · 1% · MRU/cold | 15.00 | 16.00 | -1.00 | 3.00 | 0.00% | estável |
| 27 · between · primary/bplus · > · 1% · LRU/cold | 16.00 | 16.00 | +0.00 | 3.00 | 0.00% | estável |
| 28 · between · primary/bplus · > · 1% · MRU/cold | 16.00 | 16.00 | +0.00 | 3.00 | 0.00% | estável |
| 29 · between · primary/bplus · >= · 1% · LRU/cold | 16.00 | 16.00 | +0.00 | 3.00 | 0.00% | estável |
| 30 · between · primary/bplus · >= · 1% · MRU/cold | 16.00 | 16.00 | +0.00 | 3.00 | 0.00% | estável |
| 31 · between · primary/hash · < · 1% · LRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 32 · between · primary/hash · < · 1% · MRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 33 · between · primary/hash · <= · 1% · LRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 34 · between · primary/hash · <= · 1% · MRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 35 · between · primary/hash · > · 1% · LRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 36 · between · primary/hash · > · 1% · MRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 37 · between · primary/hash · >= · 1% · LRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 38 · between · primary/hash · >= · 1% · MRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 39 · between · primary/bplus · < · 50% · LRU/cold | 651.00 | 653.00 | -2.00 | 4.00 | 0.00% | estável |
| 40 · between · primary/bplus · < · 50% · MRU/cold | 651.00 | 653.00 | -2.00 | 4.00 | 0.00% | estável |
| 41 · between · primary/bplus · <= · 50% · LRU/cold | 651.00 | 653.00 | -2.00 | 4.00 | 0.00% | estável |
| 42 · between · primary/bplus · <= · 50% · MRU/cold | 651.00 | 653.00 | -2.00 | 4.00 | 0.00% | estável |
| 43 · between · primary/bplus · > · 50% · LRU/cold | 653.00 | 653.00 | +0.00 | 3.00 | 0.00% | estável |
| 44 · between · primary/bplus · > · 50% · MRU/cold | 653.00 | 653.00 | +0.00 | 3.00 | 0.00% | estável |
| 45 · between · primary/bplus · >= · 50% · LRU/cold | 653.00 | 653.00 | +0.00 | 3.00 | 0.00% | estável |
| 46 · between · primary/bplus · >= · 50% · MRU/cold | 653.00 | 653.00 | +0.00 | 3.00 | 0.00% | estável |
| 47 · between · primary/hash · < · 50% · LRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 48 · between · primary/hash · < · 50% · MRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 49 · between · primary/hash · <= · 50% · LRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 50 · between · primary/hash · <= · 50% · MRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 51 · between · primary/hash · > · 50% · LRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 52 · between · primary/hash · > · 50% · MRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 53 · between · primary/hash · >= · 50% · LRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 54 · between · primary/hash · >= · 50% · MRU/cold | 2907.00 | 2905.00 | +2.00 | 1317.00 | 0.00% | estável |
| 55 · equal · secondary/heap · LRU/cold | 3.00 | 2.00 | +1.00 | 3.00 | 0.00% | estável |
| 56 · equal · secondary/heap · MRU/cold | 3.00 | 2.00 | +1.00 | 3.00 | 0.00% | estável |
| 57 · between · secondary/heap · < · 1% · LRU/cold | 249.00 | 253.00 | -4.00 | 240.00 | 0.00% | estável |
| 58 · between · secondary/heap · < · 1% · MRU/cold | 249.00 | 253.00 | -4.00 | 240.00 | 0.00% | estável |
| 59 · between · secondary/heap · <= · 1% · LRU/cold | 249.00 | 253.00 | -4.00 | 240.00 | 0.00% | estável |
| 60 · between · secondary/heap · <= · 1% · MRU/cold | 249.00 | 253.00 | -4.00 | 240.00 | 0.00% | estável |
| 61 · between · secondary/heap · > · 1% · LRU/cold | 252.00 | 253.00 | -1.00 | 245.00 | 0.00% | estável |
| 62 · between · secondary/heap · > · 1% · MRU/cold | 252.00 | 253.00 | -1.00 | 245.00 | 0.00% | estável |
| 63 · between · secondary/heap · >= · 1% · LRU/cold | 252.00 | 253.00 | -1.00 | 245.00 | 0.00% | estável |
| 64 · between · secondary/heap · >= · 1% · MRU/cold | 252.00 | 253.00 | -1.00 | 245.00 | 0.00% | estável |
| 65 · between · secondary/bplus · < · 1% · LRU/cold | 16.00 | 253.00 | -237.00 | 4.00 | 0.00% | estável |
| 66 · between · secondary/bplus · < · 1% · MRU/cold | 16.00 | 253.00 | -237.00 | 4.00 | 0.00% | estável |
| 67 · between · secondary/bplus · <= · 1% · LRU/cold | 16.00 | 253.00 | -237.00 | 4.00 | 0.00% | estável |
| 68 · between · secondary/bplus · <= · 1% · MRU/cold | 16.00 | 253.00 | -237.00 | 4.00 | 0.00% | estável |
| 69 · between · secondary/bplus · > · 1% · LRU/cold | 17.00 | 253.00 | -236.00 | 4.00 | 0.00% | estável |
| 70 · between · secondary/bplus · > · 1% · MRU/cold | 17.00 | 253.00 | -236.00 | 4.00 | 0.00% | estável |
| 71 · between · secondary/bplus · >= · 1% · LRU/cold | 17.00 | 253.00 | -236.00 | 4.00 | 0.00% | estável |
| 72 · between · secondary/bplus · >= · 1% · MRU/cold | 17.00 | 253.00 | -236.00 | 4.00 | 0.00% | estável |
| 73 · between · secondary/hash · < · 1% · LRU/cold | 14.00 | 253.00 | -239.00 | 3.00 | 0.00% | estável |
| 74 · between · secondary/hash · < · 1% · MRU/cold | 14.00 | 253.00 | -239.00 | 3.00 | 0.00% | estável |
| 75 · between · secondary/hash · <= · 1% · LRU/cold | 14.00 | 253.00 | -239.00 | 3.00 | 0.00% | estável |
| 76 · between · secondary/hash · <= · 1% · MRU/cold | 14.00 | 253.00 | -239.00 | 3.00 | 0.00% | estável |
| 77 · between · secondary/hash · > · 1% · LRU/cold | 15.00 | 253.00 | -238.00 | 4.00 | 0.00% | estável |
| 78 · between · secondary/hash · > · 1% · MRU/cold | 15.00 | 253.00 | -238.00 | 4.00 | 0.00% | estável |
| 79 · between · secondary/hash · >= · 1% · LRU/cold | 15.00 | 253.00 | -238.00 | 4.00 | 0.00% | estável |
| 80 · between · secondary/hash · >= · 1% · MRU/cold | 15.00 | 253.00 | -238.00 | 4.00 | 0.00% | estável |
| 81 · between · secondary/heap · < · 50% · LRU/cold | 12446.00 | 12527.00 | -81.00 | 11968.00 | 0.00% | estável |
| 82 · between · secondary/heap · < · 50% · MRU/cold | 11990.00 | 12527.00 | -537.00 | 11547.00 | 0.00% | estável |
| 83 · between · secondary/heap · <= · 50% · LRU/cold | 12446.00 | 12527.00 | -81.00 | 11968.00 | 0.00% | estável |
| 84 · between · secondary/heap · <= · 50% · MRU/cold | 11990.00 | 12527.00 | -537.00 | 11547.00 | 0.00% | estável |
| 85 · between · secondary/heap · > · 50% · LRU/cold | 12461.00 | 12527.00 | -66.00 | 11995.00 | 0.00% | estável |
| 86 · between · secondary/heap · > · 50% · MRU/cold | 12022.00 | 12527.00 | -505.00 | 11579.00 | 0.00% | estável |
| 87 · between · secondary/heap · >= · 50% · LRU/cold | 12460.00 | 12527.00 | -67.00 | 11995.00 | 0.00% | estável |
| 88 · between · secondary/heap · >= · 50% · MRU/cold | 12021.00 | 12527.00 | -506.00 | 11579.00 | 0.00% | estável |
| 89 · between · secondary/bplus · < · 50% · LRU/cold | 677.00 | 12527.00 | -11850.00 | 54.00 | 0.00% | estável |
| 90 · between · secondary/bplus · < · 50% · MRU/cold | 698.00 | 12527.00 | -11829.00 | 54.00 | 0.00% | estável |
| 91 · between · secondary/bplus · <= · 50% · LRU/cold | 677.00 | 12527.00 | -11850.00 | 54.00 | 0.00% | estável |
| 92 · between · secondary/bplus · <= · 50% · MRU/cold | 698.00 | 12527.00 | -11829.00 | 54.00 | 0.00% | estável |
| 93 · between · secondary/bplus · > · 50% · LRU/cold | 679.00 | 12527.00 | -11848.00 | 52.00 | 0.00% | estável |
| 94 · between · secondary/bplus · > · 50% · MRU/cold | 702.00 | 12527.00 | -11825.00 | 52.00 | 0.00% | estável |
| 95 · between · secondary/bplus · >= · 50% · LRU/cold | 678.00 | 12527.00 | -11849.00 | 52.00 | 0.00% | estável |
| 96 · between · secondary/bplus · >= · 50% · MRU/cold | 701.00 | 12527.00 | -11826.00 | 52.00 | 0.00% | estável |
| 97 · between · secondary/hash · < · 50% · LRU/cold | 680.00 | 12527.00 | -11847.00 | 126.00 | 0.00% | estável |
| 98 · between · secondary/hash · < · 50% · MRU/cold | 680.00 | 12527.00 | -11847.00 | 126.00 | 0.00% | estável |
| 99 · between · secondary/hash · <= · 50% · LRU/cold | 680.00 | 12527.00 | -11847.00 | 126.00 | 0.00% | estável |
| 100 · between · secondary/hash · <= · 50% · MRU/cold | 680.00 | 12527.00 | -11847.00 | 126.00 | 0.00% | estável |
| 101 · between · secondary/hash · > · 50% · LRU/cold | 687.00 | 12527.00 | -11840.00 | 126.00 | 0.00% | estável |
| 102 · between · secondary/hash · > · 50% · MRU/cold | 687.00 | 12527.00 | -11840.00 | 126.00 | 0.00% | estável |
| 103 · between · secondary/hash · >= · 50% · LRU/cold | 686.00 | 12527.00 | -11841.00 | 126.00 | 0.00% | estável |
| 104 · between · secondary/hash · >= · 50% · MRU/cold | 686.00 | 12527.00 | -11841.00 | 126.00 | 0.00% | estável |
| 105 · block_nested_loop · scan/scan · small/small · LRU/cold | 21.00 | 21.00 | +0.00 | 2.00 | 0.00% | estável |
| 106 · block_nested_loop · scan/scan · small/small · MRU/cold | 21.00 | 21.00 | +0.00 | 2.00 | 0.00% | estável |
| 107 · block_nested_loop · scan/scan · small/large · LRU/cold | 1295.00 | 1295.00 | +0.00 | 2.00 | 0.00% | estável |
| 108 · block_nested_loop · scan/scan · small/large · MRU/cold | 1295.00 | 1295.00 | +0.00 | 2.00 | 0.00% | estável |
| 109 · block_nested_loop · scan/scan · large/large · LRU/cold | 16980.00 | 16980.00 | +0.00 | 26.00 | 0.00% | estável |
| 110 · block_nested_loop · scan/scan · large/large · MRU/cold | 16596.00 | 16980.00 | -384.00 | 26.00 | 0.00% | estável |
| 111 · block_nested_loop · primary/scan · small/small · LRU/cold | 22.00 | 21.00 | +1.00 | 3.00 | 0.00% | estável |
| 112 · block_nested_loop · primary/scan · small/small · MRU/cold | 22.00 | 21.00 | +1.00 | 3.00 | 0.00% | estável |
| 113 · block_nested_loop · primary/scan · small/large · LRU/cold | 1296.00 | 1295.00 | +1.00 | 3.00 | 0.00% | estável |
| 114 · block_nested_loop · primary/scan · small/large · MRU/cold | 1296.00 | 1295.00 | +1.00 | 3.00 | 0.00% | estável |
| 115 · block_nested_loop · primary/scan · large/large · LRU/cold | 16983.00 | 16982.00 | +1.00 | 27.00 | 0.00% | estável |
| 116 · block_nested_loop · primary/scan · large/large · MRU/cold | 16383.00 | 16982.00 | -599.00 | 27.00 | 0.00% | estável |
| 117 · block_nested_loop · primary/primary · small/small · LRU/cold | 23.00 | 21.00 | +2.00 | 4.00 | 0.00% | estável |
| 118 · block_nested_loop · primary/primary · small/small · MRU/cold | 23.00 | 21.00 | +2.00 | 4.00 | 0.00% | estável |
| 119 · block_nested_loop · primary/primary · small/large · LRU/cold | 1308.00 | 1306.00 | +2.00 | 6.00 | 0.00% | estável |
| 120 · block_nested_loop · primary/primary · small/large · MRU/cold | 1308.00 | 1306.00 | +2.00 | 6.00 | 0.00% | estável |
| 121 · block_nested_loop · primary/primary · large/large · LRU/cold | 17114.00 | 17112.00 | +2.00 | 28.00 | 0.00% | estável |
| 122 · block_nested_loop · primary/primary · large/large · MRU/cold | 17104.00 | 17112.00 | -8.00 | 28.00 | 0.00% | estável |
| 123 · block_nested_loop · primary/secondary · small/small · LRU/cold | 23.00 | 21.00 | +2.00 | 17.00 | 0.00% | estável |
| 124 · block_nested_loop · primary/secondary · small/small · MRU/cold | 23.00 | 21.00 | +2.00 | 17.00 | 0.00% | estável |
| 125 · block_nested_loop · primary/secondary · small/large · LRU/cold | 22882.00 | 1295.00 | +21587.00 | 18841.00 | 0.00% | estável |
| 126 · block_nested_loop · primary/secondary · small/large · MRU/cold | 22057.00 | 1295.00 | +20762.00 | 18276.00 | 0.00% | estável |
| 127 · block_nested_loop · primary/secondary · large/large · LRU/cold | 313722.00 | 16982.00 | +296740.00 | 312353.00 | 0.00% | estável |
| 128 · block_nested_loop · primary/secondary · large/large · MRU/cold | 312976.00 | 16982.00 | +295994.00 | 311565.00 | 0.00% | estável |
| 129 · block_nested_loop · secondary/secondary · small/small · LRU/cold | 23.00 | 21.00 | +2.00 | 17.00 | 0.00% | estável |
| 130 · block_nested_loop · secondary/secondary · small/small · MRU/cold | 23.00 | 21.00 | +2.00 | 17.00 | 0.00% | estável |
| 131 · block_nested_loop · secondary/secondary · small/large · LRU/cold | 22882.00 | 1295.00 | +21587.00 | 18841.00 | 0.00% | estável |
| 132 · block_nested_loop · secondary/secondary · small/large · MRU/cold | 22136.00 | 1295.00 | +20841.00 | 18332.00 | 0.00% | estável |
| 133 · block_nested_loop · secondary/secondary · large/large · LRU/cold | 458464.00 | 16980.00 | +441484.00 | 456582.00 | 0.00% | estável |
| 134 · block_nested_loop · secondary/secondary · large/large · MRU/cold | 462527.00 | 16980.00 | +445547.00 | 460510.00 | 0.00% | estável |
| 135 · sort_merge · scan/scan · small/small · LRU/cold | 128.00 | 63.00 | +65.00 | 68.00 | 0.00% | estável |
| 136 · sort_merge · scan/scan · small/small · MRU/cold | 128.00 | 63.00 | +65.00 | 53.00 | 0.00% | estável |
| 137 · sort_merge · scan/scan · small/large · LRU/cold | 21289.00 | 3885.00 | +17404.00 | 14079.00 | 0.00% | estável |
| 138 · sort_merge · scan/scan · small/large · MRU/cold | 21275.00 | 3885.00 | +17390.00 | 12593.00 | 0.00% | estável |
| 139 · sort_merge · scan/scan · large/large · LRU/cold | 23784.00 | 4536.00 | +19248.00 | 15973.00 | 0.00% | estável |
| 140 · sort_merge · scan/scan · large/large · MRU/cold | 23763.00 | 4536.00 | +19227.00 | 14278.00 | 0.00% | estável |
| 141 · sort_merge · primary/scan · small/small · LRU/cold | 101.00 | 63.00 | +38.00 | 56.00 | 0.00% | estável |
| 142 · sort_merge · primary/scan · small/small · MRU/cold | 101.00 | 63.00 | +38.00 | 47.00 | 0.00% | estável |
| 143 · sort_merge · primary/scan · small/large · LRU/cold | 21261.00 | 3885.00 | +17376.00 | 14067.00 | 0.00% | estável |
| 144 · sort_merge · primary/scan · small/large · MRU/cold | 21248.00 | 3885.00 | +17363.00 | 12581.00 | 0.00% | estável |
| 145 · sort_merge · primary/scan · large/large · LRU/cold | 21453.00 | 4542.00 | +16911.00 | 14363.00 | 0.00% | estável |
| 146 · sort_merge · primary/scan · large/large · MRU/cold | 21438.00 | 4542.00 | +16896.00 | 12877.00 | 0.00% | estável |
| 147 · sort_merge · primary/primary · small/small · LRU/cold | 23.00 | 63.00 | -40.00 | 12.00 | 0.00% | estável |
| 148 · sort_merge · primary/primary · small/small · MRU/cold | 23.00 | 63.00 | -40.00 | 12.00 | 0.00% | estável |
| 149 · sort_merge · primary/primary · small/large · LRU/cold | 1308.00 | 3918.00 | -2610.00 | 14.00 | 0.00% | estável |
| 150 · sort_merge · primary/primary · small/large · MRU/cold | 1308.00 | 3918.00 | -2610.00 | 14.00 | 0.00% | estável |
| 151 · sort_merge · primary/primary · large/large · LRU/cold | 1526.00 | 4572.00 | -3046.00 | 452.00 | 0.00% | estável |
| 152 · sort_merge · primary/primary · large/large · MRU/cold | 1526.00 | 4572.00 | -3046.00 | 452.00 | 0.00% | estável |
| 153 · sort_merge · primary/secondary · small/small · LRU/cold | 23.00 | 63.00 | -40.00 | 20.00 | 0.00% | estável |
| 154 · sort_merge · primary/secondary · small/small · MRU/cold | 23.00 | 63.00 | -40.00 | 20.00 | 0.00% | estável |
| 155 · sort_merge · primary/secondary · small/large · LRU/cold | 22882.00 | 3885.00 | +18997.00 | 18846.00 | 0.00% | estável |
| 156 · sort_merge · primary/secondary · small/large · MRU/cold | 22057.00 | 3885.00 | +18172.00 | 18281.00 | 0.00% | estável |
| 157 · sort_merge · primary/secondary · large/large · LRU/cold | 24342.00 | 4542.00 | +19800.00 | 24253.00 | 0.00% | estável |
| 158 · sort_merge · primary/secondary · large/large · MRU/cold | 24316.00 | 4542.00 | +19774.00 | 24226.00 | 0.00% | estável |
| 159 · sort_merge · secondary/secondary · small/small · LRU/cold | 23.00 | 63.00 | -40.00 | 20.00 | 0.00% | estável |
| 160 · sort_merge · secondary/secondary · small/small · MRU/cold | 23.00 | 63.00 | -40.00 | 20.00 | 0.00% | estável |
| 161 · sort_merge · secondary/secondary · small/large · LRU/cold | 22886.00 | 3885.00 | +19001.00 | 18847.00 | 0.00% | estável |
| 162 · sort_merge · secondary/secondary · small/large · MRU/cold | 22084.00 | 3885.00 | +18199.00 | 18306.00 | 0.00% | estável |
| 163 · sort_merge · secondary/secondary · large/large · LRU/cold | 24657.00 | 4536.00 | +20121.00 | 24401.00 | 0.00% | estável |
| 164 · sort_merge · secondary/secondary · large/large · MRU/cold | 24715.00 | 4536.00 | +20179.00 | 24412.00 | 0.00% | estável |
| 165 · partition_hash · scan/scan · small/small · LRU/cold | 332.00 | 63.00 | +269.00 | 222.00 | 0.00% | estável |
| 166 · partition_hash · scan/scan · small/small · MRU/cold | 333.00 | 63.00 | +270.00 | 213.00 | 0.00% | estável |
| 167 · partition_hash · scan/scan · small/large · LRU/cold | 8032.00 | 3885.00 | +4147.00 | 6205.00 | 0.00% | estável |
| 168 · partition_hash · scan/scan · small/large · MRU/cold | 8032.00 | 3885.00 | +4147.00 | 4897.00 | 0.00% | estável |
| 169 · partition_hash · scan/scan · large/large · LRU/cold | 9325.00 | 4536.00 | +4789.00 | 7207.00 | 0.00% | estável |
| 170 · partition_hash · scan/scan · large/large · MRU/cold | 9326.00 | 4536.00 | +4790.00 | 5671.00 | 0.00% | estável |
| 171 · partition_hash · primary/scan · small/small · LRU/cold | 333.00 | 63.00 | +270.00 | 223.00 | 0.00% | estável |
| 172 · partition_hash · primary/scan · small/small · MRU/cold | 334.00 | 63.00 | +271.00 | 214.00 | 0.00% | estável |
| 173 · partition_hash · primary/scan · small/large · LRU/cold | 8033.00 | 3885.00 | +4148.00 | 6206.00 | 0.00% | estável |
| 174 · partition_hash · primary/scan · small/large · MRU/cold | 8033.00 | 3885.00 | +4148.00 | 4898.00 | 0.00% | estável |
| 175 · partition_hash · primary/scan · large/large · LRU/cold | 9328.00 | 4542.00 | +4786.00 | 7210.00 | 0.00% | estável |
| 176 · partition_hash · primary/scan · large/large · MRU/cold | 9329.00 | 4542.00 | +4787.00 | 5674.00 | 0.00% | estável |
| 177 · partition_hash · primary/primary · small/small · LRU/cold | 334.00 | 63.00 | +271.00 | 229.00 | 0.00% | estável |
| 178 · partition_hash · primary/primary · small/small · MRU/cold | 335.00 | 63.00 | +272.00 | 220.00 | 0.00% | estável |
| 179 · partition_hash · primary/primary · small/large · LRU/cold | 8040.00 | 3918.00 | +4122.00 | 6645.00 | 0.00% | estável |
| 180 · partition_hash · primary/primary · small/large · MRU/cold | 8040.00 | 3918.00 | +4122.00 | 5331.00 | 0.00% | estável |
| 181 · partition_hash · primary/primary · large/large · LRU/cold | 9339.00 | 4572.00 | +4767.00 | 7266.00 | 0.00% | estável |
| 182 · partition_hash · primary/primary · large/large · MRU/cold | 9340.00 | 4572.00 | +4768.00 | 5726.00 | 0.00% | estável |
| 183 · partition_hash · primary/secondary · small/small · LRU/cold | 334.00 | 63.00 | +271.00 | 230.00 | 0.00% | estável |
| 184 · partition_hash · primary/secondary · small/small · MRU/cold | 335.00 | 63.00 | +272.00 | 221.00 | 0.00% | estável |
| 185 · partition_hash · primary/secondary · small/large · LRU/cold | 29614.00 | 3885.00 | +25729.00 | 24438.00 | 0.00% | estável |
| 186 · partition_hash · primary/secondary · small/large · MRU/cold | 28789.00 | 3885.00 | +24904.00 | 22539.00 | 0.00% | estável |
| 187 · partition_hash · primary/secondary · large/large · LRU/cold | 32155.00 | 4542.00 | +27613.00 | 30383.00 | 0.00% | estável |
| 188 · partition_hash · primary/secondary · large/large · MRU/cold | 32130.00 | 4542.00 | +27588.00 | 28815.00 | 0.00% | estável |
| 189 · partition_hash · secondary/secondary · small/small · LRU/cold | 334.00 | 63.00 | +271.00 | 230.00 | 0.00% | estável |
| 190 · partition_hash · secondary/secondary · small/small · MRU/cold | 335.00 | 63.00 | +272.00 | 221.00 | 0.00% | estável |
| 191 · partition_hash · secondary/secondary · small/large · LRU/cold | 29614.00 | 3885.00 | +25729.00 | 24438.00 | 0.00% | estável |
| 192 · partition_hash · secondary/secondary · small/large · MRU/cold | 28868.00 | 3885.00 | +24983.00 | 22598.00 | 0.00% | estável |
| 193 · partition_hash · secondary/secondary · large/large · LRU/cold | 32186.00 | 4536.00 | +27650.00 | 30415.00 | 0.00% | estável |
| 194 · partition_hash · secondary/secondary · large/large · MRU/cold | 33149.00 | 4536.00 | +28613.00 | 29786.00 | 0.00% | estável |

## Comparação LRU e MRU

| Caso LRU | Caso MRU | MRU − LRU em blocos |
| ---: | ---: | ---: |
| 1 | 2 | +0.00 |
| 3 | 4 | +0.00 |
| 5 | 6 | +0.00 |
| 7 | 8 | +0.00 |
| 9 | 10 | +0.00 |
| 11 | 12 | +0.00 |
| 13 | 14 | +0.00 |
| 15 | 16 | +0.00 |
| 17 | 18 | +0.00 |
| 19 | 20 | +0.00 |
| 21 | 22 | +0.00 |
| 23 | 24 | +0.00 |
| 25 | 26 | +0.00 |
| 27 | 28 | +0.00 |
| 29 | 30 | +0.00 |
| 31 | 32 | +0.00 |
| 33 | 34 | +0.00 |
| 35 | 36 | +0.00 |
| 37 | 38 | +0.00 |
| 39 | 40 | +0.00 |
| 41 | 42 | +0.00 |
| 43 | 44 | +0.00 |
| 45 | 46 | +0.00 |
| 47 | 48 | +0.00 |
| 49 | 50 | +0.00 |
| 51 | 52 | +0.00 |
| 53 | 54 | +0.00 |
| 55 | 56 | +0.00 |
| 57 | 58 | +0.00 |
| 59 | 60 | +0.00 |
| 61 | 62 | +0.00 |
| 63 | 64 | +0.00 |
| 65 | 66 | +0.00 |
| 67 | 68 | +0.00 |
| 69 | 70 | +0.00 |
| 71 | 72 | +0.00 |
| 73 | 74 | +0.00 |
| 75 | 76 | +0.00 |
| 77 | 78 | +0.00 |
| 79 | 80 | +0.00 |
| 81 | 82 | -456.00 |
| 83 | 84 | -456.00 |
| 85 | 86 | -439.00 |
| 87 | 88 | -439.00 |
| 89 | 90 | +21.00 |
| 91 | 92 | +21.00 |
| 93 | 94 | +23.00 |
| 95 | 96 | +23.00 |
| 97 | 98 | +0.00 |
| 99 | 100 | +0.00 |
| 101 | 102 | +0.00 |
| 103 | 104 | +0.00 |
| 105 | 106 | +0.00 |
| 107 | 108 | +0.00 |
| 109 | 110 | -384.00 |
| 111 | 112 | +0.00 |
| 113 | 114 | +0.00 |
| 115 | 116 | -600.00 |
| 117 | 118 | +0.00 |
| 119 | 120 | +0.00 |
| 121 | 122 | -10.00 |
| 123 | 124 | +0.00 |
| 125 | 126 | -825.00 |
| 127 | 128 | -746.00 |
| 129 | 130 | +0.00 |
| 131 | 132 | -746.00 |
| 133 | 134 | +4063.00 |
| 135 | 136 | +0.00 |
| 137 | 138 | -14.00 |
| 139 | 140 | -21.00 |
| 141 | 142 | +0.00 |
| 143 | 144 | -13.00 |
| 145 | 146 | -15.00 |
| 147 | 148 | +0.00 |
| 149 | 150 | +0.00 |
| 151 | 152 | +0.00 |
| 153 | 154 | +0.00 |
| 155 | 156 | -825.00 |
| 157 | 158 | -26.00 |
| 159 | 160 | +0.00 |
| 161 | 162 | -802.00 |
| 163 | 164 | +58.00 |
| 165 | 166 | +1.00 |
| 167 | 168 | +0.00 |
| 169 | 170 | +1.00 |
| 171 | 172 | +1.00 |
| 173 | 174 | +0.00 |
| 175 | 176 | +1.00 |
| 177 | 178 | +1.00 |
| 179 | 180 | +0.00 |
| 181 | 182 | +1.00 |
| 183 | 184 | +1.00 |
| 185 | 186 | -825.00 |
| 187 | 188 | -25.00 |
| 189 | 190 | +1.00 |
| 191 | 192 | -746.00 |
| 193 | 194 | +963.00 |

## Interpretação

- O cache quente parte de uma execução de aquecimento. O CSV informa o número de páginas residentes e os acertos observados em cada repetição.
- Igualdade por hash usa o overflow médio estrutural. O encadeamento consultado pode ter comprimento diferente. Faixa em hash primário percorre os baldes.
- A estimativa da B+ secundária usa folhas proporcionais à seletividade e uma leitura por RID. RIDs da mesma página e páginas já residentes podem reduzir as transferências.
- O custo do BNLJ pressupõe lotes físicos de até 18 páginas. Cursores secundários podem revisitar a mesma página de dados em mais de um lote para preservar a ordem. Os contadores de varreduras internas ficam no CSV.
- Sort-merge e partition-hash usam os modelos do plano. Ordem da entrada, materialização, novos passes e partições grandes alteram o I/O observado. As métricas WORK e as gravações ajudam a interpretar a diferença.
