"""Medir a localidade dos RIDs da B+ secundária, com um buffer frio por consulta."""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from src.benchmark import physical, reference
from src.benchmark.dataset import REFERENCE_COUNTS, REFERENCE_SEED, SAMPLE_COUNTS, generate, university_schemas
from src.benchmark.runner import export_csv
from src.buffer import BufferPoolManager, ReplacerType
from src.contracts import Bounds, StorageContext
from src.storage import FileManager


def measurements(schema, rows, oracle, organization, clustered, seed):
    with TemporaryDirectory() as directory:
        files = FileManager(directory)
        try:
            context = StorageContext(files, BufferPoolManager(files, replacer_type=ReplacerType.LRU))
            relation = physical.build(context, schema, rows, "nota", "secondary", organization,
                                      seed, cluster_secondary=clustered)
            for phase in ("carga", "manutencao"):
                if phase == "manutencao":
                    physical.maintain(relation, context)
                context.buffer.flush_all()
                queries = [("=", grade) for grade in sorted({row["nota"] for row in rows})]
                for operator, grade in queries + [("<=", 49)]:
                    cold = StorageContext(files, BufferPoolManager(files, replacer_type=ReplacerType.LRU))
                    files.reset_counters()
                    path = relation.path(cold)
                    cursor = path.equal(grade) if operator == "=" else path.between(Bounds(high=grade))
                    with cursor as records:
                        found = list(records)
                    reference.compare(oracle, f"SELECT * FROM Inscricao_Aluno_Turma WHERE nota {operator} ?",
                                      (grade,), (item.row for item in found))
                    yield dict(seed=seed, inscricoes=len(rows), organizacao=organization,
                               arranjo="clustering" if clustered else "controle",
                               campo_primario=relation.primary.field, fase=phase, operador=operator,
                               nota=grade, tuplas=len(found), blocos_distintos=len({i.rid.block_id for i in found}),
                               leituras_dados=files.get_file_counters(relation.file_id).total_reads,
                               leituras_indice=files.get_file_counters(relation.secondary.file_id).total_reads)
        finally:
            files.close_all()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=("sample", "reference"), default="sample")
    args = parser.parse_args()
    schema = next(s for s in university_schemas() if s.relation == "Inscricao_Aluno_Turma")
    counts = SAMPLE_COUNTS if args.profile == "sample" else REFERENCE_COUNTS
    rows = list(generate(schema, REFERENCE_SEED, counts))
    with closing(sqlite3.connect(":memory:")) as oracle:
        reference.load(oracle, schema, rows)
        results = [record for org in ("bplus", "hash") for clustered in (False, True)
                   for record in measurements(schema, rows, oracle, org, clustered, REFERENCE_SEED)]
    export_csv(results, args.output)


if __name__ == "__main__":
    main()
