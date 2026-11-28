"""Executar a matriz em lotes retomáveis e consolidar os resultados por perfil."""
import argparse
import csv
import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src.benchmark.report import write_chart, write_markdown
from src.benchmark.runner import export_csv
from src.benchmark.scenarios import join_cases, selection_variants


def read_rows(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as data:
        return list(csv.DictReader(data))


def run_case(profile, batches, job):
    suite, number = job
    batch = batches / suite / f"{number:02}"
    batch.mkdir(parents=True, exist_ok=True)
    complete = batch / "concluido"
    if complete.exists():
        return job, batch, True

    command = [sys.executable, "-B", "-m", "src.benchmark", "--suite", suite,
               "--case", str(number), "--profile", profile, "--policy", "both",
               "--cache", "cold", "--repetitions", "3", "--maintenance", "--output", str(batch)]
    with (batch / "execucao.log").open("w", encoding="utf-8") as log:
        status = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False).returncode
    if status == 0:
        complete.touch()
    print(f"{profile} {suite} {number:02}: {status}", flush=True)
    return job, batch, status == 0


def consolidate(results, output):
    measurements, summary, failures = [], [], []
    for (suite, number), batch, complete in results:
        label = {"suite": suite, "position": number}
        rows = read_rows(batch / "medicoes.csv")
        groups = read_rows(batch / "resumo.csv")
        errors = read_rows(batch / "falhas.csv")
        measurements.extend({**label, **row} for row in rows)
        for group in groups:
            # O exportador e os gráficos recebem os mesmos tipos da execução direta.
            for field in ("mean_blocks", "estimated_blocks", "difference", "mean_seeks", "mean_reads", "mean_writes"):
                group[field] = float(group[field])
            group["cv"] = float(group["cv"]) if group["cv"] else None
            group["paths"] = json.loads(group["paths"])
            group["repetitions"] = int(group["repetitions"])
            summary.append({**label, **group, "id": len(summary) + 1})
        failures.extend({**label, **error} for error in errors)
        if not complete and not errors:
            failures.append({**label, "case": f"{suite} {number}", "policy": "LRU/MRU",
                             "cache": "cold", "reason": "lote incompleto ou instável"})

    export_csv(measurements, output / "medicoes.csv")
    export_csv(summary, output / "resumo.csv")
    export_csv(failures, output / "falhas.csv")
    write_chart(summary, output / "custos.svg")
    write_markdown(summary, failures, output / "relatorio_tecnico.md")
    print(f"{len(measurements)} medições, {len(summary)} grupos e {len(failures)} falhas.")
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("sample", "reference"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--batches", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers deve ser positivo")

    source = {path.as_posix(): hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
              for path in sorted(Path("src").rglob("*.py"))}
    manifest = {"source_sha256": source, "python": sys.version, "profile": args.profile,
                "cache": "cold", "policies": ["LRU", "MRU"], "maintenance": True,
                "seed": 480, "repetitions": 3}
    provenance = json.dumps(manifest, indent=2) + "\n"
    fingerprint = hashlib.sha256(provenance.encode()).hexdigest()[:12]
    batches = args.batches / args.profile / fingerprint
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "proveniencia.json").write_text(provenance, encoding="utf-8")

    selections = [("selection", number) for number, _ in enumerate(selection_variants(), 1)]
    joins = [("join", number) for number, _ in enumerate(join_cases(), 1)]
    # Antecipar os BNLJ com duas relações grandes para reduzir o tempo de espera no fim.
    longest = [job for job in joins[:15] if job[1] % 3 == 0]
    jobs = longest + selections + [job for job in joins if job not in longest]
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        results = list(executor.map(lambda job: run_case(args.profile, batches, job), jobs))
    return consolidate(sorted(results, key=lambda item: (item[0][0] != "selection", item[0][1])),
                       args.output)


if __name__ == "__main__":
    raise SystemExit(main())
