"""Aceite da Frente 1 e página de referência para consumidores do RID."""
import sqlite3
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.buffer import BufferPoolFullError, BufferPoolManager, PageType
from src.contracts import Bounds, Field, IndexSpec, Mutation, RID, Schema, StorageContext
from src.records import catalog, codec, heap, maintenance, page
from src.storage import FileManager
from src.storage.constants import BLOCK_SIZE, FILE_TYPE_BTREE, FILE_TYPE_HASH


class RecordPageTests(unittest.TestCase):
    def test_reference_page_round_trip(self):
        schema = Schema("amostra", (
            Field("id", "INT"),
            Field("apelido", "VARCHAR", nullable=True),
            Field("nome", "VARCHAR"),
        ), "id")
        row = {"id": 7, "apelido": None, "nome": "Anaí"}
        record = bytes.fromhex("01 07000000 00000000 0d000500 416e61c3ad")
        self.assertEqual(codec.encode(schema, row), record)
        data = bytearray(BLOCK_SIZE)
        page.initialize(data)
        self.assertEqual(page.insert(data, record), 0)
        self.assertEqual(data[:20].hex(), "01000100ee0fda0fffffffffffffffffee0f1200")
        self.assertEqual(codec.decode(schema, page.read(data, 0)), row)

    def test_fixed_repeated_and_null_bitmap(self):
        schema = Schema("amostra", (
            Field("id", "INT"),
            Field("valor", "FLOAT"),
            Field("uf", "CHAR", width=4),
            Field("nomes", "VARCHAR", repeated=True),
            Field("numeros", "INT", repeated=True, nullable=True),
            *(Field(f"n{i}", "INT", nullable=True) for i in range(8)),
        ), "id")
        row = {"id": -5, "valor": 2.5, "uf": "Aç", "nomes": ("", "á"), "numeros": (),
               **{f"n{i}": i if i < 7 else None for i in range(8)}}
        record = codec.encode(schema, row)
        self.assertEqual(record[:2], b"\x00\x01")
        self.assertEqual(codec.decode(schema, record), row)
        self.assertEqual(codec.decode(schema, record, derived={"dobro": lambda r: 2 * r["id"]}),
                         dict(row, dobro=-10))

    def test_invalid_record_and_slot_offsets(self):
        schema = Schema("amostra", (Field("id", "VARCHAR"),), "id")
        record = bytearray(codec.encode(schema, {"id": "á"}))
        record[1] = 1
        with self.assertRaises(ValueError):
            codec.decode(schema, bytes(record))
        data = bytearray(BLOCK_SIZE)
        page.initialize(data)
        page.insert(data, b"abc")
        page.SLOT.pack_into(data, page.HEADER.size, 2, 3)
        with self.assertRaises(ValueError):
            page.read(data, 0)
        with self.assertRaises(IndexError):
            page.read(data, 1)

    def test_page_full_and_record_too_large(self):
        data = bytearray(BLOCK_SIZE)
        page.initialize(data)
        with self.assertRaises(ValueError):
            page.insert(data, b"a" * (page.MAX_RECORD_SIZE + 1))
        page.insert(data, b"a" * page.MAX_RECORD_SIZE)
        with self.assertRaises(page.PageFullError):
            page.insert(data, b"b")

    def test_lazy_compaction_reserves_deleted_slot(self):
        data = bytearray(BLOCK_SIZE)
        page.initialize(data)
        for value in (b"a", b"b", b"c"):
            page.insert(data, value * 1100)
        minimum = page.header(data)[2]
        page.delete(data, 1)
        self.assertEqual(page.header(data)[2], minimum)
        self.assertEqual(page.insert(data, b"d" * 1500), 3)
        self.assertEqual(page.read(data, 0), b"a" * 1100)
        self.assertEqual(page.read(data, 2), b"c" * 1100)
        self.assertEqual(page.read(data, 3), b"d" * 1500)
        with self.assertRaises(KeyError):
            page.read(data, 1)


class HeapTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = tmp.name
        self.directory = directory
        self.context = self.make_context()
        self.schema = Schema("alunos", (
            Field("id", "INT"),
            Field("nome", "VARCHAR", nullable=True),
        ), "id")
        self.table = heap.create(self.context, "alunos.cbd", self.schema)

    def make_context(self, pool_size=100):
        files = FileManager(self.directory)
        self.addCleanup(files.close_all)
        return StorageContext(files, BufferPoolManager(files, pool_size))

    def test_reopen_catalog_heap_and_reuse_free_space(self):
        first, removed, third = [heap.insert(self.table, {"id": i, "nome": "á" * 550})
                                 for i in range(3)]
        heap.delete(self.table, removed)
        spec = IndexSpec("nome.idx", "nome", False, True)
        catalog.register(self.context, catalog.CatalogEntry(
            self.schema, "alunos.cbd", "heap", None, (spec,),
        ))
        heap.close(self.table)

        reopened = self.make_context()
        table = heap.open_relation(reopened, "alunos")
        self.assertEqual(table.schema, self.schema)
        self.assertEqual(catalog.lookup(reopened, "alunos").indexes, (spec,))
        self.assertEqual(heap.stats(table).record_count, 2)
        new = heap.insert(table, {"id": 3, "nome": "x" * 1500})
        self.assertEqual(new, RID(first.block_id, 3))
        for rid in (first, third, new):
            self.assertEqual(heap.fetch(table, rid)["id"], rid.slot_num)
        with self.assertRaises(KeyError):
            heap.fetch(table, removed)
        with self.assertRaises(IndexError):
            heap.fetch(table, RID(1, 0))
        self.assertEqual(heap.stats(table).data_blocks, 1)
        self.assertEqual(heap.stats(table).allocated_bytes, 3 * BLOCK_SIZE)

    def test_scan_and_predicates_match_sqlite_and_release_pins(self):
        rows = [(i, None if i % 3 == 0 else ("a" if i % 2 == 0 else "z") * 1400)
                for i in range(20)]
        for ident, name in rows:
            heap.insert(self.table, {"id": ident, "nome": name})

        path = heap.open_scan(self.table, "nome")
        self.assertGreater(path.descriptor.data_blocks, 1)
        self.context.files.reset_counters()
        self.context.buffer.reset_metrics()
        for _ in range(2):
            with path.scan() as blocks:
                self.assertCountEqual(
                    [(item.row["id"], item.row["nome"]) for block in blocks for item in block],
                    rows,
                )
        self.assertEqual(self.context.buffer.get_metrics().requests,
                         2 * path.descriptor.data_blocks)

        low, high = "a" * 1400, "z" * 1400
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE alunos (id INTEGER, nome TEXT)")
        db.executemany("INSERT INTO alunos VALUES (?, ?)", rows)
        with path.equal(low) as cursor:
            self.assertCountEqual([item.row["id"] for item in cursor], [
                row[0] for row in db.execute("SELECT id FROM alunos WHERE nome = ?", (low,))
            ])
        with path.between(Bounds(low, high, False, True)) as cursor:
            self.assertCountEqual([item.row["id"] for item in cursor], [
                row[0] for row in db.execute("SELECT id FROM alunos WHERE nome > ? AND nome <= ?",
                                             (low, high))
            ])
        with path.between(Bounds()) as cursor:
            next(cursor)
        self.assertEqual(self.context.buffer.get_metrics().pinned_count_current, 0)
        with self.assertRaisesRegex(RuntimeError, "interrompido"):
            with path.scan() as blocks:
                next(blocks)
                raise RuntimeError("interrompido")
        self.assertEqual(self.context.buffer.get_metrics().pinned_count_current, 0)

    def test_empty_scan_reorganize_and_record_overflow(self):
        path = heap.open_scan(self.table, "id")
        with path.scan() as blocks:
            self.assertEqual(list(blocks), [])
        with self.assertRaises(ValueError):
            heap.insert(self.table, {"id": 1, "nome": "é" * 2200})
        self.assertEqual(path.descriptor.data_blocks, 0)
        first = heap.insert(self.table, {"id": 1, "nome": None})
        second = heap.insert(self.table, {"id": 2, "nome": ""})
        heap.delete(self.table, first)
        heap.reorganize(self.table)
        self.assertEqual(heap.fetch(self.table, second), {"id": 2, "nome": ""})
        self.assertEqual(heap.stats(self.table).record_count, 1)

    def test_directory_expands_with_eviction_and_reopens(self):
        row = {"id": 1, "nome": "x" * 4000}
        rids = [heap.insert(self.table, row) for _ in range(2050)]
        self.assertEqual(rids[2047], RID(2049, 0))
        self.assertEqual(rids[2048], RID(2051, 0))
        heap.delete(self.table, rids[2048])
        heap.close(self.table)

        reopened = self.make_context(4)
        table = heap.open_relation(reopened, "alunos")
        self.assertEqual(heap.open_scan(table, "id").descriptor.data_blocks, 2050)
        reused = heap.insert(table, row)
        self.assertEqual(reused, RID(2051, 1))
        self.assertEqual(heap.fetch(table, rids[-1]), row)
        with self.assertRaises(KeyError):
            heap.fetch(table, rids[2048])
        footprint = heap.stats(table)
        self.assertEqual((footprint.data_blocks, footprint.directory_blocks), (2050, 2))
        self.assertEqual(footprint.record_count, 2050)
        self.assertEqual(reopened.buffer.get_metrics().pinned_count_current, 0)

    def test_buffer_exhaustion_leaves_directory_and_rids_consistent(self):
        heap.close(self.table)
        context = self.make_context(4)
        table = heap.open_relation(context, "alunos")
        row = {"id": 1, "nome": "x" * 4000}
        first = heap.insert(table, row)
        with context.buffer.pin_guard(table.file_id, first.block_id, PageType.DATA):
            with self.assertRaises(BufferPoolFullError):
                heap.insert(table, row)
        path = heap.open_scan(table, "id")
        self.assertEqual(path.descriptor.data_blocks, 1)
        self.assertEqual(heap.stats(table).reserved_data_blocks, 1)
        second = heap.insert(table, row)
        self.assertEqual(second, RID(first.block_id + 1, 0))
        with context.buffer.pin_guard(catalog.CATALOG_FILE, 1, PageType.CATALOG):
            with self.assertRaises(BufferPoolFullError):
                heap.delete(table, second)
        self.assertEqual(heap.fetch(table, second), row)
        self.assertEqual(heap.stats(table).reserved_data_blocks, 0)
        self.assertEqual(heap.stats(table).record_count, 2)

    def test_catalog_entry_spans_more_than_one_block(self):
        schema = Schema("larga", tuple(Field(f"campo_{i:04d}", "INT") for i in range(150)),
                        "campo_0000")
        entry = catalog.CatalogEntry(schema, "larga.cbd", "hash", "campo_0000", ())
        catalog.register(self.context, entry)
        reopened = self.make_context(4)
        self.assertEqual(catalog.lookup(reopened, "larga"), entry)
        self.assertEqual(catalog.lookup(reopened, "alunos").schema, self.schema)
        with self.assertRaises(KeyError):
            catalog.lookup(reopened, "ausente")

    def test_secondary_maintenance_dispatches_changes_and_relocations(self):
        btree = IndexSpec("nomes.idx", "nome", False, True)
        hash_index = IndexSpec("ids.idx", "id", True, True)
        self.context.files.create_file(btree.file_id, FILE_TYPE_BTREE)
        self.context.files.create_file(hash_index.file_id, FILE_TYPE_HASH)
        entry = catalog.CatalogEntry(self.schema, self.table.file_id, "heap", None,
                                     (btree, hash_index))
        old, removed = RID(9, 8), RID(9, 1)
        current = heap.insert(self.table, {"id": 2, "nome": "Bél"})
        with (
            patch.object(maintenance.tree, "insert") as bt_insert,
            patch.object(maintenance.tree, "delete") as bt_delete,
            patch.object(maintenance.buckets, "insert") as ht_insert,
            patch.object(maintenance.buckets, "delete") as ht_delete,
        ):
            maintenance.update_indexes(self.table, entry, Mutation(removed, ((old, current),)),
                                       {"id": 1, "nome": None}, None)
            bt_delete.assert_called_once_with(self.table, btree, "Bél", old)
            bt_insert.assert_called_once_with(self.table, btree, "Bél", current)
            self.assertEqual(ht_delete.call_count, 2)
            ht_delete.assert_any_call(self.table, hash_index, 1, removed)
            ht_delete.assert_any_call(self.table, hash_index, 2, old)
            ht_insert.assert_called_once_with(self.table, hash_index, 2, current)

    def test_secondary_maintenance_compensates_completed_calls_after_failure(self):
        btree = IndexSpec("nomes.idx", "nome", False, True)
        hash_index = IndexSpec("ids.idx", "id", True, True)
        self.context.files.create_file(btree.file_id, FILE_TYPE_BTREE)
        self.context.files.create_file(hash_index.file_id, FILE_TYPE_HASH)
        entry = catalog.CatalogEntry(self.schema, self.table.file_id, "heap", None,
                                     (btree, hash_index))
        rid = RID(2, 0)
        with (
            patch.object(maintenance.tree, "insert") as bt_insert,
            patch.object(maintenance.tree, "delete") as bt_delete,
            patch.object(maintenance.buckets, "insert", side_effect=ValueError("duplicata")),
        ):
            with self.assertRaisesRegex(ValueError, "duplicata"):
                maintenance.update_indexes(self.table, entry, Mutation(rid), None,
                                           {"id": 1, "nome": "Ana"})
            bt_insert.assert_called_once_with(self.table, btree, "Ana", rid)
            bt_delete.assert_called_once_with(self.table, btree, "Ana", rid)
