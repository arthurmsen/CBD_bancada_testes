"""Aceite da Frente 5 com SQLite e I/O observado no gerenciador de buffer."""
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path
from random import Random
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from src.buffer import BufferPoolFullError, BufferPoolManager, PageType, ReplacerType
from src.contracts import Descriptor, Field, Located, RID, Schema, StorageContext
from src.operators.partition_hash import partition_hash
from src.operators.sort_merge import sort_merge
from src.operators.work import ExternalJoinStats, Workspace
from src.records import heap
from src.storage import FileManager

MASTER = Schema("master", (
    Field("id", "INT", nullable=True), Field("left_value", "VARCHAR"), Field("tag", "INT", nullable=True),
), "id")
DETAIL = Schema("detail", (
    Field("id", "INT", nullable=True), Field("right_value", "VARCHAR"), Field("tag", "INT", nullable=True),
), "id")


class MemoryPath:
    def __init__(self, schema, rows, *, ordered=False, field="id"):
        self.descriptor = Descriptor(schema, "bplus" if ordered else "heap", field, "scan", ordered, len(rows))
        self.rows = rows
        self.active = 0
        self.opens = 0

    @contextmanager
    def scan(self):
        self.active += 1
        self.opens += 1
        try:
            yield ([Located(RID(i, 0), row)] for i, row in enumerate(self.rows))
        finally:
            self.active -= 1


def master_row(key, text, tag=1):
    return {"id": key, "left_value": text, "tag": tag}


def detail_row(key, text, tag=1):
    return {"id": key, "right_value": text, "tag": tag}


class ExternalJoinTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.files = FileManager(self.folder)
        self.addCleanup(self.files.close_all)
        self.buffer = BufferPoolManager(self.files)
        self.context = StorageContext(self.files, self.buffer)

    def assert_clean(self):
        self.assertFalse(list(self.folder.glob("*.work")))
        self.assertEqual(self.buffer.get_metrics().pinned_count_current, 0)
        self.assertEqual(self.buffer.get_partition_metrics(PageType.WORK).pinned_count_current, 0)
        self.assertFalse(any(frame.page_type == PageType.WORK for frame in self.buffer.frames))

    def assert_sql(self, result, masters, details):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE master (id INTEGER, left_value TEXT, tag INTEGER)")
            db.execute("CREATE TABLE detail (id INTEGER, right_value TEXT, tag INTEGER)")
            db.executemany("INSERT INTO master VALUES (:id, :left_value, :tag)", masters)
            db.executemany("INSERT INTO detail VALUES (:id, :right_value, :tag)", details)
            expected = Counter(db.execute("SELECT id, left_value, tag, right_value FROM master NATURAL JOIN detail"))
        actual = Counter((row["id"], row["left_value"], row["tag"], row["right_value"]) for row in result)
        self.assertEqual(actual, expected)
        self.assertTrue(all(tuple(row) == ("id", "left_value", "tag", "right_value") for row in result))

    def assert_io(self, stats):
        self.assertEqual(stats.temporary_reads, self.files.global_counters.total_reads)
        self.assertEqual(stats.temporary_writes, self.files.global_counters.total_writes)

    def test_temporary_restarts_and_releases_pages_on_exception(self):
        work = Workspace(self.context)
        rows = [master_row(i, "ação" * 550, None) for i in range(5)]
        with self.assertRaisesRegex(RuntimeError, "consumer"):
            with work.temporary(MASTER) as relation:
                with self.assertRaises(ValueError):
                    relation.append(master_row(0, "ação" * 750))
                for row in rows:
                    relation.append(row)
                self.assertEqual(relation.blocks, 5)
                relation.seal()
                for _ in range(2):
                    with relation.scan() as pages:
                        self.assertEqual([row for batch in pages for row in batch], rows)
                with relation.scan() as pages:
                    self.assertEqual(next(pages)[0], rows[0])
                    raise RuntimeError("consumer")
        self.assert_clean()

    def test_temporary_can_retry_block_allocation_after_buffer_exhaustion(self):
        small_buffer = BufferPoolManager(self.files, pool_size=5)
        with Workspace(StorageContext(self.files, small_buffer)).temporary(MASTER) as relation:
            row = master_row(4, "retorno")
            with small_buffer.reserve_work_page():
                with self.assertRaises(BufferPoolFullError):
                    relation.append(row)
            relation.append(row)
            self.assertEqual(relation.blocks, 1)
            with relation.scan() as pages:
                self.assertEqual([row for batch in pages for row in batch], [row])
        self.assertEqual(small_buffer.get_metrics().pinned_count_current, 0)
        self.assertFalse(list(self.folder.glob("*.work")))

    def test_sort_merge_additional_passes_and_natural_join(self):
        rng = Random(5)
        masters = [master_row(i, "é" * 1200) for i in range(45)]
        masters += [master_row(4, "outra"), master_row(None, "nulo")]
        details = [detail_row(i % 48, "x" * 2600) for i in range(85)]
        details += [detail_row(4, "tag diferente", 2), detail_row(4, "tag nula", None)]
        details += [detail_row(None, "nulo")]
        rng.shuffle(masters)
        rng.shuffle(details)

        stats = ExternalJoinStats()
        result = list(sort_merge(MemoryPath(MASTER, masters), MemoryPath(DETAIL, details), "id",
                                 Workspace(self.context, frames=3), stats=stats))
        self.assert_sql(result, masters, details)
        self.assertGreater(min(stats.initial_runs), 2)
        self.assertGreaterEqual(min(stats.merge_passes), 2)
        self.assertGreater(stats.phases["merge_runs"].blocks, 0)
        self.assertGreater(stats.phases["merge_runs"].reads, 0)
        self.assertEqual(stats.peak_work_frames, 3)
        self.assertEqual([row["id"] for row in result], sorted(row["id"] for row in result))
        self.assert_io(stats)
        self.assert_clean()

    def test_sort_merge_reuses_only_the_requested_order(self):
        masters = [master_row(i, str(i)) for i in range(10)]
        details = [detail_row(i, str(100 - i)) for i in reversed(range(10))]
        stats = ExternalJoinStats()
        result = list(sort_merge(
            MemoryPath(MASTER, masters, ordered=True),
            MemoryPath(DETAIL, details, ordered=True, field="right_value"),
            "id", Workspace(self.context), stats=stats,
        ))
        self.assert_sql(result, masters, details)
        self.assertEqual(stats.ordered_inputs, (True, False))
        self.assertEqual(stats.initial_runs, (0, 1))
        result = list(sort_merge(
            MemoryPath(MASTER, masters, ordered=True),
            MemoryPath(DETAIL, list(reversed(details)), ordered=True),
            "id", Workspace(self.context), stats=stats,
        ))
        self.assert_sql(result, masters, details)
        self.assertEqual(stats.ordered_inputs, (True, True))
        self.assertEqual(stats.temporary_blocks, 0)
        self.assertEqual(stats.peak_work_frames, 0)
        self.assert_clean()

    def test_partition_hash_skew_swaps_build_side_and_releases_pins(self):
        masters = [master_row(7, "m" * 3000, 2)] * 40 + [master_row(7, "match")]
        details = [detail_row(7, "d" * 3000, 2)] * 23 + [detail_row(7, "separate", None)]
        self.buffer.set_replacer_type(ReplacerType.MRU)
        stats = ExternalJoinStats()
        result = list(partition_hash(MemoryPath(MASTER, masters), MemoryPath(DETAIL, details), "id",
                                     Workspace(self.context), stats=stats))
        self.assert_sql(result, masters, details)
        self.assertEqual(stats.partitions, 19)
        self.assertEqual(stats.empty_pairs, 18)
        self.assertEqual(stats.build_sides, {"detail": 1})
        self.assertEqual(stats.overflow_pairs, 1)
        self.assertEqual(stats.build_batches, 2)
        self.assertGreater(stats.probe_blocks, len(masters))
        self.assertEqual(stats.peak_work_frames, 20)
        self.assertGreater(stats.phases["partition"].writes, 0)
        self.assertGreater(stats.phases["probe"].reads, 0)
        self.assert_io(stats)
        self.assert_clean()

    def test_partition_hash_handles_multiple_batches_with_small_rows(self):
        masters = [master_row(9, str(i), 2) for i in range(1700)]
        details = [detail_row(9, "d" * 2700, 3) for _ in range(12)] + [detail_row(9, "ok", 2)]
        for budget, expected_overflow in ((5, 1), (20, 0)):
            with self.subTest(budget=budget):
                stats = ExternalJoinStats()
                result = list(partition_hash(MemoryPath(MASTER, masters), MemoryPath(DETAIL, details), "id",
                                             Workspace(self.context, frames=budget), stats=stats))
                self.assert_sql(result, masters, details)
                self.assertEqual(stats.overflow_pairs, expected_overflow)
                self.assertEqual(stats.build_batches > 1, bool(expected_overflow))
                self.assertLessEqual(stats.peak_work_frames, budget)
                self.assert_clean()

    def test_heap_inputs_under_both_policies_and_empty_inputs(self):
        masters = [master_row(i, "m" * 2500) for i in range(48)]
        details = [detail_row(i // 2, "d" * 2500) for i in range(115)]
        physical_master = heap.create(self.context, "master.cbd", MASTER)
        physical_detail = heap.create(self.context, "detail.cbd", DETAIL)
        for row in reversed(masters):
            heap.insert(physical_master, row)
        for row in reversed(details):
            heap.insert(physical_detail, row)
        master_path = heap.open_scan(physical_master, "id")
        detail_path = heap.open_scan(physical_detail, "id")
        for policy in ReplacerType:
            self.buffer.set_replacer_type(policy)
            for operator in (sort_merge, partition_hash):
                with self.subTest(policy=policy, operator=operator.__name__):
                    stats = ExternalJoinStats()
                    self.assert_sql(list(operator(master_path, detail_path, "id", Workspace(self.context),
                                                  stats=stats)), masters, details)
                    self.assertLessEqual(stats.peak_work_frames, 20)
                    self.assertEqual(list(operator(
                        MemoryPath(MASTER, []), detail_path, "id", Workspace(self.context),
                    )), [])
                    self.assert_clean()

    def test_early_close_and_error_release_cursors_and_files(self):
        work = Workspace(self.context)
        for operator in (sort_merge, partition_hash):
            master = MemoryPath(MASTER, [master_row(1, "a")], ordered=True)
            detail = MemoryPath(DETAIL, [detail_row(1, "b")] * 25, ordered=False)
            result = operator(master, detail, "id", work)
            self.assertEqual(next(result)["id"], 1)
            result.close()
            self.assertEqual((master.active, detail.active), (0, 0))
            self.assert_clean()

            broken = MemoryPath(DETAIL, [detail_row(1, "b" * 3000)] * 22 + [{"id": 1}])
            with self.assertRaises(ValueError):
                list(operator(master, broken, "id", Workspace(self.context, frames=4)))
            self.assertEqual((master.active, broken.active), (0, 0))
            self.assert_clean()
