"""Consolidação do protocolo experimental e gráfico vetorial."""
import json
from collections import defaultdict
from html import escape
from pathlib import Path
from statistics import mean, pstdev


def summarize(measurements):
    groups = defaultdict(list)
    for row in measurements:
        key = tuple(row[name] for name in ("case", "seed", "profile", "policy", "cache", "maintenance"))
        groups[key].append(row)

    for number, (key, rows) in enumerate(groups.items(), 1):
        costs = [row["total_blocks_transferred"] for row in rows]
        average = mean(costs)
        cv = pstdev(costs) / average if average else None
        estimated = mean(row["estimated_blocks"] for row in rows)
        case, seed, profile, policy, cache, maintenance = key
        repetitions = {row["repetition"] for row in rows}
        if len(repetitions) < 3 or len(repetitions) != len(rows):
            status = "repetições insuficientes ou duplicadas"
        elif not all(row["sqlite_validated"] for row in rows):
            status = "validação SQLite pendente"
        elif cv is None:
            status = "zero constante; CV indefinido"
        elif cv < 0.05:
            status = "estável"
        else:
            status = "CV ≥ 5%"
        yield {
            "id": number, "case": case, "seed": seed, "profile": profile,
            "policy": policy, "cache": cache, "maintenance": maintenance,
            "repetitions": len(rows), "mean_blocks": average, "estimated_blocks": estimated,
            "difference": average - estimated, "cv": cv, "status": status,
            "mean_seeks": mean(row["total_seeks"] for row in rows),
            "mean_reads": mean(row["total_reads"] for row in rows),
            "mean_writes": mean(row["total_writes"] for row in rows),
            "paths": rows[0]["paths"], "model": rows[0]["estimate_model"],
        }


def _label(row):
    case = json.loads(row["case"])
    if "algorithm" in case:
        description = (f'{case["algorithm"]} · {case["master_access"]}/{case["detail_access"]} · '
                       f'{case["master_size"]}/{case["detail_size"]}')
    else:
        description = f'{case["predicate"]} · {case["access"]}/{case["organization"] or "padrão"}'
        if case["target_fraction"] is not None:
            description += f' · {case["comparison"]} · {case["target_fraction"]:.0%}'
    return f'{row["id"]} · {description} · {row["policy"]}/{row["cache"]}'


def write_chart(rows: list[dict], destination: Path) -> None:
    """Desenhar pares de barras com a mesma escala em todo o gráfico."""
    longest = max((max(row["mean_blocks"], row["estimated_blocks"]) for row in rows), default=0) or 1
    left = 500
    scale = 420 / longest
    height = 88 + 49 * len(rows)
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1020" height="{height}" viewBox="0 0 1020 {height}">',
        '<title>Transferências físicas por cenário</title>',
        '<rect width="100%" height="100%" fill="#fff"/>',
        '<g font-family="sans-serif" font-size="13" fill="#1f2937">',
        '<text x="20" y="25" font-size="18">Transferências físicas por cenário</text>',
        '<text x="20" y="50" fill="#145a86">Medido</text>',
        '<text x="96" y="50" fill="#a05313">Estimado</text>',
    ]
    for position, row in enumerate(rows):
        y = 72 + position * 49
        svg.append(f'<text x="20" y="{y + 16}">{escape(_label(row))}</text>')
        for offset, name, color in ((0, "mean_blocks", "#145a86"), (17, "estimated_blocks", "#a05313")):
            value = row[name]
            width = value * scale
            svg.append(f'<rect x="{left}" y="{y + offset}" width="{width:.2f}" height="12" fill="{color}"/>')
            svg.append(f'<text x="{left + width + 5:.2f}" y="{y + offset + 11}">{value:.2f}</text>')
    svg.append("</g></svg>")
    destination.write_text("\n".join(svg), encoding="utf-8")


def write_markdown(rows: list[dict], failures: list[dict], destination: Path) -> None:
    content = [
        "# Resultados experimentais da Frente 6", "",
        "A unidade de custo é uma transferência de bloco de 4.096 bytes. Cada linha agrega as "
        "repetições de uma combinação de cenário, semente, política, cache e manutenção.", "",
        "| Caso | Média física | Estimativa | Diferença | Seeks médios | CV | Validação |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        cv = "—" if row["cv"] is None else f'{row["cv"]:.2%}'
        content.append(
            f'| {_label(row)} | {row["mean_blocks"]:.2f} | {row["estimated_blocks"]:.2f} | '
            f'{row["difference"]:+.2f} | {row["mean_seeks"]:.2f} | {cv} | {row["status"]} |'
        )
    if not rows:
        content.append("| Nenhuma medição concluída | — | — | — | — | — | — |")
    content.extend(["", "## Comparação LRU e MRU", ""])
    policies = defaultdict(dict)
    for row in rows:
        key = tuple(row[name] for name in ("case", "seed", "profile", "cache", "maintenance"))
        policies[key][row["policy"]] = row
    pairs = [pair for pair in policies.values() if pair.keys() == {"LRU", "MRU"}]
    if pairs:
        content.extend(["| Caso LRU | Caso MRU | MRU − LRU em blocos |", "| ---: | ---: | ---: |"])
        for pair in pairs:
            lru, mru = pair["LRU"], pair["MRU"]
            content.append(f'| {lru["id"]} | {mru["id"]} | {mru["mean_blocks"] - lru["mean_blocks"]:+.2f} |')
    else:
        content.append("Nenhum par medido com as duas políticas nesta execução.")
    content.extend([
        "", "## Interpretação", "",
        "- O cache quente parte de uma execução de aquecimento. O CSV informa o número de páginas residentes "
        "e os acertos observados em cada repetição.",
        "- Igualdade por hash usa o overflow médio estrutural. O encadeamento consultado pode ter comprimento diferente. "
        "Faixa em hash primário percorre os baldes.",
        "- A estimativa da B+ secundária usa folhas proporcionais à seletividade e uma leitura por RID. "
        "RIDs da mesma página e páginas já residentes podem reduzir as transferências.",
        "- O custo do BNLJ pressupõe lotes físicos de até 18 páginas. Cursores secundários podem revisitar a mesma página "
        "de dados em mais de um lote para preservar a ordem. Os contadores de varreduras internas ficam no CSV.",
        "- Sort-merge e partition-hash usam os modelos do plano. Ordem da entrada, materialização, novos passes e "
        "partições grandes alteram o I/O observado. As métricas WORK e as gravações ajudam a interpretar a diferença.",
    ])
    if failures:
        content.extend(["", "## Cenários sem medição", ""])
        content.extend(f'- {row["case"]} · {row["policy"]}/{row["cache"]} · {row["reason"]}' for row in failures)
    destination.write_text("\n".join(content) + "\n", encoding="utf-8")
