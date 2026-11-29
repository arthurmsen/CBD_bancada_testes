"""Experimento controlado de Prefetching (§2.8 do Plano / §3.2 da Avaliação 2).

Compara prefetch desligado (lote=1) vs. prefetch em lote (4 e 8 blocos) em:
1. Varredura sequencial pura sobre Heap (Inscricao_Aluno_Turma).
2. Leitura intercalada de duas tabelas (Aluno + Inscricao_Aluno_Turma),
   demonstrando a conversão de acessos aleatórios (seeks por alternância de
   arquivo no barramento global) em rajadas sequenciais contíguas.
"""
from __future__ import annotations

import csv
import sqlite3
from contextlib import closing
from pathlib import Path
from statistics import mean, pstdev
from tempfile import TemporaryDirectory

from src.benchmark import reference
from src.benchmark.dataset import REFERENCE_COUNTS, REFERENCE_SEED, SAMPLE_COUNTS, generate, university_schemas
from src.buffer import BufferPoolManager, PageType, ReplacerType
from src.contracts import StorageContext
from src.records import codec, free_space, heap, page
from src.storage import FileManager


def _data_blocks_of(table) -> list[int]:
    header = table.context.files.get_header(table.file_id)
    return [b for b in range(2, header.total_blocks) if free_space.is_data_block(b, header.total_blocks)]


def _scan_with_prefetch(table, batch_size: int) -> list[dict]:
    """Percorre blocos de dados do heap usando prefetch_blocks quando batch_size > 1."""
    blocks = _data_blocks_of(table)
    bp = table.context.buffer
    rows = []
    for idx, block_id in enumerate(blocks):
        if batch_size > 1 and idx % batch_size == 0:
            # Pré-carrega um trecho contíguo de blocos de dados (pulando diretórios FSM)
            contiguous = 0
            for offset in range(batch_size):
                if idx + offset < len(blocks) and blocks[idx + offset] == block_id + offset:
                    contiguous += 1
                else:
                    break
            if contiguous > 1:
                bp.prefetch_blocks(table.file_id, block_id, contiguous, PageType.DATA)
        with bp.pin_guard(table.file_id, block_id, PageType.DATA, toss_immediate=True) as guard:
            _, slots, *_ = page.header(guard.data)
            for slot in range(slots):
                try:
                    raw = page.read(guard.data, slot)
                except KeyError:
                    continue
                rows.append(codec.decode(table.schema, raw))
    return rows


def _interleaved_dual_scan(table_a, table_b, batch_size: int) -> tuple[int, int]:
    """Lê blocos de duas relações de forma intercalada (simula concorrência/junção).

    Sem prefetch (batch_size=1), cada alternância entre arquivos gera 1 seek no
    barramento global do FileManager. Com prefetch em lote (4 ou 8), cada rajada
    carrega blocos contíguos do mesmo arquivo antes de alternar, reduzindo seeks.
    """
    blocks_a = _data_blocks_of(table_a)
    blocks_b = _data_blocks_of(table_b)
    bp = table_a.context.buffer
    count_a = count_b = 0
    i = j = 0
    while i < len(blocks_a) or j < len(blocks_b):
        if i < len(blocks_a):
            if batch_size > 1 and i % batch_size == 0:
                span = 0
                for k in range(batch_size):
                    if i + k < len(blocks_a) and blocks_a[i + k] == blocks_a[i] + k:
                        span += 1
                    else:
                        break
                if span > 1:
                    bp.prefetch_blocks(table_a.file_id, blocks_a[i], span, PageType.DATA)
            with bp.pin_guard(table_a.file_id, blocks_a[i], PageType.DATA, toss_immediate=True) as guard:
                _, slots, *_ = page.header(guard.data)
                for slot in range(slots):
                    try:
                        page.read(guard.data, slot)
                        count_a += 1
                    except KeyError:
                        pass
            i += 1
        if j < len(blocks_b):
            if batch_size > 1 and j % batch_size == 0:
                span = 0
                for k in range(batch_size):
                    if j + k < len(blocks_b) and blocks_b[j + k] == blocks_b[j] + k:
                        span += 1
                    else:
                        break
                if span > 1:
                    bp.prefetch_blocks(table_b.file_id, blocks_b[j], span, PageType.DATA)
            with bp.pin_guard(table_b.file_id, blocks_b[j], PageType.DATA, toss_immediate=True) as guard:
                _, slots, *_ = page.header(guard.data)
                for slot in range(slots):
                    try:
                        page.read(guard.data, slot)
                        count_b += 1
                    except KeyError:
                        pass
            j += 1
    return count_a, count_b


def run_experiment(output_dir: Path, profile: str = "reference", repetitions: int = 3) -> None:
    counts = REFERENCE_COUNTS if profile == "reference" else SAMPLE_COUNTS
    schemas = {s.relation: s for s in university_schemas()}
    alunos = list(generate(schemas["Aluno"], REFERENCE_SEED, counts))
    inscricoes = list(generate(schemas["Inscricao_Aluno_Turma"], REFERENCE_SEED, counts))

    measurements = []
    with TemporaryDirectory(prefix="cbd-prefetch-") as tmp, closing(sqlite3.connect(":memory:")) as oracle:
        reference.load(oracle, schemas["Aluno"], alunos)
        reference.load(oracle, schemas["Inscricao_Aluno_Turma"], inscricoes)
        files = FileManager(tmp)
        try:
            load_bp = BufferPoolManager(files, pool_size=100, replacer_type=ReplacerType.LRU)
            load_ctx = StorageContext(files, load_bp)
            tbl_aluno = heap.create(load_ctx, "Aluno.cbd", schemas["Aluno"])
            for r in alunos:
                heap.insert(tbl_aluno, r)
            tbl_insc = heap.create(load_ctx, "Inscricao.cbd", schemas["Inscricao_Aluno_Turma"])
            for r in inscricoes:
                heap.insert(tbl_insc, r)
            load_bp.flush_all()

            for workload in ("varredura_simples", "leitura_intercalada"):
                for batch in (1, 4, 8):
                    for rep in range(1, repetitions + 1):
                        bp = BufferPoolManager(files, pool_size=100, replacer_type=ReplacerType.LRU)
                        ctx = StorageContext(files, bp)
                        t_a = heap.open_relation(ctx, "Aluno")
                        t_i = heap.open_relation(ctx, "Inscricao_Aluno_Turma")
                        files.reset_counters()
                        bp.reset_metrics()

                        if workload == "varredura_simples":
                            found = _scan_with_prefetch(t_i, batch)
                            reference.compare(oracle, 'SELECT * FROM "Inscricao_Aluno_Turma"', (), found)
                            rows_checked = len(found)
                        else:
                            ca, ci = _interleaved_dual_scan(t_a, t_i, batch)
                            assert ca == len(alunos) and ci == len(inscricoes)
                            rows_checked = ca + ci

                        io = files.global_counters.to_dict()
                        bm = bp.get_metrics().to_dict()
                        assert bm["pinned_count_current"] == 0
                        measurements.append({
                            "profile": profile,
                            "workload": workload,
                            "prefetch_batch": batch,
                            "prefetch_enabled": batch > 1,
                            "repetition": rep,
                            "rows_checked": rows_checked,
                            "total_blocks_transferred": io["total_blocks_transferred"],
                            "physical_reads_sequential": io["physical_reads_sequential"],
                            "physical_reads_random": io["physical_reads_random"],
                            "total_seeks": io["total_seeks"],
                            "seek_distance_sum": io["seek_distance_sum"],
                            "requests": bm["requests"],
                            "hits": bm["hits"],
                            "misses": bm["misses"],
                            "hit_ratio": bm["hit_ratio"],
                            "sqlite_validated": True,
                        })
        finally:
            files.close_all()

    output_dir.mkdir(parents=True, exist_ok=True)
    med_path = output_dir / "medicoes.csv"
    with med_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(measurements[0].keys()))
        writer.writeheader()
        writer.writerows(measurements)

    # Resumo agrupado
    summary = []
    groups = {}
    for m in measurements:
        key = (m["profile"], m["workload"], m["prefetch_batch"])
        groups.setdefault(key, []).append(m)
    for (prof, wl, batch), rows in groups.items():
        blocks = [r["total_blocks_transferred"] for r in rows]
        avg_b = mean(blocks)
        cv = pstdev(blocks) / avg_b if avg_b else 0.0
        summary.append({
            "profile": prof,
            "workload": wl,
            "prefetch_batch": batch,
            "repetitions": len(rows),
            "mean_blocks": round(avg_b, 2),
            "mean_seq_reads": round(mean(r["physical_reads_sequential"] for r in rows), 2),
            "mean_rand_reads": round(mean(r["physical_reads_random"] for r in rows), 2),
            "mean_seeks": round(mean(r["total_seeks"] for r in rows), 2),
            "mean_hit_ratio": round(mean(r["hit_ratio"] for r in rows), 2),
            "cv": round(cv, 4),
            "status": "estável" if cv < 0.05 else "CV >= 5%",
        })
    res_path = output_dir / "resumo.csv"
    with res_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        writer.writeheader()
        writer.writerows(summary)
    print(f"Prefetch concluído: {len(measurements)} medições em {output_dir}")
    for row in summary:
        print(f"  {row['workload']} (lote={row['prefetch_batch']}): blocos={row['mean_blocks']}, "
              f"seq={row['mean_seq_reads']}, rand={row['mean_rand_reads']}, seeks={row['mean_seeks']}, "
              f"hit_ratio={row['mean_hit_ratio']}%")


if __name__ == "__main__":
    run_experiment(Path("resultados/prefetch"), profile="reference", repetitions=3)
