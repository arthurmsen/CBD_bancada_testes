"""Suíte de testes de estresse e auditoria arquitetural (Guardrails §7)."""
import ast
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from src.bplus import tree
from src.buffer import BufferPoolManager, PageType, ReplacerType
from src.contracts import Bounds, Field, IndexSpec, Mutation, RelationFile, Schema, StorageContext
from src.hash_index import buckets
from src.operators import nested_loop, partition_hash, sort_merge, work
from src.records import heap, page
from src.records.catalog import CatalogEntry
from src.records.maintenance import update_indexes
from src.storage import FileManager
from src.storage.constants import FILE_TYPE_BTREE, FILE_TYPE_HASH


class StressAndGuardrailTests(unittest.TestCase):
    """Testes de estresse sob pressão de buffer e auditoria dos 7 guardrails."""

    def test_guardrail_no_buffer_pool_bypass_in_upper_layers(self):
        """Invariante 2 (§7): camadas acima do BufferPoolManager não acessam disco diretamente."""
        src_root = Path(__file__).resolve().parent.parent / "src"
        forbidden_calls = {"open", "read_block", "write_block"}
        checked_dirs = ("records", "bplus", "hash_index", "operators")
        violations = []
        for subdir in checked_dirs:
            for pyfile in sorted((src_root / subdir).rglob("*.py")):
                parsed = ast.parse(pyfile.read_text(encoding="utf-8"), filename=str(pyfile))
                for node in ast.walk(parsed):
                    if isinstance(node, ast.Call):
                        name = None
                        if isinstance(node.func, ast.Name):
                            name = node.func.id
                        elif isinstance(node.func, ast.Attribute):
                            name = node.func.attr
                        if name in forbidden_calls:
                            violations.append(f"{pyfile.relative_to(src_root)}:{node.lineno}:{name}")
        self.assertEqual(violations, [], f"Bypass do BufferPoolManager detectado: {violations}")

    def test_heap_stress_600_ops_all_four_policies(self):
        """Estresse de 600 inserções, remoções, compactação e reabertura nas 4 políticas."""
        schema = Schema(
            "estresse_heap",
            (
                Field("id", "INT"),
                Field("grupo", "INT"),
                Field("payload", "VARCHAR", nullable=True),
            ),
            "id",
        )
        for policy in ReplacerType:
            with self.subTest(policy=policy.value), TemporaryDirectory() as tmp:
                rng = Random(480)
                files = FileManager(tmp)
                try:
                    bp = BufferPoolManager(files, pool_size=20, replacer_type=policy)
                    ctx = StorageContext(files, bp)
                    table = heap.create(ctx, "heap_stress.cbd", schema)
                    live = {}
                    removed_rids = []
                    for i in range(600):
                        row = {
                            "id": i,
                            "grupo": i % 17,
                            "payload": None if i % 11 == 0 else f"reg-{i}-" + ("x" * rng.randint(40, 260)),
                        }
                        rid = heap.insert(table, row)
                        live[rid] = row
                        if i >= 10 and i % 3 == 0:
                            victim = next(iter(live))
                            heap.delete(table, victim)
                            del live[victim]
                            removed_rids.append(victim)

                    heap.reorganize(table)
                    bp.flush_all()
                    self.assertEqual(bp.get_metrics().pinned_count_current, 0)
                    heap.close(table)

                    # Reabertura com novo buffer pool frio
                    bp2 = BufferPoolManager(files, pool_size=20, replacer_type=policy)
                    ctx2 = StorageContext(files, bp2)
                    reopened = heap.open_relation(ctx2, "estresse_heap")
                    self.assertEqual(len(live), 404)
                    for rid, expected in live.items():
                        self.assertEqual(heap.fetch(reopened, rid), expected)
                    for dead in removed_rids[:40]:
                        with self.assertRaises(KeyError):
                            heap.fetch(reopened, dead)
                    self.assertEqual(bp2.get_metrics().pinned_count_current, 0)
                finally:
                    files.close_all()

    def test_bplus_stress_primary_and_secondary_all_four_policies(self):
        """Estresse de 500 inserções e remoções em B+ primária + secundária sob 4 políticas."""
        schema = Schema(
            "estresse_bplus",
            (Field("id", "INT"), Field("nota", "INT"), Field("texto", "VARCHAR")),
            "id",
        )
        for policy in ReplacerType:
            with self.subTest(policy=policy.value), TemporaryDirectory() as tmp:
                rng = Random(99)
                files = FileManager(tmp)
                try:
                    bp = BufferPoolManager(files, pool_size=25, replacer_type=policy)
                    ctx = StorageContext(files, bp)
                    files.create_file("prim.bplus", FILE_TYPE_BTREE)
                    files.open_file("prim.bplus")
                    files.create_file("sec.bplus", FILE_TYPE_BTREE)
                    files.open_file("sec.bplus")
                    table = RelationFile(ctx, "prim.bplus", schema)
                    primary = IndexSpec("prim.bplus", "id", True, False)
                    secondary = IndexSpec("sec.bplus", "nota", False, True)
                    entry = CatalogEntry(schema, "prim.bplus", "bplus", "id", (secondary,))

                    expected = {}
                    keys = list(range(500))
                    rng.shuffle(keys)
                    for idx, key in enumerate(keys):
                        row = {"id": key, "nota": key % 25, "texto": f"aluno-{key}-" + ("a" * 80)}
                        mut = tree.insert(table, primary, key, row)
                        update_indexes(table, entry, mut, None, row)
                        expected[key] = row
                        if idx >= 50 and idx % 2 == 0:
                            drop_key = next(iter(expected))
                            with tree.open_path(table, primary).equal(drop_key) as cur:
                                loc = next(cur)
                            del_mut = tree.delete(table, primary, drop_key, loc.rid)
                            update_indexes(table, entry, del_mut, loc.row, None)
                            del expected[drop_key]

                    bp.flush_all()
                    self.assertEqual(bp.get_metrics().pinned_count_current, 0)

                    # Conferência de faixa na B+ secundária contra modelo em memória
                    with tree.open_path(table, secondary).between(Bounds(low=5, high=12)) as cur:
                        got = [loc.row for loc in cur]
                    want = [row for row in expected.values() if 5 <= row["nota"] <= 12]
                    self.assertCountEqual(got, want)
                    self.assertEqual(bp.get_metrics().pinned_count_current, 0)
                finally:
                    files.close_all()

    def test_hash_stress_seed23_deep_overflow_all_four_policies(self):
        """Estresse de Hash estático com colisões profundas, overflow e remoção na cauda."""
        schema = Schema(
            "estresse_hash",
            (Field("id", "INT"), Field("chave", "INT"), Field("dados", "VARCHAR")),
            "id",
        )
        for policy in ReplacerType:
            with self.subTest(policy=policy.value), TemporaryDirectory() as tmp:
                rng = Random(23)
                files = FileManager(tmp)
                try:
                    bp = BufferPoolManager(files, pool_size=25, replacer_type=policy)
                    ctx = StorageContext(files, bp)
                    files.create_file("dados.hash", FILE_TYPE_HASH)
                    files.open_file("dados.hash")
                    table = RelationFile(ctx, "dados.hash", schema)
                    spec = IndexSpec("dados.hash", "chave", False, False)
                    # Apenas 7 baldes para forçar cadeias profundas de overflow
                    buckets.create(table, spec, buckets=7, seed=23)

                    live = {}
                    for i in range(420):
                        row = {"id": i, "chave": rng.randint(0, 30), "dados": "h" * rng.randint(120, 240)}
                        rid = buckets.insert(table, spec, row["chave"], row)
                        live[rid] = row
                        if i >= 20 and i % 4 == 0:
                            victim_rid = next(iter(live))
                            victim_row = live.pop(victim_rid)
                            buckets.delete(table, spec, victim_row["chave"], victim_rid)

                    bp.flush_all()
                    st = buckets.stats(table, spec)
                    self.assertGreater(st.overflow_blocks, 10)
                    self.assertEqual(st.record_count, len(live))

                    # Verifica busca pontual em todas as chaves presentes
                    path = buckets.open_path(table, spec)
                    for target_key in (0, 15, 30):
                        with path.equal(target_key) as cur:
                            got = [loc.row for loc in cur]
                        want = [r for r in live.values() if r["chave"] == target_key]
                        self.assertCountEqual(got, want)
                    self.assertEqual(bp.get_metrics().pinned_count_current, 0)
                finally:
                    files.close_all()

    def test_joins_stress_skew_and_strict_work_quota_all_four_policies(self):
        """Estresse de BNLJ, Sort-Merge e Partition-Hash com skew e validação contra SQLite."""
        master_schema = Schema(
            "mestre", (Field("k", "INT"), Field("m_txt", "VARCHAR")), "k"
        )
        detail_schema = Schema(
            "detalhe", (Field("d_id", "INT"), Field("k", "INT"), Field("d_txt", "VARCHAR")), "d_id"
        )
        rng = Random(2026)
        master_rows = [{"k": i, "m_txt": f"m{i}-" + ("M" * 180)} for i in range(1, 121)]
        # Skew intencional: 40% das tuplas de detalhe apontam para k=7
        detail_rows = [
            {
                "d_id": i,
                "k": 7 if i % 5 < 2 else rng.randint(1, 120),
                "d_txt": f"d{i}-" + ("D" * 180),
            }
            for i in range(1, 361)
        ]

        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE mestre (k INTEGER, m_txt TEXT)")
            db.execute("CREATE TABLE detalhe (d_id INTEGER, k INTEGER, d_txt TEXT)")
            db.executemany("INSERT INTO mestre VALUES (?, ?)", ((r["k"], r["m_txt"]) for r in master_rows))
            db.executemany("INSERT INTO detalhe VALUES (?, ?, ?)", ((r["d_id"], r["k"], r["d_txt"]) for r in detail_rows))
            db.row_factory = sqlite3.Row
            expected = [dict(r) for r in db.execute("SELECT * FROM mestre NATURAL JOIN detalhe").fetchall()]

        for policy in ReplacerType:
            with self.subTest(policy=policy.value), TemporaryDirectory() as tmp:
                files = FileManager(tmp)
                try:
                    bp = BufferPoolManager(files, pool_size=40, replacer_type=policy)
                    ctx = StorageContext(files, bp)
                    m_tbl = heap.create(ctx, "mestre.cbd", master_schema)
                    d_tbl = heap.create(ctx, "detalhe.cbd", detail_schema)
                    for row in master_rows:
                        heap.insert(m_tbl, row)
                    for row in detail_rows:
                        heap.insert(d_tbl, row)
                    bp.flush_all()

                    m_path = heap.open_scan(m_tbl, "k")
                    d_path = heap.open_scan(d_tbl, "k")
                    ws = work.Workspace(ctx, frames=bp.work_capacity)

                    bnlj_stats = nested_loop.JoinStats()
                    got_bnlj = list(nested_loop.block_nested_loop(m_path, d_path, "k", ws, stats=bnlj_stats))
                    self.assertCountEqual(got_bnlj, expected)
                    self.assertLessEqual(bnlj_stats.peak_outer_frames, bp.work_capacity - 2)
                    self.assertEqual(bp.get_metrics().pinned_count_current, 0)

                    smj_stats = work.ExternalJoinStats()
                    got_smj = list(sort_merge.sort_merge(m_path, d_path, "k", ws, stats=smj_stats))
                    self.assertCountEqual(got_smj, expected)
                    self.assertLessEqual(smj_stats.peak_work_frames, bp.work_capacity)
                    self.assertEqual(bp.get_metrics().pinned_count_current, 0)

                    phj_stats = work.ExternalJoinStats()
                    got_phj = list(partition_hash.partition_hash(m_path, d_path, "k", ws, stats=phj_stats))
                    self.assertCountEqual(got_phj, expected)
                    self.assertLessEqual(phj_stats.peak_work_frames, bp.work_capacity)
                    self.assertEqual(bp.get_metrics().pinned_count_current, 0)
                finally:
                    files.close_all()

    def test_slotted_page_fuzz_bounds_and_compaction_integrity(self):
        """Guardrail 7 (§7): fuzzing de inserções, deleções e compactações sem corromper offsets."""
        rng = Random(77)
        buf = bytearray(4096)
        page.initialize(buf)
        live = {}
        for step in range(300):
            if live and rng.random() < 0.45:
                slot = rng.choice(list(live))
                page.delete(buf, slot)
                del live[slot]
            else:
                payload = bytes([step % 251]) * rng.randint(16, 220)
                try:
                    slot = page.insert(buf, payload)
                    live[slot] = payload
                except page.PageFullError:
                    page.compact(buf)
            for slot, expected in live.items():
                self.assertEqual(page.read(buf, slot), expected)


if __name__ == "__main__":
    unittest.main()
