"""Executar a avaliação experimental ou exportar o espelho universitário."""
from argparse import ArgumentParser
from contextlib import closing
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from src.benchmark.dataset import REFERENCE_COUNTS, REFERENCE_SEED, SAMPLE_COUNTS, generate, university_schemas
from src.benchmark.reference import load
from src.benchmark.report import summarize, write_chart, write_markdown
from src.benchmark.runner import export_csv, measure_repeated
from src.benchmark.scenarios import JoinCase, SelectionCase, join_cases, selection_variants
from src.buffer import BufferPoolManager, ReplacerType
from src.contracts import StorageContext
from src.storage import FileManager


def _cases(suite):
    if suite == "smoke":
        return (
            SelectionCase("equal", "scan", None),
            SelectionCase("between", "scan", 0.01),
            SelectionCase("equal", "primary", None, "hash"),
            SelectionCase("equal", "secondary", None, "heap"),
            JoinCase("block_nested_loop", "scan", "scan", "small", "small"),
        )
    if suite == "selection":
        return selection_variants()
    if suite == "join":
        return join_cases()
    return (*selection_variants(), *join_cases())


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("dataset", "smoke", "selection", "join", "all"), default="smoke")
    parser.add_argument("--profile", choices=("sample", "reference"))
    parser.add_argument("--seed", type=int, default=REFERENCE_SEED)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--policy", choices=("LRU", "MRU", "FIFO", "CLOCK", "both", "all"), default="both")
    parser.add_argument("--cache", choices=("cold", "warm", "both"), default="cold")
    parser.add_argument("--maintenance", action="store_true")
    parser.add_argument("--algorithm", choices=("block_nested_loop", "sort_merge", "partition_hash"))
    parser.add_argument("--size", choices=("small-small", "small-large", "large-large"))
    parser.add_argument("--case", type=int, action="append", help="posição do caso na suíte, começando em 1")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.repetitions < 3:
        parser.error("são necessárias ao menos três repetições")
    profile = args.profile or ("sample" if args.suite == "smoke" else "reference")
    args.output.mkdir(parents=True, exist_ok=True)
    if args.suite == "dataset":
        counts = SAMPLE_COUNTS if profile == "sample" else REFERENCE_COUNTS
        with closing(sqlite3.connect(args.output / "universidade.sqlite")) as oracle, oracle:
            oracle.execute("PRAGMA foreign_keys = ON")
            oracle.execute("BEGIN")
            for schema in university_schemas():
                load(oracle, schema, generate(schema, args.seed, counts))
        return 0

    if args.policy == "both":
        policies = (ReplacerType.LRU, ReplacerType.MRU)
    elif args.policy == "all":
        policies = tuple(ReplacerType)
    else:
        policies = (ReplacerType(args.policy),)
    caches = ("cold", "warm") if args.cache == "both" else (args.cache,)
    measurements = []
    failures = []
    enumerated = tuple(enumerate(_cases(args.suite), 1))
    if args.case and any(number < 1 or number > len(enumerated) for number in args.case):
        parser.error("posição fora da matriz da suíte")
    cases = tuple(
        (number, case) for number, case in enumerated
        if (args.case is None or number in args.case)
        and (args.algorithm is None or isinstance(case, JoinCase) and case.algorithm == args.algorithm)
        and (args.size is None or isinstance(case, JoinCase)
             and f"{case.master_size}-{case.detail_size}" == args.size)
    )
    if not cases:
        parser.error("o filtro selecionou zero cenários")
    for position, case in cases:
        for policy in policies:
            for cache in caches:
                print(f"[{position}/{len(enumerated)}] {case} · {policy.value}/{cache}", flush=True)
                with TemporaryDirectory(prefix="cbd-frente6-") as directory:
                    files = FileManager(directory)
                    context = StorageContext(files, BufferPoolManager(files, replacer_type=policy))
                    try:
                        measurements.extend(measure_repeated(
                            case, context, args.seed, args.repetitions, profile=profile,
                            cache=cache, maintenance=args.maintenance,
                        ))
                    except Exception as error:
                        failures.append({"case": json.dumps(asdict(case), ensure_ascii=False),
                                         "policy": policy.value, "cache": cache,
                                         "reason": f"{type(error).__name__}: {error}"})
                        print(f"  {failures[-1]['reason']}", flush=True)
                    finally:
                        files.close_all()
    summary = list(summarize(measurements))
    export_csv(measurements, args.output / "medicoes.csv")
    export_csv(summary, args.output / "resumo.csv")
    export_csv(failures, args.output / "falhas.csv")
    write_chart(summary, args.output / "custos.svg")
    write_markdown(summary, failures, args.output / "relatorio_tecnico.md")
    print(f"{len(measurements)} medições, {len(summary)} grupos e {len(failures)} falhas.", flush=True)
    return int(bool(failures) or any(row["status"] not in ("estável", "zero constante; CV indefinido") for row in summary))


if __name__ == "__main__":
    raise SystemExit(main())
