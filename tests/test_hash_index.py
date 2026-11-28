"""Aceite do hash estático sobre arquivos e páginas reais."""
import sqlite3
import unittest
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.buffer import BufferPoolFullError, BufferPoolManager, PageType, ReplacerType
from src.contracts import Bounds, Field, IndexSpec, Mutation, RID, RelationFile, Schema, StorageContext
from src.hash_index import buckets
from src.records import catalog, heap, maintenance
from src.storage import FileManager
from src.storage.constants import FILE_TYPE_HASH, NO_BLOCK


class MurmurTests(unittest.TestCase):
    def test_known_vectors(self):
        vectors = (
            (b"", 0, 0x00000000),
            (b"", 1, 0x514E28B7),
            (b"foo", 0, 0xF6A5C420),
            (b"hello", 0, 0x248BFA47),
            (b"The quick brown fox jumps over the lazy dog", 0, 0x2E4FF723),
        )
        for data, seed, expected in vectors:
            with self.subTest(data=data, seed=seed):
                self.assertEqual(buckets.murmur32(data, seed), expected)


class HashTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.context = self.new_context()
        self.schema = Schema("amostra", (Field("id", "INT"), Field("texto", "VARCHAR")), "id")

    def new_context(self, policy=ReplacerType.LRU):
        files = FileManager(self.base)
        self.addCleanup(files.close_all)
        return StorageContext(files, BufferPoolManager(files, pool_size=4, replacer_type=policy))

    def create(self, *, unique=True, count=1, seed=0, table=None, name="hash.cbd", field="id"):
        files = self.context.files
        files.create_file(name, file_type=FILE_TYPE_HASH)
        file_id = files.open_file(name).file_id
        secondary = table is not None
        if table is None:
            table = RelationFile(self.context, file_id, self.schema)
        spec = IndexSpec(file_id, field, unique, secondary)
        buckets.create(table, spec, count, seed)
        return table, spec

    def reopen(self, table, spec, policy=ReplacerType.LRU):
        self.context.buffer.flush_all()
        self.context.files.close_all()
        self.context = self.new_context(policy)
        self.context.files.open_file(spec.file_id)
        if spec.secondary:
            return heap.open_relation(self.context, table.schema.relation)
        return RelationFile(self.context, table.file_id, table.schema)

    def matches(self, path, key):
        with path.equal(key) as rows:
            return list(rows)

    def test_unique_collisions_tail_delete_and_reopen(self):
        seed = 23
        table, spec = self.create(count=3, seed=seed)
        collision_keys = [
            key for key in range(30)
            if buckets.murmur32(b"\0" + key.to_bytes(4, "little"), seed) % 3 == 1
        ][:4]
        self.assertEqual(len(collision_keys), 4)
        rids = []
        for key in collision_keys:
            rids.append(buckets.insert(table, spec, key, {"id": key, "texto": "x" * 2500}))
        self.assertEqual(len({rid.block_id for rid in rids}), 4)
        stats = buckets.stats(table, spec)
        self.assertEqual((stats.bucket_count, stats.seed, stats.overflow_blocks), (3, seed, 3))
        self.assertAlmostEqual(stats.average_overflow, 1.0)
        self.assertEqual(stats.max_overflow, 3)
        self.assertGreater(stats.load_factor, 0.75)

        path = buckets.open_path(table, spec)
        tail = collision_keys[-1]
        self.assertEqual(self.matches(path, tail)[0].rid, rids[-1])
        with self.assertRaisesRegex(ValueError, "duplicada"):
            buckets.insert(table, spec, tail, {"id": tail, "texto": "outro"})
        with self.assertRaises(KeyError):
            buckets.delete(table, spec, tail, rids[0])
        buckets.delete(table, spec, tail, rids[-1])
        self.assertEqual(self.matches(path, tail), [])
        self.assertEqual(self.matches(path, -1), [])
        self.assertEqual(path.descriptor.data_blocks, 6)
        self.assertFalse(path.descriptor.ordered)
        self.assertEqual(self.context.buffer.get_metrics().pinned_count_current, 0)

        table = self.reopen(table, spec, ReplacerType.MRU)
        path = buckets.open_path(table, spec)
        for key, rid in zip(collision_keys[:-1], rids[:-1]):
            self.assertEqual(self.matches(path, key)[0].rid, rid)
            self.assertEqual(buckets.fetch(table, rid)["id"], key)
        with self.assertRaises(KeyError):
            buckets.fetch(table, rids[-1])
        replacement = buckets.insert(table, spec, tail, {"id": tail, "texto": "r" * 2500})
        self.assertEqual(replacement.block_id, rids[-1].block_id)
        self.assertNotEqual(replacement.slot_num, rids[-1].slot_num)
        self.assertEqual(buckets.stats(table, spec).overflow_blocks, 3)

    def test_non_unique_scan_and_bounds_match_sqlite(self):
        table, spec = self.create(unique=False)
        live = []
        for key in (2, 1, 2, 3, 2, 4, 3):
            row = {"id": key, "texto": ["a", "b"][key % 2] * 2200}
            live.append((buckets.insert(table, spec, key, row), row))
        buckets.delete(table, spec, 2, live[-3][0])
        live.pop(-3)
        table = self.reopen(table, spec)
        path = buckets.open_path(table, spec)
        self.assertEqual(Counter(item.rid for item in self.matches(path, 2)),
                         Counter(rid for rid, row in live if row["id"] == 2))

        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE rows (id INTEGER, texto TEXT)")
            db.executemany("INSERT INTO rows VALUES (?, ?)",
                           [(row["id"], row["texto"]) for _, row in live])
            expected = Counter(db.execute("SELECT * FROM rows WHERE id > 1 AND id <= 3"))
        with path.between(Bounds(1, 3, include_low=False)) as rows:
            self.assertEqual(Counter((item.row["id"], item.row["texto"]) for item in rows), expected)
        for _ in range(2):
            with path.scan() as blocks:
                self.assertEqual(Counter(item.rid for block in blocks for item in block),
                                 Counter(rid for rid, _ in live))
        with path.equal(2) as rows:
            next(rows)
        with self.assertRaisesRegex(RuntimeError, "interrompida"):
            with path.scan() as blocks:
                next(blocks)
                raise RuntimeError("interrompida")
        self.assertEqual(self.context.buffer.get_metrics().pinned_count_current, 0)

    def test_secondary_maintenance_on_real_heap_and_reopen(self):
        table = heap.create(self.context, "heap.cbd", self.schema)
        table, spec = self.create(table=table, count=2)
        entry = catalog.CatalogEntry(self.schema, "heap.cbd", "heap", None, (spec,))
        path = buckets.open_path(table, spec)
        row = {"id": 7, "texto": "ação"}
        source_rid = heap.insert(table, row)
        maintenance.update_indexes(table, entry, Mutation(source_rid), None, row)
        self.assertEqual(self.matches(path, 7), [(source_rid, row)])
        self.assertEqual(self.matches(path, 8), [])
        with self.assertRaisesRegex(ValueError, "duplicada"):
            buckets.insert(table, spec, 7, source_rid)
        with self.assertRaises(KeyError):
            buckets.delete(table, spec, 7, RID(source_rid.block_id, source_rid.slot_num + 1))

        table = self.reopen(table, spec)
        path = buckets.open_path(table, spec)
        self.assertEqual(path.descriptor.access, "secondary")
        self.assertEqual(path.descriptor.organization, "heap")
        self.assertEqual(self.matches(path, 7), [(source_rid, row)])
        with path.between(Bounds(6, 8, include_high=False)) as rows:
            self.assertEqual(list(rows), [(source_rid, row)])
        maintenance.update_indexes(table, entry, Mutation(source_rid), row, None)
        heap.delete(table, source_rid)
        self.assertEqual(self.matches(path, 7), [])
        self.assertEqual(self.context.buffer.get_metrics().pinned_count_current, 0)

    def test_directory_crosses_physical_page_boundary(self):
        table, spec = self.create(count=1020, seed=19)
        key = next(
            key for key in range(20000)
            if buckets.murmur32(b"\0" + key.to_bytes(4, "little"), 19) % 1020 >= 1019
        )
        row = {"id": key, "texto": "fim do diretório"}
        rid = buckets.insert(table, spec, key, row)
        table = self.reopen(table, spec)
        path = buckets.open_path(table, spec)
        stats = buckets.stats(table, spec)
        self.assertEqual((stats.directory_blocks, stats.bucket_count, stats.record_count), (2, 1020, 1))
        self.assertEqual(path.descriptor.data_blocks, 1020)
        self.assertEqual(self.matches(path, key), [(rid, row)])

    def test_equivalent_keys_and_nullable_non_unique(self):
        self.schema = Schema("tipos", (
            Field("f", "FLOAT"), Field("uf", "CHAR", width=4), Field("n", "INT", nullable=True),
        ), "f")
        row = {"f": -0.0, "uf": "é ", "n": None}
        table, spec = self.create(count=5, field="f")
        rid = buckets.insert(table, spec, 0, row)
        self.assertEqual(self.matches(buckets.open_path(table, spec), 0.0)[0].rid, rid)
        with self.assertRaises(ValueError):
            buckets.insert(table, spec, float("nan"), row)
        table, spec = self.create(count=5, name="char.cbd", field="uf")
        rid = buckets.insert(table, spec, "é", row)
        self.assertEqual(self.matches(buckets.open_path(table, spec), "é ")[0].rid, rid)
        table, spec = self.create(unique=False, name="null.cbd", field="n")
        rid = buckets.insert(table, spec, None, row)
        path = buckets.open_path(table, spec)
        with path.between(Bounds()) as rows:
            self.assertEqual(list(rows), [])
        with path.scan() as blocks:
            self.assertEqual(next(blocks)[0].rid, rid)
        buckets.delete(table, spec, None, rid)

    def test_failed_overflow_initialization_can_be_retried_without_leaking_blocks(self):
        table, spec = self.create()
        record = "x" * 2500
        first = buckets.insert(table, spec, 1, {"id": 1, "texto": record})
        with patch.object(buckets, "_initialize_bucket", side_effect=BufferPoolFullError("DATA")):
            with self.assertRaises(BufferPoolFullError):
                buckets.insert(table, spec, 2, {"id": 2, "texto": record})
        self.assertEqual(buckets.fetch(table, first)["id"], 1)
        self.assertEqual(buckets.stats(table, spec).record_count, 1)
        table = self.reopen(table, spec)
        retry = buckets.insert(table, spec, 2, {"id": 2, "texto": record})
        header = self.context.files.get_header(spec.file_id)
        self.assertEqual(header.last_data_blk, retry.block_id)
        self.assertEqual(header.free_list_head, NO_BLOCK)
        self.assertEqual(header.total_blocks, 4)
        self.assertEqual(self.context.buffer.get_metrics().pinned_count_current, 0)
