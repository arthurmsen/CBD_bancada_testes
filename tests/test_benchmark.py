"""Cobertura do planejamento. Acrescentar aqui a integração com SQLite e CSV."""
import unittest
import csv
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from src.benchmark import reference
from src.benchmark.dataset import REFERENCE_SEED, SAMPLE_COUNTS, generate, university_schemas
from src.benchmark.report import summarize
from src.benchmark.runner import _ranges, export_csv
from src.benchmark.scenarios import SelectionCase, join_cases, selection_cases, selection_variants
from src.records.codec import encode


class ScenarioTests(unittest.TestCase):
    def test_join_matrix(self):
        """Preservar o cruzamento de algoritmos, acessos e tamanhos da avaliação."""
        cases = list(join_cases())
        self.assertEqual(len(cases), 45)
        self.assertEqual(len(set(cases)), 45)

    def test_selection_matrix(self):
        """Reservar 1% e 50% para as faixas e uma consulta pontual por acesso."""
        cases = list(selection_cases())
        for access in ("scan", "primary", "secondary"):
            self.assertEqual([(c.predicate, c.target_fraction) for c in cases if c.access == access],
                             [("equal", None), ("between", 0.01), ("between", 0.50)])

    def test_selection_variants_cover_the_physical_organizations(self):
        cases = list(selection_variants())
        self.assertEqual(len(set(cases)), 52)
        self.assertEqual(
            {(case.access, case.organization) for case in cases if case.predicate == "equal"},
            {("scan", "heap"), ("primary", "hash"), ("primary", "bplus"), ("secondary", "heap")},
        )
        self.assertEqual({case.comparison for case in cases if case.predicate == "between"}, {"<", "<=", ">", ">="})


class DatasetTests(unittest.TestCase):
    def test_seed_foreign_keys_and_binary_sample(self):
        schemas = university_schemas()
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            for schema in schemas:
                rows = list(generate(schema, REFERENCE_SEED, SAMPLE_COUNTS))
                self.assertEqual(rows, list(generate(schema, REFERENCE_SEED, SAMPLE_COUNTS)))
                self.assertEqual(len(rows), SAMPLE_COUNTS[schema.relation])
                reference.load(connection, schema, rows)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(connection.execute(
                "SELECT count(*) FROM Aluno NATURAL JOIN Inscricao_Aluno_Turma"
            ).fetchone(), (500,))
        self.assertEqual(encode(schemas[0], {"curso_id": 1, "nome_curso": "Curso 01"}).hex(),
                         "000100000009000800437572736f203031")

    def test_oracle_detects_duplicate_and_missing_records(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            sql = "SELECT 1 AS x UNION ALL SELECT 1 UNION ALL SELECT 2"
            reference.compare(connection, sql, (), [{"x": 2}, {"x": 1}, {"x": 1}])
            with self.assertRaisesRegex(AssertionError, "1 ocorrências ausentes e 1 excedentes"):
                reference.compare(connection, sql, (), [{"x": 2}, {"x": 1}, {"x": 2}])
            with self.assertRaisesRegex(AssertionError, "colunas esperadas"):
                reference.compare(connection, sql, (), [{"y": 1}])

    def test_range_comparators_match_the_target_cardinality(self):
        schema = university_schemas()[4]
        rows = list(generate(schema, REFERENCE_SEED, SAMPLE_COUNTS))
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("CREATE TABLE notes (nota INTEGER)")
            connection.executemany("INSERT INTO notes VALUES (?)", ((row["nota"],) for row in rows))
            for fraction in (0.01, 0.50):
                for op in ("<", "<=", ">", ">="):
                    with self.subTest(fraction=fraction, operator=op):
                        case = SelectionCase("between", "scan", fraction, "heap", op)
                        limit, bounds = _ranges(case, rows)
                        count = connection.execute(
                            f"SELECT count(*) FROM notes WHERE nota {op} ?", (limit,)
                        ).fetchone()[0]
                        self.assertEqual(count, len(rows) * fraction)
                        self.assertEqual(bounds.high if op[0] == "<" else bounds.low, limit)


class ExportTests(unittest.TestCase):
    def test_export_preserves_every_repetition_and_computes_stability(self):
        base = {"case": "{}", "seed": 480, "profile": "sample", "policy": "LRU",
                "cache": "cold", "maintenance": False, "estimated_blocks": 2,
                "sqlite_validated": True, "total_seeks": 2, "total_reads": 2,
                "total_writes": 0, "paths": [], "estimate_model": "scan"}
        rows = [{**base, "repetition": number, "total_blocks_transferred": 2} for number in (1, 2, 3)]
        with TemporaryDirectory() as directory:
            destination = Path(directory, "result.csv")
            export_csv(rows, destination)
            with destination.open(encoding="utf-8", newline="") as result:
                self.assertEqual([row["repetition"] for row in csv.DictReader(result)], ["1", "2", "3"])
        self.assertEqual(next(summarize(rows))["status"], "estável")
        rows[2]["total_blocks_transferred"] = 20
        self.assertEqual(next(summarize(rows))["status"], "CV ≥ 5%")
        for row in rows:
            row["total_blocks_transferred"] = 0
        self.assertIsNone(next(summarize(rows))["cv"])
