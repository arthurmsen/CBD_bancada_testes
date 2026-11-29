"""Script de análise estatística e geração de gráficos e tabelas LaTeX para o Relatório Técnico.

Lê os resultados brutos e resumidos das matrizes experimentais em resultados/:
- resultados/referencia/{medicoes,resumo}.csv
- resultados/clustering/{referencia,amostra}.csv
- resultados/politicas/{medicoes,resumo}.csv
- resultados/cache/{medicoes,resumo}.csv
- resultados/prefetch/resumo.csv

Gera figuras PNG (300 DPI) em relatorio/figuras/ e tabelas .tex em relatorio/tabelas/.
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

# Paleta alinhada à identidade visual do relatório (PESC/UFRJ)
BLUE = "#252548"
ORANGE = "#F47A38"
TEAL = "#145A86"
GREEN = "#2A8C6E"
RED = "#C0392B"
GRAY = "#6C7A89"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 11,
    "axes.titleweight": "bold",
    "axes.grid": True,
    "grid.alpha": 0.25,
    "axes.spines.top": False,
    "axes.spines.right": False,
})


def load_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def fmt_num(val: float, decimals: int = 0) -> str:
    if decimals == 0:
        return f"{val:,.0f}".replace(",", ".")
    return f"{val:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def tex_escape(text: str) -> str:
    return text.replace("_", "\\_").replace("%", "\\%")


# ---------------------------------------------------------------------------
# 1. Gráficos
# ---------------------------------------------------------------------------

def plot_selecao_pontual(resumo_ref: list[dict], out: Path) -> None:
    targets = [
        ("scan", "heap", "Heap\n(Scan)"),
        ("primary", "bplus", "B+ Primária\n(UNIQUE)"),
        ("primary", "hash", "Hash Primário\n(UNIQUE)"),
        ("secondary", "heap", "Hash Sec.\n(s/ Heap)"),
    ]
    labels, measured, estimated = [], [], []
    for access, org, label in targets:
        for row in resumo_ref:
            if row["suite"] != "selection" or row["policy"] != "LRU":
                continue
            case = json.loads(row["case"])
            if case["predicate"] == "equal" and case["access"] == access and case["organization"] == org:
                labels.append(label)
                measured.append(float(row["mean_blocks"]))
                estimated.append(float(row["estimated_blocks"]))
                break

    x = np.arange(len(labels))
    w = 0.36
    fig, ax = plt.subplots(figsize=(7.2, 4.0))
    b1 = ax.bar(x - w / 2, measured, w, label="Medido (blocos)", color=BLUE)
    b2 = ax.bar(x + w / 2, estimated, w, label="Teórico estimado", color=ORANGE)
    ax.set_yscale("log")
    ax.set_ylabel("Transferências de blocos (escala log)")
    ax.set_title("Seleção Pontual (UNIQUE) — Custo Medido vs. Teórico (Perfil Referência)")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.legend(frameon=False)
    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            ax.annotate(f"{h:.1f}" if h < 10 else f"{h:.0f}",
                        xy=(bar.get_x() + bar.get_width() / 2, h),
                        xytext=(0, 3), textcoords="offset points",
                        ha="center", va="bottom", fontsize=8.5)
    fig.tight_layout()
    fig.savefig(out / "fig1_selecao_pontual.png", dpi=300)
    plt.close(fig)


def plot_selecao_faixa(resumo_ref: list[dict], out: Path) -> None:
    targets = [
        ("scan", "heap", "Heap\n(Scan)"),
        ("primary", "bplus", "B+ Prim.\n(nota)"),
        ("primary", "hash", "Hash Prim.\n(Varredura)"),
        ("secondary", "heap", "B+ Sec.\ns/ Heap"),
        ("secondary", "bplus", "B+ Sec.\ns/ B+ Clust."),
        ("secondary", "hash", "B+ Sec.\ns/ Hash Clust."),
    ]
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.3), sharey=False)
    for ax, frac, title in zip(axes, (0.01, 0.50), ("Seletividade 1% (nota <= 0)", "Seletividade 50% (nota <= 49)")):
        labels, measured, estimated = [], [], []
        for access, org, label in targets:
            for row in resumo_ref:
                if row["suite"] != "selection" or row["policy"] != "LRU":
                    continue
                case = json.loads(row["case"])
                if (case["predicate"] == "between" and case["comparison"] == "<="
                        and abs((case["target_fraction"] or 0) - frac) < 1e-6
                        and case["access"] == access and case["organization"] == org):
                    labels.append(label)
                    measured.append(float(row["mean_blocks"]))
                    estimated.append(float(row["estimated_blocks"]))
                    break
        x = np.arange(len(labels))
        w = 0.37
        b1 = ax.bar(x - w / 2, measured, w, label="Medido", color=BLUE)
        b2 = ax.bar(x + w / 2, estimated, w, label="Teórico", color=ORANGE)
        ax.set_yscale("log")
        ax.set_ylim(top=max(max(measured), max(estimated)) * 2.8)
        ax.set_title(title)
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=8.5)
        ax.set_ylabel("Transferências de blocos (escala log)")
        for bars in (b1, b2):
            for bar in bars:
                h = bar.get_height()
                txt = f"{h/1000:.1f}k" if h >= 10000 else f"{h:.0f}"
                ax.annotate(txt, xy=(bar.get_x() + bar.get_width() / 2, h),
                            xytext=(0, 2), textcoords="offset points", ha="center", va="bottom", fontsize=7.5)
    axes[0].legend(frameon=False, loc="upper left")
    fig.suptitle("Seleção por Faixa (NOT UNIQUE) — Impacto de Organização e Clustering (Referência)",
                 fontweight="bold", fontsize=11.5)
    fig.tight_layout()
    fig.savefig(out / "fig2_selecao_faixa_1_50.png", dpi=300)
    plt.close(fig)


def plot_clustering(clust_rows: list[dict], out: Path) -> None:
    if not clust_rows:
        return
    # Agrupa por organizacao e arranjo na fase de carga (e compara igualdade média vs faixa 50%)
    eq_stats = defaultdict(list)
    rng_stats = {}
    for r in clust_rows:
        if r["fase"] != "carga":
            continue
        key = (r["organizacao"], r["arranjo"])
        if r["operador"] == "=":
            eq_stats[key].append(int(r["blocos_distintos"]))
        else:
            rng_stats[key] = (int(r["blocos_distintos"]), int(r["leituras_dados"]))

    order = [("bplus", "controle"), ("bplus", "clustering"), ("hash", "controle"), ("hash", "clustering")]
    labels = ["B+ Controle\n(PK)", "B+ Clustering\n(nota)", "Hash Controle\n(PK)", "Hash Clustering\n(nota)"]
    eq_vals = [mean(eq_stats[k]) for k in order]
    rng_distinct = [rng_stats[k][0] for k in order]
    rng_reads = [rng_stats[k][1] for k in order]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.1))
    x = np.arange(len(labels))
    bars1 = ax1.bar(x, eq_vals, 0.52, color=[GRAY, BLUE, GRAY, ORANGE])
    ax1.set_title("Igualdade por Nota (média de 100 consultas)")
    ax1.set_ylabel("Blocos distintos acessados por consulta")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=8.5)
    for b in bars1:
        ax1.annotate(f"{b.get_height():.2f}", xy=(b.get_x() + b.get_width() / 2, b.get_height()),
                     xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=8.5)

    w = 0.36
    b_d = ax2.bar(x - w / 2, rng_distinct, w, label="Blocos distintos (RIDs)", color=TEAL)
    b_r = ax2.bar(x + w / 2, rng_reads, w, label="Leituras físicas de dados", color=ORANGE)
    ax2.set_title("Faixa 50% (nota <= 49) via B+ Secundária")
    ax2.set_ylabel("Blocos / Leituras físicas")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=8.5)
    ax2.legend(frameon=False)
    for bars in (b_d, b_r):
        for b in bars:
            ax2.annotate(f"{b.get_height():.0f}", xy=(b.get_x() + b.get_width() / 2, b.get_height()),
                         xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=8)

    n_rows = clust_rows[0]["inscricoes"]
    fig.suptitle(f"Efeito do Clustering Físico na B+ Secundária ({fmt_num(int(n_rows))} inscrições)",
                 fontweight="bold", fontsize=11.5)
    fig.tight_layout()
    fig.savefig(out / "fig3_clustering_fisico.png", dpi=300)
    plt.close(fig)


def plot_juncoes_tamanho(resumo_ref: list[dict], out: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.3))
    sizes = [("small", "small", "Peq × Peq"), ("small", "large", "Peq × Grd"), ("large", "large", "Grd × Grd")]
    algos = [("block_nested_loop", "BNLJ", BLUE), ("sort_merge", "Sort-Merge", ORANGE), ("partition_hash", "Partition-Hash", GREEN)]

    for ax, acc, title in zip(axes, (("scan", "scan"), ("primary", "primary")),
                              ("Sem Índices (scan/scan)", "Com B+ Primária em Ambas (primary/primary)")):
        x = np.arange(len(sizes))
        w = 0.25
        for i, (algo, label, color) in enumerate(algos):
            vals = []
            for ms, ds, _ in sizes:
                val = 0.0
                for r in resumo_ref:
                    if r["suite"] != "join" or r["policy"] != "LRU":
                        continue
                    c = json.loads(r["case"])
                    if (c["algorithm"] == algo and c["master_access"] == acc[0]
                            and c["detail_access"] == acc[1] and c["master_size"] == ms and c["detail_size"] == ds):
                        val = float(r["mean_blocks"])
                        break
                vals.append(val)
            bars = ax.bar(x + (i - 1) * w, vals, w, label=label, color=color)
            for b in bars:
                ax.annotate(f"{b.get_height():.0f}", xy=(b.get_x() + b.get_width() / 2, b.get_height()),
                            xytext=(0, 2), textcoords="offset points", ha="center", va="bottom", fontsize=7.5)
        ax.set_yscale("log")
        ax.set_title(title)
        ax.set_xticks(x)
        ax.set_xticklabels([s[2] for s in sizes])
        ax.set_ylabel("Transferências de blocos (escala log)")
    axes[0].legend(frameon=False, loc="upper left")
    fig.suptitle("Desempenho dos Algoritmos de Junção por Porte das Relações (LRU, Referência)",
                 fontweight="bold", fontsize=11.5)
    fig.tight_layout()
    fig.savefig(out / "fig4_juncoes_por_tamanho.png", dpi=300)
    plt.close(fig)


def plot_juncoes_acesso(resumo_ref: list[dict], out: Path) -> None:
    accesses = [
        ("scan", "scan", "scan /\nscan"),
        ("primary", "scan", "prim /\nscan"),
        ("primary", "primary", "prim /\nprim"),
        ("primary", "secondary", "prim /\nsec"),
        ("secondary", "secondary", "sec /\nsec"),
    ]
    algos = [("block_nested_loop", "BNLJ", BLUE), ("sort_merge", "Sort-Merge", ORANGE), ("partition_hash", "Partition-Hash", GREEN)]
    x = np.arange(len(accesses))
    w = 0.26
    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    for i, (algo, label, color) in enumerate(algos):
        vals = []
        for ma, da, _ in accesses:
            val = 0.0
            for r in resumo_ref:
                if r["suite"] != "join" or r["policy"] != "LRU":
                    continue
                c = json.loads(r["case"])
                if (c["algorithm"] == algo and c["master_access"] == ma and c["detail_access"] == da
                        and c["master_size"] == "large" and c["detail_size"] == "large"):
                    val = float(r["mean_blocks"])
                    break
            vals.append(val)
        bars = ax.bar(x + (i - 1) * w, vals, w, label=label, color=color)
        for b in bars:
            h = b.get_height()
            txt = f"{h/1000:.1f}k" if h >= 10000 else f"{h:.0f}"
            ax.annotate(txt, xy=(b.get_x() + b.get_width() / 2, h),
                        xytext=(0, 2), textcoords="offset points", ha="center", va="bottom", fontsize=7.5)
    ax.set_yscale("log")
    ax.set_ylabel("Transferências de blocos (escala log)")
    ax.set_title("Junção Grande × Grande nos 5 Pares de Acesso (Perfil Referência, LRU)")
    ax.set_xticks(x)
    ax.set_xticklabels([a[2] for a in accesses])
    ax.legend(frameon=False, loc="upper left")
    fig.tight_layout()
    fig.savefig(out / "fig5_juncoes_por_acesso.png", dpi=300)
    plt.close(fig)


def plot_quatro_politicas(pol_resumo: list[dict], out: Path) -> None:
    if not pol_resumo:
        return
    # Agrupa por caso e exibe os 4 casos mais expressivos (onde há disputa de frames)
    by_case = defaultdict(dict)
    for r in pol_resumo:
        by_case[r["case"]][r["policy"]] = float(r["mean_blocks"])

    interesting = []
    for case_str, pmap in by_case.items():
        c = json.loads(case_str)
        if "algorithm" in c:
            if c["algorithm"] == "block_nested_loop" and c["master_access"] == "scan":
                lbl = "BNLJ\n(scan/scan)"
            elif c["algorithm"] == "block_nested_loop" and c["master_access"] == "primary":
                lbl = "BNLJ\n(prim/scan)"
            elif c["algorithm"] == "sort_merge":
                lbl = "Sort-Merge\n(scan/scan)"
            else:
                lbl = "Part.-Hash\n(scan/scan)"
            interesting.append((lbl, pmap))
        elif c["predicate"] == "between" and c["organization"] == "heap":
            interesting.append(("Faixa 50%\n(B+ Sec/Heap)", pmap))

    policies = [("LRU", BLUE), ("MRU", ORANGE), ("FIFO", TEAL), ("CLOCK", GREEN)]
    x = np.arange(len(interesting))
    w = 0.19
    fig, ax = plt.subplots(figsize=(9.5, 4.3))
    for i, (pol, color) in enumerate(policies):
        vals = [pmap.get(pol, 0.0) for _, pmap in interesting]
        bars = ax.bar(x + (i - 1.5) * w, vals, w, label=pol, color=color)
        for b in bars:
            h = b.get_height()
            txt = f"{h/1000:.1f}k" if h >= 10000 else f"{h:.0f}"
            ax.annotate(txt, xy=(b.get_x() + b.get_width() / 2, h),
                        xytext=(0, 2), textcoords="offset points", ha="center", va="bottom", fontsize=7)
    ax.set_ylabel("Transferências de blocos (média de 3 rep.)")
    ax.set_title("Comparação das 4 Políticas de Substituição (LRU, MRU, FIFO e Clock — Referência)")
    ax.set_xticks(x)
    ax.set_xticklabels([lbl for lbl, _ in interesting])
    ax.legend(frameon=False, ncol=4, loc="upper left")
    fig.tight_layout()
    fig.savefig(out / "fig6_politicas_buffer.png", dpi=300)
    plt.close(fig)


def plot_cache_frio_quente(cache_resumo: list[dict], out: Path) -> None:
    if not cache_resumo:
        return
    by_case = defaultdict(dict)
    for r in cache_resumo:
        by_case[r["case"]][r["cache"]] = float(r["mean_blocks"])

    items = []
    for case_str, cmap in by_case.items():
        c = json.loads(case_str)
        if "algorithm" in c:
            if c["algorithm"] == "block_nested_loop" and c["detail_size"] == "small":
                lbl = "BNLJ\n(P×P)"
            elif c["algorithm"] == "block_nested_loop":
                lbl = "BNLJ\n(P×G)"
            elif c["algorithm"] == "sort_merge":
                lbl = "SMJ\n(P×P)"
            else:
                lbl = "PHJ\n(P×P)"
        elif c["predicate"] == "equal" and c["organization"] == "heap" and c["access"] == "scan":
            lbl = "Eq. Heap\n(Scan)"
        elif c["predicate"] == "equal" and c["organization"] == "bplus":
            lbl = "Eq. B+\n(Prim)"
        elif c["predicate"] == "between" and abs((c["target_fraction"] or 0) - 0.01) < 1e-6 and c["access"] == "primary":
            lbl = "Faixa 1%\n(B+ Prim)"
        elif c["predicate"] == "between" and abs((c["target_fraction"] or 0) - 0.01) < 1e-6 and c["access"] == "secondary":
            lbl = "Faixa 1%\n(B+ Sec)"
        else:
            continue
        items.append((lbl, cmap.get("cold", 0.0), cmap.get("warm", 0.0)))

    x = np.arange(len(items))
    w = 0.36
    fig, ax = plt.subplots(figsize=(9.5, 4.1))
    b1 = ax.bar(x - w / 2, [i[1] for i in items], w, label="Cache Frio (cold)", color=BLUE)
    b2 = ax.bar(x + w / 2, [i[2] for i in items], w, label="Cache Quente (warm)", color=ORANGE)
    ax.set_yscale("symlog", linthresh=10)
    ax.set_ylabel("Transferências de blocos (escala symlog)")
    ax.set_title("Impacto do Aquecimento do Buffer Pool (Cache Frio vs. Cache Quente — LRU)")
    ax.set_xticks(x)
    ax.set_xticklabels([i[0] for i in items], fontsize=8.5)
    ax.legend(frameon=False)
    for bars in (b1, b2):
        for b in bars:
            h = b.get_height()
            ax.annotate(f"{h:.0f}", xy=(b.get_x() + b.get_width() / 2, h),
                        xytext=(0, 2), textcoords="offset points", ha="center", va="bottom", fontsize=7.5)
    fig.tight_layout()
    fig.savefig(out / "fig7_cache_frio_quente.png", dpi=300)
    plt.close(fig)


def plot_prefetch(pref_resumo: list[dict], out: Path) -> None:
    if not pref_resumo:
        return
    inter = [r for r in pref_resumo if r["workload"] == "leitura_intercalada"]
    inter.sort(key=lambda r: int(r["prefetch_batch"]))
    labels = [f"Lote = {r['prefetch_batch']}\n({'OFF' if int(r['prefetch_batch']) == 1 else 'ON'})" for r in inter]
    seq = [float(r["mean_seq_reads"]) for r in inter]
    rand = [float(r["mean_rand_reads"]) for r in inter]
    seeks = [float(r["mean_seeks"]) for r in inter]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.6, 3.9))
    x = np.arange(len(labels))
    w = 0.36
    b1 = ax1.bar(x - w / 2, seq, w, label="Leituras sequenciais", color=BLUE)
    b2 = ax1.bar(x + w / 2, rand, w, label="Leituras aleatórias", color=ORANGE)
    ax1.set_ylim(0, max(seq) * 1.24)
    ax1.set_title("Leitura Intercalada: Sequencial vs. Aleatória")
    ax1.set_ylabel("Blocos lidos fisicamente")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels)
    ax1.legend(frameon=False, loc="upper left")
    for bars in (b1, b2):
        for b in bars:
            ax1.annotate(f"{b.get_height():.0f}", xy=(b.get_x() + b.get_width() / 2, b.get_height()),
                         xytext=(0, 2), textcoords="offset points", ha="center", va="bottom", fontsize=8.5)

    b3 = ax2.bar(x, seeks, 0.48, color=[RED, ORANGE, GREEN])
    ax2.set_title("Redução de Seeks no Barramento Global")
    ax2.set_ylabel("Total de seeks físicos")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels)
    base_seeks = seeks[0] if seeks else 1
    for b in b3:
        h = b.get_height()
        pct = (1 - h / base_seeks) * 100
        tag = f"{h:.0f}" if pct == 0 else f"{h:.0f}\n(-{pct:.1f}%)"
        ax2.annotate(tag, xy=(b.get_x() + b.get_width() / 2, h),
                     xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=8.5)

    fig.suptitle("Avaliação do Prefetching em Lote (Aluno + Inscrição — 1.512 blocos)", fontweight="bold", fontsize=11.5)
    fig.tight_layout()
    fig.savefig(out / "fig8_prefetch_seeks.png", dpi=300)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 2. Tabelas LaTeX
# ---------------------------------------------------------------------------

def write_tab_ocupacao(med_ref: list[dict], out: Path) -> None:
    """Extrai ocupação física antes e depois da manutenção para as organizações de Inscricao_Aluno_Turma."""
    seen = {}
    for r in med_ref:
        if r["suite"] != "selection" or r["policy"] != "LRU" or r["repetition"] != "1":
            continue
        case = json.loads(r["case"])
        key = (case["predicate"], case["access"], case["organization"])
        if key in seen:
            continue
        if case["predicate"] == "between" and (case["comparison"] != "<=" or abs((case["target_fraction"] or 0) - 0.50) > 1e-6):
            continue
        before = json.loads(r["occupancy_before"])["Inscricao_Aluno_Turma"]
        after = json.loads(r["occupancy_after"])["Inscricao_Aluno_Turma"]
        seen[key] = (before, after)

    order = [
        (("equal", "scan", "heap"), "Heap (sem índice)"),
        (("equal", "primary", "bplus"), "B+ Primária (UNIQUE: inscricao\\_id)"),
        (("between", "primary", "bplus"), "B+ Primária (NOT UNIQUE: nota)"),
        (("equal", "primary", "hash"), "Hash Primário (UNIQUE: inscricao\\_id)"),
        (("between", "primary", "hash"), "Hash Primário (NOT UNIQUE: nota)"),
        (("equal", "secondary", "heap"), "Heap + Hash Secundário (UNIQUE)"),
        (("between", "secondary", "heap"), "Heap + B+ Secundária (NOT UNIQUE)"),
        (("between", "secondary", "bplus"), "B+ Primária + B+ Sec. Clustering"),
        (("between", "secondary", "hash"), "Hash Primário + B+ Sec. Clustering"),
    ]
    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\scriptsize",
        r"\setlength{\tabcolsep}{3.5pt}",
        r"\caption{Ocupação física detalhada em blocos de 4 KiB (\texttt{Inscricao\_Aluno\_Turma}, 25.000 registros): dados/folhas, estruturas auxiliares (FSM/diretório/internos), \emph{overflow}, índice secundário e total antes $\to$ depois da manutenção.}",
        r"\label{tab:ocupacao}",
        r"\begin{tabularx}{\linewidth}{@{}Yrrrrrr@{}}",
        r"\toprule",
        r"\textbf{Configuração Física} & \textbf{Dados/Folhas} & \textbf{Dir./Int.} & \textbf{Overflow} & \textbf{Índ.\ Aux.} & \textbf{Antes $\to$ Depois} & \textbf{Total (KiB)} \\",
        r"\midrule",
    ]
    for key, label in order:
        if key not in seen:
            continue
        b, a = seen[key]
        d = a["data"]
        if "bucket_count" in d:
            base_blk = d["bucket_count"]
            aux_blk = d["directory_blocks"]
            ovf_blk = d["overflow_blocks"]
        elif "leaf_blocks" in d:
            base_blk = d["leaf_blocks"]
            aux_blk = d["total_blocks"] - 1 - d["leaf_blocks"] - d.get("overflow_blocks", 0)
            ovf_blk = d.get("overflow_blocks", 0)
        else:
            base_blk = d["data_blocks"]
            aux_blk = d["directory_blocks"]
            ovf_blk = 0
        ix_a = a["index"]["total_blocks"] if "index" in a else 0
        tot_b = b["data"]["total_blocks"] + (b["index"]["total_blocks"] if "index" in b else 0)
        tot_a = a["data"]["total_blocks"] + ix_a
        lines.append(
            f"{label} & {fmt_num(base_blk)} & {fmt_num(aux_blk)} & {fmt_num(ovf_blk)} & "
            f"{fmt_num(ix_a)} & {fmt_num(tot_b)} $\\to$ {fmt_num(tot_a)} & {fmt_num(tot_a * 4)} \\\\"
        )
    lines.extend([r"\bottomrule", r"\end{tabularx}", r"\end{table}"])
    (out / "tab_ocupacao.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_tab_selecoes(resumo_ref: list[dict], med_ref: list[dict], out: Path) -> None:
    # Agrega métricas de Buffer Pool (requests, hits, hit_ratio, reads) por caso (LRU)
    bp_stats = defaultdict(list)
    for m in med_ref:
        if m["suite"] != "selection" or m["policy"] != "LRU":
            continue
        bp_stats[m["case"]].append((
            float(m["total_reads"]), float(m["requests"]), float(m["hits"]), float(m["hit_ratio"])
        ))

    targets = [
        ("equal", "scan", "heap", None, "Igualdade UNIQUE · Heap (Scan)"),
        ("equal", "primary", "bplus", None, "Igualdade UNIQUE · B+ Primária"),
        ("equal", "primary", "hash", None, "Igualdade UNIQUE · Hash Primário"),
        ("equal", "secondary", "heap", None, "Igualdade UNIQUE · Hash Sec. (Heap)"),
        ("between", "scan", "heap", 0.01, "Faixa 1\\% · Heap (Scan)"),
        ("between", "primary", "bplus", 0.01, "Faixa 1\\% · B+ Primária"),
        ("between", "primary", "hash", 0.01, "Faixa 1\\% · Hash Primário (Varredura)"),
        ("between", "secondary", "heap", 0.01, "Faixa 1\\% · B+ Sec. s/ Heap"),
        ("between", "secondary", "bplus", 0.01, "Faixa 1\\% · B+ Sec. Clustering (B+)"),
        ("between", "secondary", "hash", 0.01, "Faixa 1\\% · B+ Sec. Clustering (Hash)"),
        ("between", "scan", "heap", 0.50, "Faixa 50\\% · Heap (Scan)"),
        ("between", "primary", "bplus", 0.50, "Faixa 50\\% · B+ Primária"),
        ("between", "primary", "hash", 0.50, "Faixa 50\\% · Hash Primário (Varredura)"),
        ("between", "secondary", "heap", 0.50, "Faixa 50\\% · B+ Sec. s/ Heap"),
        ("between", "secondary", "bplus", 0.50, "Faixa 50\\% · B+ Sec. Clustering (B+)"),
        ("between", "secondary", "hash", 0.50, "Faixa 50\\% · B+ Sec. Clustering (Hash)"),
    ]
    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\scriptsize",
        r"\setlength{\tabcolsep}{3.5pt}",
        r"\caption{Seleções no perfil de referência (25.000 inscrições, LRU, cache frio, comparador $\le$ nas faixas): blocos medidos vs.\ teóricos, métricas do Buffer Pool e \emph{seeks} (0 gravações físicas em todas as seleções; CV = 0\%).}",
        r"\label{tab:selecoes}",
        r"\begin{tabularx}{\linewidth}{@{}Yrrrrrr@{}}",
        r"\toprule",
        r"\textbf{Cenário de Seleção} & \textbf{Medido} & \textbf{Teórico} & \textbf{Req.} & \textbf{Hits} & \textbf{Hit\%} & \textbf{Seeks} \\",
        r"\midrule",
    ]
    for pred, acc, org, frac, label in targets:
        for r in resumo_ref:
            if r["suite"] != "selection" or r["policy"] != "LRU":
                continue
            c = json.loads(r["case"])
            if c["predicate"] == pred and c["access"] == acc and c["organization"] == org:
                if pred == "between" and (c["comparison"] != "<=" or abs((c["target_fraction"] or 0) - frac) > 1e-6):
                    continue
                m, e, s = float(r["mean_blocks"]), float(r["estimated_blocks"]), float(r["mean_seeks"])
                bp = bp_stats[r["case"]]
                req = mean(x[1] for x in bp) if bp else 0.0
                hits = mean(x[2] for x in bp) if bp else 0.0
                hr = mean(x[3] for x in bp) if bp else 0.0
                lines.append(
                    f"{label} & {fmt_num(m, 0)} & {fmt_num(e, 2) if e < 10 else fmt_num(e, 0)} & "
                    f"{fmt_num(req, 0)} & {fmt_num(hits, 0)} & {fmt_num(hr, 1)}\\% & {fmt_num(s, 0)} \\\\"
                )
                break
    lines.extend([r"\bottomrule", r"\end{tabularx}", r"\end{table}"])
    (out / "tab_selecoes.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_tab_juncoes(resumo_ref: list[dict], med_ref: list[dict], out: Path) -> None:
    bp_stats = defaultdict(list)
    for m in med_ref:
        if m["suite"] != "join" or m["policy"] != "LRU":
            continue
        bp_stats[m["case"]].append((
            float(m["total_reads"]), float(m["total_writes"]), float(m["requests"]), float(m["hit_ratio"])
        ))

    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\scriptsize",
        r"\setlength{\tabcolsep}{3.0pt}",
        r"\caption{Junções \texttt{Aluno} $\bowtie$ \texttt{Inscricao\_Aluno\_Turma} no porte Grande $\times$ Grande (perfil referência, CV = 0\%): teórico vs.\ LRU e MRU, leituras/gravações físicas, taxa de acerto e \emph{seeks} (LRU).}",
        r"\label{tab:juncoes}",
        r"\begin{tabularx}{\linewidth}{@{}L{2.0cm}L{1.8cm}rrrrrrr@{}}",
        r"\toprule",
        r"\textbf{Algoritmo} & \textbf{Acesso} & \textbf{Teórico} & \textbf{LRU} & \textbf{MRU} & \textbf{Leit.} & \textbf{Grav.} & \textbf{Hit\%} & \textbf{Seeks} \\",
        r"\midrule",
    ]
    by_key = defaultdict(dict)
    for r in resumo_ref:
        if r["suite"] != "join":
            continue
        c = json.loads(r["case"])
        if c["master_size"] == "large" and c["detail_size"] == "large":
            k = (c["algorithm"], c["master_access"], c["detail_access"])
            by_key[k][r["policy"]] = r

    algo_names = {"block_nested_loop": "BNLJ", "sort_merge": "Sort-Merge", "partition_hash": "Part.-Hash"}
    acc_order = [("scan", "scan"), ("primary", "scan"), ("primary", "primary"), ("primary", "secondary"), ("secondary", "secondary")]
    for algo in ("block_nested_loop", "sort_merge", "partition_hash"):
        for ma, da in acc_order:
            pair = by_key[(algo, ma, da)]
            lru, mru = pair["LRU"], pair["MRU"]
            est = float(lru["estimated_blocks"])
            ml, mm = float(lru["mean_blocks"]), float(mru["mean_blocks"])
            sk = float(lru["mean_seeks"])
            bp = bp_stats[lru["case"]]
            rd = mean(x[0] for x in bp) if bp else 0.0
            wr = mean(x[1] for x in bp) if bp else 0.0
            hr = mean(x[3] for x in bp) if bp else 0.0
            lines.append(
                f"{algo_names[algo]} & {ma}/{da} & {fmt_num(est)} & {fmt_num(ml)} & {fmt_num(mm)} & "
                f"{fmt_num(rd)} & {fmt_num(wr)} & {fmt_num(hr, 1)}\\% & {fmt_num(sk)} \\\\"
            )
        if algo != "partition_hash":
            lines.append(r"\midrule")
    lines.extend([r"\bottomrule", r"\end{tabularx}", r"\end{table}"])
    (out / "tab_juncoes.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_tab_politicas(pol_resumo: list[dict], out: Path) -> None:
    if not pol_resumo:
        return
    by_case = defaultdict(dict)
    for r in pol_resumo:
        by_case[r["case"]][r["policy"]] = float(r["mean_blocks"])
    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\footnotesize",
        r"\caption{Comparação controlada das quatro políticas de substituição do Buffer Pool (LRU, MRU, FIFO e Clock — perfil referência, cache frio).}",
        r"\label{tab:politicas}",
        r"\begin{tabularx}{\linewidth}{@{}Yrrrr@{}}",
        r"\toprule",
        r"\textbf{Cenário Avaliado} & \textbf{LRU} & \textbf{MRU} & \textbf{FIFO} & \textbf{Clock} \\",
        r"\midrule",
    ]
    for case_str, pmap in by_case.items():
        c = json.loads(case_str)
        if "algorithm" in c:
            lbl = f"{tex_escape(c['algorithm'])} ({c['master_access']}/{c['detail_access']}, Grd$\\times$Grd)"
        elif c["predicate"] == "equal":
            lbl = f"Seleção pontual ({c['access']}/{c['organization']})"
        else:
            lbl = f"Faixa 50\\% ({c['access']}/{c['organization']})"
        lines.append(f"{lbl} & {fmt_num(pmap['LRU'])} & {fmt_num(pmap['MRU'])} & {fmt_num(pmap['FIFO'])} & {fmt_num(pmap['CLOCK'])} \\\\")
    lines.extend([r"\bottomrule", r"\end{tabularx}", r"\end{table}"])
    (out / "tab_politicas.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_tab_cache(cache_resumo: list[dict], cache_med: list[dict], out: Path) -> None:
    if not cache_resumo:
        return
    hit_by_key = defaultdict(list)
    for m in cache_med:
        hit_by_key[(m["case"], m["cache"])].append(float(m["hit_ratio"]))
    by_case = defaultdict(dict)
    for r in cache_resumo:
        by_case[r["case"]][r["cache"]] = float(r["mean_blocks"])

    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\footnotesize",
        r"\caption{Comparação controlada de Cache Frio (\texttt{cold}) vs. Cache Quente (\texttt{warm}) sob política LRU (perfil referência).}",
        r"\label{tab:cache}",
        r"\begin{tabularx}{\linewidth}{@{}Yrrrr@{}}",
        r"\toprule",
        r"\textbf{Operação / Caminho} & \textbf{Frio (blocos)} & \textbf{Quente (blocos)} & \textbf{Hit Ratio Quente} & \textbf{Redução I/O} \\",
        r"\midrule",
    ]
    for case_str, cmap in by_case.items():
        c = json.loads(case_str)
        if "algorithm" in c:
            lbl = f"{tex_escape(c['algorithm'])} ({c['master_access']}/{c['detail_access']}, {c['master_size']}/{c['detail_size']})"
        elif c["predicate"] == "equal":
            lbl = f"Igualdade UNIQUE ({c['access']}/{c['organization']})"
        else:
            lbl = f"Faixa {int((c['target_fraction'] or 0)*100)}\\% ({c['access']}/{c['organization']})"
        cold, warm = cmap["cold"], cmap["warm"]
        hr = mean(hit_by_key[(case_str, "warm")]) if hit_by_key[(case_str, "warm")] else 0.0
        red = (1 - warm / cold) * 100 if cold > 0 else 0.0
        lines.append(f"{lbl} & {fmt_num(cold)} & {fmt_num(warm)} & {fmt_num(hr, 1)}\\% & {fmt_num(red, 1)}\\% \\\\")
    lines.extend([r"\bottomrule", r"\end{tabularx}", r"\end{table}"])
    (out / "tab_cache.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_tab_prefetch(pref_resumo: list[dict], out: Path) -> None:
    if not pref_resumo:
        return
    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\footnotesize",
        r"\caption{Impacto do \emph{prefetching} em lote (1, 4 e 8 blocos) sobre leituras sequenciais, aleatórias e \emph{seeks} físicos (3 repetições, CV = 0\%).}",
        r"\label{tab:prefetch}",
        r"\begin{tabularx}{\linewidth}{@{}Yrrrrr@{}}",
        r"\toprule",
        r"\textbf{Carga / Lote} & \textbf{Blocos Totais} & \textbf{Leit. Seq.} & \textbf{Leit. Rand.} & \textbf{Seeks} & \textbf{Hit Ratio} \\",
        r"\midrule",
    ]
    names = {"varredura_simples": "Varredura simples (Inscrição)", "leitura_intercalada": "Leitura intercalada (Aluno + Inscrição)"}
    for r in pref_resumo:
        lbl = f"{names.get(r['workload'], r['workload'])} — Lote {r['prefetch_batch']}"
        lines.append(
            f"{lbl} & {fmt_num(float(r['mean_blocks']))} & {fmt_num(float(r['mean_seq_reads']))} & "
            f"{fmt_num(float(r['mean_rand_reads']))} & {fmt_num(float(r['mean_seeks']))} & "
            f"{fmt_num(float(r['mean_hit_ratio']), 1)}\\% \\\\"
        )
    lines.extend([r"\bottomrule", r"\end{tabularx}", r"\end{table}"])
    (out / "tab_prefetch.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_tab_clustering(clust_rows: list[dict], out: Path) -> None:
    if not clust_rows:
        return
    eq_stats = defaultdict(list)
    rng_stats = {}
    for r in clust_rows:
        key = (r["organizacao"], r["arranjo"], r["fase"])
        if r["operador"] == "=":
            eq_stats[key].append((int(r["blocos_distintos"]), int(r["leituras_dados"])))
        else:
            rng_stats[key] = (int(r["blocos_distintos"]), int(r["leituras_dados"]))

    n_rows = int(clust_rows[0]["inscricoes"])
    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\footnotesize",
        f"\\caption{{Experimento de clustering físico da B+ secundária sobre B+ e Hash ({fmt_num(n_rows)} inscrições, antes e depois da manutenção).}}",
        r"\label{tab:clustering}",
        r"\begin{tabularx}{\linewidth}{@{}L{2.0cm}L{2.5cm}L{1.8cm}rrr@{}}",
        r"\toprule",
        r"\textbf{Org. Prim.} & \textbf{Arranjo (Campo)} & \textbf{Fase} & \textbf{Blocos/Eq. (méd.)} & \textbf{Blocos Faixa 50\%} & \textbf{Leit. Faixa 50\%} \\",
        r"\midrule",
    ]
    for org, org_lbl in (("bplus", "B+ Primária"), ("hash", "Hash Primário")):
        for arr, arr_lbl in (("controle", "Controle (PK)"), ("clustering", "Clustering (nota)")):
            for fase in ("carga", "manutencao"):
                k = (org, arr, fase)
                if k not in eq_stats or k not in rng_stats:
                    continue
                eq_m = mean(v[0] for v in eq_stats[k])
                rd, rr = rng_stats[k]
                fase_lbl = "Carga" if fase == "carga" else "Manutenção"
                lines.append(f"{org_lbl} & {arr_lbl} & {fase_lbl} & {fmt_num(eq_m, 2)} & {fmt_num(rd)} & {fmt_num(rr)} \\\\")
    lines.extend([r"\bottomrule", r"\end{tabularx}", r"\end{table}"])
    (out / "tab_clustering.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    fig_dir = Path("relatorio/figuras")
    tab_dir = Path("relatorio/tabelas")
    fig_dir.mkdir(parents=True, exist_ok=True)
    tab_dir.mkdir(parents=True, exist_ok=True)

    resumo_ref = load_csv(Path("resultados/referencia/resumo.csv"))
    med_ref = load_csv(Path("resultados/referencia/medicoes.csv"))
    clust_path = Path("resultados/clustering/referencia.csv")
    if not clust_path.exists():
        clust_path = Path("resultados/clustering/amostra.csv")
    clust_rows = load_csv(clust_path)
    pol_resumo = load_csv(Path("resultados/politicas/resumo.csv"))
    cache_resumo = load_csv(Path("resultados/cache/resumo.csv"))
    cache_med = load_csv(Path("resultados/cache/medicoes.csv"))
    pref_resumo = load_csv(Path("resultados/prefetch/resumo.csv"))

    plot_selecao_pontual(resumo_ref, fig_dir)
    plot_selecao_faixa(resumo_ref, fig_dir)
    plot_clustering(clust_rows, fig_dir)
    plot_juncoes_tamanho(resumo_ref, fig_dir)
    plot_juncoes_acesso(resumo_ref, fig_dir)
    plot_quatro_politicas(pol_resumo, fig_dir)
    plot_cache_frio_quente(cache_resumo, fig_dir)
    plot_prefetch(pref_resumo, fig_dir)

    write_tab_ocupacao(med_ref, tab_dir)
    write_tab_selecoes(resumo_ref, med_ref, tab_dir)
    write_tab_juncoes(resumo_ref, med_ref, tab_dir)
    write_tab_politicas(pol_resumo, tab_dir)
    write_tab_cache(cache_resumo, cache_med, tab_dir)
    write_tab_prefetch(pref_resumo, tab_dir)
    write_tab_clustering(clust_rows, tab_dir)

    print("Análise concluída: gráficos em relatorio/figuras/ e tabelas em relatorio/tabelas/.")


if __name__ == "__main__":
    main()
