"""Aceite do arranjo físico das seleções com B+ secundária da bancada."""
import unittest
from tempfile import TemporaryDirectory

from src.benchmark import physical
from src.benchmark.dataset import REFERENCE_SEED, SAMPLE_COUNTS, generate, university_schemas
from src.buffer import BufferPoolManager
from src.contracts import StorageContext
from src.storage import FileManager


class ClusteringTests(unittest.TestCase):
    def test_default_build_groups_repeated_keys_in_both_organizations(self):
        schema = next(s for s in university_schemas() if s.relation == "Inscricao_Aluno_Turma")
        rows = list(generate(schema, REFERENCE_SEED, SAMPLE_COUNTS))
        for organization in ("bplus", "hash"):
            totals = []
            for options in ({"cluster_secondary": False}, {}):
                with self.subTest(organization=organization, options=options), TemporaryDirectory() as tmp:
                    files = FileManager(tmp)
                    try:
                        context = StorageContext(files, BufferPoolManager(files))
                        relation = physical.build(context, schema, rows, "nota", "secondary",
                                                  organization, REFERENCE_SEED, **options)
                        self.assertEqual(relation.primary.field, "inscricao_id" if options else "nota")
                        self.assertNotEqual(relation.file_id, relation.secondary.file_id)
                        path = relation.path(context)
                        total = 0
                        for grade in (0, 25, 50, 75, 99):
                            with path.equal(grade) as cursor:
                                found = list(cursor)
                            self.assertCountEqual([item.row for item in found],
                                                  [row for row in rows if row["nota"] == grade])
                            total += len({item.rid.block_id for item in found})
                        totals.append(total)
                    finally:
                        files.close_all()
            self.assertLess(totals[1], totals[0])
