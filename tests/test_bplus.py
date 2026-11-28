"""Aceite da Frente 2 com os gerentes e os contratos usados pela bancada."""
import random
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.bplus import tree
from src.bplus.pages import FANOUT, MIN_CHILDREN
from src.bplus.postings import OVERFLOW_CAPACITY, Posting
from src.buffer import BufferPoolManager, ReplacerType
from src.contracts import Bounds, Field, IndexSpec, Located, RelationFile, RID, Schema, StorageContext
from src.records import catalog, heap, maintenance
from src.storage import FileManager
from src.storage.constants import FILE_TYPE_BTREE, FILE_TYPE_HASH, NO_BLOCK


class BPlusTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.context = self.new_context()

    def new_context(self, **options):
        files = FileManager(self.directory)
        self.addCleanup(files.close_all)
        return StorageContext(files, BufferPoolManager(files, **options))

    def primary(self, schema, field="id", *, unique=True):
        file = schema.relation + ".bplus"
        self.context.files.create_file(file, FILE_TYPE_BTREE)
        table = RelationFile(self.context, file, schema)
        return table, IndexSpec(file, field, unique, False)

    def secondary(self, field):
        file = field + ".index.bplus"
        self.context.files.create_file(file, FILE_TYPE_BTREE)
        return IndexSpec(file, field, False, True)

    @staticmethod
    def schema(width=1000):
        return Schema("amostra", (Field("id", "INT"), Field("grupo", "INT", nullable=True),
                                  Field("texto", "CHAR", width=width)), "id")

    @staticmethod
    def row(key, group=1):
        return {"id": key, "grupo": group, "texto": "Anaí"}

    @staticmethod
    def scan(path, reverse=False):
        with path.scan(reverse=reverse) as blocks:
            return [[item for item in block] for block in blocks]

    @staticmethod
    def track(rids, change):
        moves = dict(change.moved)
        for key, rid in rids.items():
            rids[key] = moves.get(rid, rid)

    def test_root_split_redistribution_merge_and_reuse(self):
        table, spec = self.primary(self.schema())
        rids = {}
        for number in range(1, 7):
            change = tree.insert(table, spec, number, self.row(number))
            self.track(rids, change)
            rids[number] = change.rid

        path = tree.open_path(table, spec)
        stats = tree.stats(table, spec)
        self.assertEqual((stats.height, stats.leaf_blocks, stats.fanout), (2, 2, 186))
        self.assertEqual(path.descriptor.data_blocks, 2)
        self.assertEqual([[r.row["id"] for r in block] for block in self.scan(path)], [[1, 2], [3, 4, 5, 6]])
        self.assertEqual([[r.row["id"] for r in block] for block in self.scan(path, True)], [[6, 5, 4, 3], [2, 1]])
        with path.between(Bounds(2, 5, include_high=False)) as rows:
            self.assertEqual([row.row["id"] for row in rows], [2, 3, 4])
        with path.equal(22) as rows:
            self.assertEqual(list(rows), [])
        with self.assertRaises(ValueError):
            tree.insert(table, spec, 3, self.row(3))
        with self.assertRaises(KeyError):
            tree.delete(table, spec, 3, rids[4])

        change = tree.delete(table, spec, 1, rids.pop(1))
        self.assertTrue(change.moved)
        self.track(rids, change)
        self.assertEqual([[r.row["id"] for r in block] for block in self.scan(path)], [[2, 3], [4, 5, 6]])
        old_root = self.context.files.get_header(table.file_id).root_block_id
        change = tree.delete(table, spec, 2, rids.pop(2))
        self.track(rids, change)
        self.assertEqual(tree.stats(table, spec).height, 1)
        self.assertEqual(tree.stats(table, spec).free_blocks, 2)
        for key, rid in rids.items():
            self.assertEqual(tree.fetch(table, rid), self.row(key))
        with self.assertRaises((ValueError, IndexError, KeyError)):
            tree.fetch(table, RID(old_root, 0))

        tree.insert(table, spec, 10, self.row(10))
        self.assertEqual(tree.stats(table, spec).total_blocks, stats.total_blocks)
        self.assertEqual(self.context.buffer.get_metrics().pinned_count_current, 0)

    def test_internal_split_redistribution_and_root_contraction(self):
        table, spec = self.primary(self.schema(2200))
        rows = (Located(RID(0, 0), self.row(key)) for key in reversed(range(FANOUT)))
        tree.bulk_load(table, spec, rows)
        self.assertEqual(tree.stats(table, spec).height, 2)
        for key in range(FANOUT, FANOUT + 15):
            tree.insert(table, spec, key, self.row(key))
        stats = tree.stats(table, spec)
        self.assertEqual(stats.height, 3)
        self.assertEqual(stats.levels[1].min_entries, MIN_CHILDREN)
        path = tree.open_path(table, spec)

        for key in range(15):
            with path.equal(key) as rows:
                rid = next(rows).rid
            tree.delete(table, spec, key, rid)
            if key == 0:
                level = tree.stats(table, spec).levels[1]
                self.assertGreater(level.min_entries, MIN_CHILDREN)
        stats = tree.stats(table, spec)
        self.assertEqual((stats.height, stats.leaf_blocks), (2, FANOUT))
        self.assertEqual([item.row["id"] for block in self.scan(path, True) for item in block],
                         list(reversed(range(15, FANOUT + 15))))

    def test_not_unique_range_null_and_reopen_against_sqlite(self):
        table, spec = self.primary(self.schema(), "grupo", unique=False)
        logical = [self.row(key, None if key % 9 == 0 else key // 5) for key in range(70)]
        shuffled = logical.copy()
        random.Random(32).shuffle(shuffled)
        tree.bulk_load(table, spec, (Located(RID(0, 0), row) for row in shuffled))
        with self.assertRaises(ValueError):
            tree.bulk_load(table, spec, ())
        self.context.buffer.flush_all()
        self.context.files.close_all()
        reopened = RelationFile(self.new_context(replacer_type=ReplacerType.MRU), table.file_id, table.schema)
        path = tree.open_path(reopened, spec)
        reference = sqlite3.connect(":memory:")
        self.addCleanup(reference.close)
        reference.execute("CREATE TABLE amostra (id INT, grupo INT)")
        reference.executemany("INSERT INTO amostra VALUES (?, ?)", [(r["id"], r["grupo"]) for r in logical])
        for bounds, predicate in [
            (Bounds(4, 9), "grupo >= 4 AND grupo <= 9"),
            (Bounds(4, 9, False, False), "grupo > 4 AND grupo < 9"),
            (Bounds(high=4, include_high=False), "grupo < 4"),
            (Bounds(low=9, include_low=False), "grupo > 9"),
            (Bounds(), "grupo IS NOT NULL"),
            (Bounds(6, 2), "0"),
        ]:
            expected = reference.execute("SELECT id FROM amostra WHERE " + predicate)
            with path.between(bounds) as rows:
                self.assertCountEqual((item.row["id"] for item in rows), (row[0] for row in expected))
        with path.equal(5) as rows:
            matches = list(rows)
        self.assertGreater(len({item.rid.block_id for item in matches}), 1)
        victim = matches[-1]
        tree.delete(reopened, spec, 5, victim.rid)
        with path.equal(5) as rows:
            self.assertCountEqual((r.row for r in rows), (r.row for r in matches[:-1]))
        self.assertTrue(all(r.row["grupo"] is None for r in self.scan(path)[0]))
        self.assertEqual(reopened.context.buffer.get_metrics().pinned_count_current, 0)

    def test_heap_secondary_overflow_delete_reuse_and_reopen(self):
        schema = self.schema(2)
        table = heap.create(self.context, "amostra.heap", schema)
        spec = self.secondary("grupo")
        inline = Posting(bytes(4), ()).capacity
        size = inline + 2 * OVERFLOW_CAPACITY + 2
        data = [dict(self.row(key, 7), texto="RJ") for key in range(size)]
        located = [Located(heap.insert(table, row), row) for row in data]
        tree.bulk_load(table, spec, reversed(located))
        path = tree.open_path(table, spec)
        stat = tree.stats(table, spec)
        self.assertEqual((stat.record_count, stat.overflow_blocks), (size, 3))
        self.assertEqual(stat.levels[-1].entries, 1)
        self.assertEqual((path.descriptor.organization, path.descriptor.access), ("heap", "secondary"))
        with path.equal(7) as rows:
            self.assertEqual(list(rows), sorted(located, key=lambda row: row.rid))

        removed = sorted(located, key=lambda row: row.rid)[inline:inline + 2]
        for item in removed:
            tree.delete(table, spec, 7, item.rid)
        self.assertEqual(tree.stats(table, spec).overflow_blocks, 2)
        with self.assertRaises(KeyError):
            tree.delete(table, spec, 7, removed[0].rid)
        for item in removed:
            tree.insert(table, spec, 7, item.rid)
        self.assertEqual(tree.stats(table, spec).total_blocks, stat.total_blocks)
        with self.assertRaises(ValueError):
            tree.insert(table, spec, 7, located[-1].rid)

        self.context.buffer.flush_all()
        self.context.files.close_all()
        reopened = heap.open_relation(self.new_context(), "amostra")
        path = tree.open_path(reopened, spec)
        with path.between(Bounds(6, 8)) as rows:
            self.assertEqual([item.rid for item in rows], sorted(item.rid for item in located))
        with path.equal(7) as rows:
            next(rows)
        self.assertEqual(reopened.context.buffer.get_metrics().pinned_count_current, 0)

    def test_secondary_tracks_primary_rids_after_split_borrow_and_merge(self):
        table, primary = self.primary(self.schema())
        secondary = self.secondary("grupo")
        entry = catalog.CatalogEntry(table.schema, table.file_id, "bplus", "id", (primary, secondary))
        path = tree.open_path(table, secondary)
        rids = {}
        for key in (3, 1, 2, 6, 4, 5):
            row = self.row(key, key % 2)
            change = tree.insert(table, primary, key, row)
            maintenance.update_indexes(table, entry, change, None, row)
            self.track(rids, change)
            rids[key] = change.rid

        for key in (1, 2, 5):
            row = self.row(key, key % 2)
            change = tree.delete(table, primary, key, rids.pop(key))
            maintenance.update_indexes(table, entry, change, row, None)
            self.track(rids, change)
            for group in (0, 1):
                with path.equal(group) as rows:
                    self.assertCountEqual(list(rows), [Located(rid, self.row(key, group))
                                                       for key, rid in rids.items() if key % 2 == group])

    def test_hash_resolution_uses_primary_fetch_contract(self):
        self.context.files.create_file("amostra.hash", FILE_TYPE_HASH)
        table = RelationFile(self.context, "amostra.hash", self.schema())
        spec = self.secondary("grupo")
        sample = [Located(RID(5, 3), self.row(3, 2)), Located(RID(2, 1), self.row(1, 2)),
                  Located(RID(5, 1), self.row(8, 3))]
        by_rid = dict(sample)
        tree.bulk_load(table, spec, sample)
        path = tree.open_path(table, spec)
        with patch("src.hash_index.buckets.fetch", side_effect=lambda table, rid: by_rid[rid]) as fetch:
            with path.between(Bounds(2, 3, include_high=False)) as rows:
                self.assertEqual(list(rows), [sample[1], sample[0]])
            self.assertEqual([call.args[1] for call in fetch.call_args_list], [sample[1].rid, sample[0].rid])
        self.assertEqual(path.descriptor.organization, "hash")

    def test_long_utf8_separators_and_single_index_frame(self):
        self.context = self.new_context(pool_size=4)
        schema = Schema("texto", (Field("id", "VARCHAR"), Field("texto", "VARCHAR")), "id")
        table, spec = self.primary(schema)
        keys = [f"{'á' * 24}{number:03}" for number in range(12)]
        rows = [Located(RID(0, 0), {"id": key, "texto": "x" * 1050}) for key in keys]
        tree.bulk_load(table, spec, reversed(rows))
        path = tree.open_path(table, spec)
        with path.between(Bounds(keys[3], keys[7], False, True)) as cursor:
            self.assertEqual([item.row["id"] for item in cursor], keys[4:8])
        with path.equal(keys[10]) as cursor:
            victim = next(cursor)
        tree.delete(table, spec, keys[10], victim.rid)
        with path.equal(keys[10]) as cursor:
            self.assertEqual(list(cursor), [])
        self.assertEqual(self.context.buffer.get_metrics().pinned_count_current, 0)

    def test_variable_record_needs_three_leaves_then_allows_fusion(self):
        schema = Schema("variavel", (Field("id", "INT"), Field("texto", "VARCHAR")), "id")
        table, spec = self.primary(schema)

        def row(key, width):
            return {"id": key, "texto": "a" * width}

        first = tree.insert(table, spec, 1, row(1, 1100)).rid
        third = tree.insert(table, spec, 3, row(3, 1100)).rid
        change = tree.insert(table, spec, 2, row(2, 3800))
        self.assertEqual(tree.stats(table, spec).leaf_blocks, 3)
        self.assertEqual(tree.fetch(table, change.rid), row(2, 3800))
        self.assertEqual(tree.fetch(table, first), row(1, 1100))
        self.assertEqual(tree.fetch(table, dict(change.moved)[third]), row(3, 1100))

        tree.delete(table, spec, 2, change.rid)
        self.assertEqual(tree.stats(table, spec).leaf_blocks, 1)
        with tree.open_path(table, spec).between(Bounds()) as cursor:
            self.assertEqual([item.row for item in cursor], [row(1, 1100), row(3, 1100)])
    def test_failed_descriptor_write_then_retry(self):
        table, spec = self.primary(self.schema())
        for key in range(4):
            tree.insert(table, spec, key, self.row(key))
        path = tree.open_path(table, spec)
        before = self.scan(path)
        with patch.object(self.context.files, "update_header_metadata", side_effect=OSError("teste de I/O")):
            with self.assertRaises(OSError):
                tree.insert(table, spec, 4, self.row(4))
        self.assertEqual(self.scan(path), before)
        self.assertEqual(tree.stats(table, spec).record_count, 4)
        tree.insert(table, spec, 4, self.row(4))
        stats = tree.stats(table, spec)
        self.assertEqual((stats.record_count, stats.total_blocks, stats.free_blocks), (5, 4, 0))
        self.assertNotEqual(self.context.files.get_header(table.file_id).root_block_id, NO_BLOCK)
