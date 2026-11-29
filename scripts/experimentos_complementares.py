"""Experimentos complementares controlados (1 fator por vez):
1. Comparação das 4 políticas de Buffer Pool (LRU, MRU, FIFO, CLOCK) — §3.2.
2. Comparação de Cache Frio (cold) vs. Cache Quente (warm) — §6.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from src.benchmark.dataset import REFERENCE_SEED
from src.benchmark.report import summarize, write_markdown
from src.benchmark.runner import export_csv, measure_repeated
from src.benchmark.scenarios import JoinCase, SelectionCase
from src.buffer import BufferPoolManager, ReplacerType
from src.contracts import StorageContext
from src.storage import FileManager


def _run_one_policy_job(job):
    case, policy_value, profile = job
    policy = ReplacerType(policy_value)
    print(f"[Politicas] {case} · {policy.value} ({profile})", flush=True)
    with TemporaryDirectory(prefix="cbd-pol-") as tmp:
        files = FileManager(tmp)
        ctx = StorageContext(files, BufferPoolManager(files, pool_size=100, replacer_type=policy))
        try:
            rows = list(
                measure_repeated(case, ctx, REFERENCE_SEED, 3, profile=profile, cache="cold", maintenance=True)
            )
        finally:
            files.close_all()
    print(f"[Politicas OK] {case} · {policy.value}", flush=True)
    return rows


def run_four_policies(output_dir: Path, profile: str = "reference", workers: int = 4) -> None:
    """Executa cenários representativos comparando LRU, MRU, FIFO e CLOCK em paralelo."""
    cases = (
        SelectionCase("equal", "primary", None, "bplus"),
        SelectionCase("equal", "secondary", None, "heap"),
        SelectionCase("between", "secondary", 0.50, "heap", "<="),
        SelectionCase("between", "secondary", 0.50, "bplus", "<="),
        JoinCase("block_nested_loop", "scan", "scan", "large", "large"),
        JoinCase("sort_merge", "scan", "scan", "large", "large"),
        JoinCase("partition_hash", "scan", "scan", "large", "large"),
    )
    jobs = [
        (case, policy.value, profile)
        for case in cases
        for policy in (ReplacerType.LRU, ReplacerType.MRU, ReplacerType.FIFO, ReplacerType.CLOCK)
    ]
    measurements = []
    with ProcessPoolExecutor(max_workers=workers) as executor:
        for batch in executor.map(_run_one_policy_job, jobs):
            measurements.extend(batch)

    output_dir.mkdir(parents=True, exist_ok=True)
    summary = list(summarize(measurements))
    export_csv(measurements, output_dir / "medicoes.csv")
    export_csv(summary, output_dir / "resumo.csv")
    write_markdown(summary, [], output_dir / "relatorio_politicas.md")
    print(f"4 políticas concluído: {len(measurements)} medições, {len(summary)} grupos.", flush=True)


def run_cold_vs_warm(output_dir: Path, profile: str = "reference") -> None:
    """Compara cache frio vs. cache quente (LRU) mantendo demais fatores fixos."""
    cases = (
        SelectionCase("equal", "scan", None, "heap"),
        SelectionCase("equal", "primary", None, "hash"),
        SelectionCase("equal", "primary", None, "bplus"),
        SelectionCase("equal", "secondary", None, "heap"),
        SelectionCase("between", "primary", 0.01, "bplus", "<="),
        SelectionCase("between", "secondary", 0.01, "heap", "<="),
        SelectionCase("between", "primary", 0.50, "bplus", "<="),
        SelectionCase("between", "secondary", 0.50, "heap", "<="),
        JoinCase("block_nested_loop", "scan", "scan", "small", "small"),
        JoinCase("block_nested_loop", "primary", "primary", "small", "large"),
        JoinCase("sort_merge", "primary", "primary", "small", "small"),
        JoinCase("partition_hash", "scan", "scan", "small", "small"),
    )
    measurements = []
    for idx, case in enumerate(cases, 1):
        for cache in ("cold", "warm"):
            print(f"[Cache {idx}/{len(cases)}] {case} · {cache}", flush=True)
            with TemporaryDirectory(prefix="cbd-cache-") as tmp:
                files = FileManager(tmp)
                ctx = StorageContext(files, BufferPoolManager(files, pool_size=100, replacer_type=ReplacerType.LRU))
                try:
                    measurements.extend(
                        measure_repeated(case, ctx, REFERENCE_SEED, 3, profile=profile, cache=cache, maintenance=True)
                    )
                finally:
                    files.close_all()

    output_dir.mkdir(parents=True, exist_ok=True)
    summary = list(summarize(measurements))
    export_csv(measurements, output_dir / "medicoes.csv")
    export_csv(summary, output_dir / "resumo.csv")
    write_markdown(summary, [], output_dir / "relatorio_cache.md")
    print(f"Cold vs. Warm concluído: {len(measurements)} medições, {len(summary)} grupos.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=("all", "cache", "politicas"), default="all")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.only in ("all", "cache"):
        run_cold_vs_warm(Path("resultados/cache"), profile="reference")
    if args.only in ("all", "politicas"):
        run_four_policies(Path("resultados/politicas"), profile="reference", workers=args.workers)
