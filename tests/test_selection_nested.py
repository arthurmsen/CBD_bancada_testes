"""Aceite das seleções e da junção em lotes pelo contrato AccessPath."""
from collections import Counter
from contextlib import closing, contextmanager
from tempfile import TemporaryDirectory
import sqlite3
import unittest

from src.buffer import BufferPoolManager, BufferPoolFullError, PageType, ReplacerType
from src.contracts import Bounds, Descriptor, Field, Located, RID, Schema, StorageContext
from src.operators.nested_loop import JoinStats, block_nested_loop
from src.operators.selection import between, equal
from src.operators.work import Workspace
from src.records import heap
from src.storage import FileManager


class SelectionTests(unittest.TestCase):
    def test_closing_selection_releases_cursor(self):
        """Garantir o fechamento do cursor quando o consumidor interrompe uma seleção."""
        class ExamplePath:
            closed = False

            @contextmanager
            def equal(self, key):
                """Simular um cursor da frente de armazenamento com uma linha conhecida."""
                try:
                    yield iter([Located(RID(1, 0), {"dre": key})])
                finally:
                    self.closed = True

        path = ExamplePath()
        result = equal(path, 123)
        self.assertEqual(next(result), {"dre": 123})
        result.close()
        self.assertTrue(path.closed)

    def test_between_passes_bounds_to_chosen_path_and_releases_on_close(self):
        class SecondaryPath:
            bounds = None
            active = False

            @contextmanager
            def between(self, bounds):
                self.bounds = bounds
                self.active = True
                try:
                    yield iter([Located(RID(2, 1), {"id": 4})])
                finally:
                    self.active = False

        path = SecondaryPath()
        bounds = Bounds(low=3, include_low=False)
        with closing(between(path, bounds)) as rows:
            self.assertEqual(next(rows), {"id": 4})
            self.assertIs(path.bounds, bounds)
            self.assertTrue(path.active)
        self.assertFalse(path.active)


class RestartablePath:
    def __init__(self, schema, blocks, *, fail=False):
        self.descriptor = Descriptor(schema, "heap", "id", "scan", False, len(blocks))
        self.blocks = blocks
        self.fail = fail
        self.opens = self.closes = 0

    @contextmanager
    def scan(self):
        self.opens += 1

        def walk():
            for block_id, rows in enumerate(self.blocks, 1):
                yield [Located(RID(block_id, slot), row) for slot, row in enumerate(rows)]
            if self.fail:
                raise RuntimeError("falha de leitura simulada")

        try:
            yield walk()
        finally:
            self.closes += 1


class PhysicalOperatorTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = tmp.name
        files = FileManager(directory)
        self.addCleanup(files.close_all)
        self.context = StorageContext(files, BufferPoolManager(files))
        self.work = Workspace(self.context)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def load_heap(self, relation, fields, primary_key, rows):
        table = heap.create(self.context, relation + ".cbd", Schema(relation, fields, primary_key))
        for row in rows:
            heap.insert(table, row)
        return table

    def assert_no_pins(self):
        self.assertEqual(self.context.buffer.get_metrics().pinned_count_current, 0)

    def test_heap_selection_matches_sqlite_at_one_and_fifty_percent(self):
        fields = (Field("id", "INT"), Field("grade", "INT"))
        rows = [{"id": i, "grade": i // 2} for i in range(200)]
        relation = self.load_heap("scores", fields, "id", rows)
        self.db.execute("CREATE TABLE scores (id INTEGER PRIMARY KEY, grade INTEGER)")
        self.db.executemany("INSERT INTO scores VALUES (:id, :grade)", rows)
        path = heap.open_scan(relation, "id")
        self.assertEqual(list(equal(path, 17)), [rows[17]])
        self.assertEqual(list(equal(path, 200)), [])
        path = heap.open_scan(relation, "grade")
        for bounds, where, expected_count in (
            (Bounds(high=1, include_high=False), "grade < 1", 2),
            (Bounds(high=49), "grade <= 49", 100),
            (Bounds(low=49, include_low=False), "grade > 49", 100),
            (Bounds(low=99), "grade >= 99", 2),
            (Bounds(low=10, high=11, include_low=False), "grade > 10 AND grade <= 11", 2),
            (Bounds(low=10, high=10, include_high=False), "grade >= 10 AND grade < 10", 0),
        ):
            with self.subTest(where=where):
                actual = Counter((row["id"], row["grade"]) for row in between(path, bounds))
                expected = Counter(self.db.execute("SELECT id, grade FROM scores WHERE " + where))
                self.assertEqual(actual, expected)
                self.assertEqual(actual.total(), expected_count)
        empty = self.load_heap("empty_scores", fields, "id", [])
        self.assertEqual(list(equal(heap.open_scan(empty, "id"), 17)), [])
        self.assertEqual(list(between(heap.open_scan(empty, "grade"), Bounds())), [])
        self.assert_no_pins()

    def test_real_heap_join_matches_sqlite_at_18_and_19_blocks_in_both_roles(self):
        parents_fields = (Field("id", "INT"), Field("parent_data", "VARCHAR"))
        children_fields = (Field("child_id", "INT"), Field("id", "INT", nullable=True),
                           Field("child_data", "VARCHAR"))
        self.db.executescript(
            "CREATE TABLE parents (id INTEGER PRIMARY KEY, parent_data TEXT);"
            "CREATE TABLE children (child_id INTEGER PRIMARY KEY, id INTEGER, child_data TEXT);"
        )
        for parent_count, child_count, policy in (
            (18, 21, ReplacerType.LRU), (19, 21, ReplacerType.MRU),
            (21, 18, ReplacerType.MRU), (21, 19, ReplacerType.LRU),
        ):
            with self.subTest(parent_count=parent_count, child_count=child_count, policy=policy):
                self.context.buffer.set_replacer_type(policy)
                parents = [{"id": i, "parent_data": "p" * 2100} for i in range(parent_count)]
                children = [{"child_id": i, "id": i // 2, "child_data": "c" * 2100}
                            for i in range(child_count)]
                children[-2]["id"] = None
                children[-1]["id"] = 100
                parent_path = heap.open_scan(
                    self.load_heap(f"p{parent_count}_{child_count}", parents_fields, "id", parents), "id"
                )
                child_path = heap.open_scan(
                    self.load_heap(f"c{parent_count}_{child_count}", children_fields, "child_id", children), "id"
                )
                self.assertEqual(parent_path.descriptor.data_blocks, parent_count)
                self.assertEqual(child_path.descriptor.data_blocks, child_count)
                self.db.executescript("DELETE FROM parents; DELETE FROM children;")
                self.db.executemany("INSERT INTO parents VALUES (:id, :parent_data)", parents)
                self.db.executemany("INSERT INTO children VALUES (:child_id, :id, :child_data)", children)

                self.context.buffer.reset_metrics()
                stats = JoinStats()
                result = list(block_nested_loop(parent_path, child_path, "id", self.work, stats=stats))
                expected = self.db.execute(
                    "SELECT id, parent_data, child_id, child_data FROM parents NATURAL JOIN children"
                )
                self.assertEqual(Counter(tuple(row.values()) for row in result), Counter(expected))
                outer, inner = min(parent_count, child_count), max(parent_count, child_count)
                expected_outer = parent_path if outer == parent_count else child_path
                self.assertEqual(stats.outer_relation, expected_outer.descriptor.schema.relation)
                self.assertEqual((stats.outer_blocks, stats.inner_blocks), (outer, inner))
                inner_scans = 1 if outer == 18 else 2
                self.assertEqual(stats.inner_scans, inner_scans)
                self.assertEqual(stats.peak_outer_frames, 18)
                self.assertEqual(self.context.buffer.get_partition_metrics(PageType.DATA).requests,
                                 outer + inner_scans * inner)
                self.assert_no_pins()

    def test_restartable_paths_close_after_result_interruption_and_read_failure(self):
        schema = Schema("test", (Field("id", "INT"),), "id")
        for fail in (False, True):
            with self.subTest(fail=fail):
                outer = RestartablePath(schema, [[{"id": 1}], [{"id": 2}]])
                inner = RestartablePath(schema, [[{"id": 1}], [{"id": 3}]], fail=fail)
                with closing(block_nested_loop(outer, inner, "id", self.work)) as result:
                    self.assertEqual(next(result), {"id": 1})
                    work_metrics = self.context.buffer.get_partition_metrics(PageType.WORK)
                    self.assertEqual(work_metrics.pinned_count_current, 2)
                    if fail:
                        with self.assertRaisesRegex(RuntimeError, "falha de leitura"):
                            next(result)
                self.assertEqual((outer.opens, outer.closes, inner.opens, inner.closes), (1, 1, 1, 1))
                self.assert_no_pins()

    def test_empty_relation_avoids_opening_inputs(self):
        schema = Schema("test", (Field("id", "INT"),), "id")
        empty = RestartablePath(schema, [])
        full = RestartablePath(schema, [[{"id": 1}]])
        self.assertEqual(list(block_nested_loop(full, empty, "id", self.work)), [])
        self.assertEqual((empty.opens, full.opens), (0, 0))

    def test_two_block_budget_restarts_inner_and_checks_all_common_columns(self):
        schema = Schema("test", (Field("id", "INT"), Field("year", "INT", nullable=True)), "id")
        outer = RestartablePath(schema, [[{"id": 1, "year": 2026}], [{"id": 2, "year": 2025}], []])
        inner = RestartablePath(schema, [
            [{"id": 1, "year": 2025}], [{"id": 2, "year": None}],
            [{"id": 1, "year": 2026}], [{"id": 2, "year": 2025}],
        ])
        stats = JoinStats()
        results = block_nested_loop(outer, inner, "id", Workspace(self.context, frames=4), stats=stats)
        self.assertEqual(list(results), [{"id": 1, "year": 2026}, {"id": 2, "year": 2025}])
        self.assertEqual((inner.opens, inner.closes, stats.peak_outer_frames), (2, 2, 2))
        self.assert_no_pins()

    def test_reserved_work_page_blocks_reuse_until_exit(self):
        buffer = BufferPoolManager(self.context.files, pool_size=5)
        with buffer.reserve_work_page() as frame:
            frame[0] = 13
            with self.assertRaises(BufferPoolFullError):
                with buffer.reserve_work_page():
                    self.fail("o frame ocupado não pode ser reservado novamente")
            self.assertEqual(buffer.get_partition_metrics(PageType.WORK).pinned_count_current, 1)
        with buffer.reserve_work_page() as frame:
            self.assertEqual(frame[0], 0)
        self.assertEqual(buffer.get_metrics().pinned_count_current, 0)
