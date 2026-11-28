"""Cursores da B+ e resolução de RIDs na organização que guarda as tuplas."""
from bisect import bisect_left, bisect_right
from contextlib import contextmanager
from itertools import groupby

from src.contracts import Bounds, Descriptor, Located, RID, Scalar
from src.hash_index import buckets
from src.records import codec, heap, page
from src.storage.constants import FILE_TYPE_BTREE, FILE_TYPE_HASH, FILE_TYPE_HEAP, NO_BLOCK

from . import postings, tree
from .pages import BRANCH, KIND, PRIMARY_LEAF, Pages, children, leaf_slots

_ORGANIZATIONS = {FILE_TYPE_HEAP: "heap", FILE_TYPE_BTREE: "bplus", FILE_TYPE_HASH: "hash"}


def _leaf_count(pages: Pages) -> int:
    header = pages.header
    if header.root_block_id == NO_BLOCK:
        return 0
    with pages.pin(header.root_block_id, internal=header.root_block_id != header.first_data_blk) as guard:
        if KIND.unpack_from(guard.data)[0] == BRANCH:
            return sum(item.leaves for item in children(guard.data))
        leaf_slots(guard.data, PRIMARY_LEAF)
        return 1


class BPlusPath:
    def __init__(self, index: tree._Tree):
        self.index = index
        self.table = index.table
        file_type = self.table.context.files.get_header(self.table.file_id).file_type
        self.organization = _ORGANIZATIONS[file_type]
        self._base = {"heap": heap, "bplus": tree, "hash": buckets}[self.organization]

    @property
    def descriptor(self):
        if self.organization == "bplus":
            blocks = _leaf_count(Pages(self.table.context, self.table.file_id))
        elif self.organization == "heap":
            blocks = heap.open_scan(self.table, self.index.spec.field).descriptor.data_blocks
        else:
            blocks = self.table.context.files.get_header(self.table.file_id).total_blocks - 1
        access = "secondary" if self.index.spec.secondary else "primary"
        return Descriptor(self.table.schema, self.organization, self.index.spec.field, access, True, blocks)

    def _decode(self, block, slot, raw):
        if self.index.spec.secondary:
            posting = postings.Posting.decode(raw)
            for rid in postings.references(self.index.pages, posting):
                yield Located(rid, self._base.fetch(self.table, rid))
        else:
            yield Located(RID(block, slot), codec.decode(self.table.schema, raw))

    def _walk(self, bounds: Bounds | None, *, reverse=False):
        index = self.index
        header = index.pages.header
        if bounds is not None and bounds.low is not None:
            low = index.normalize(bounds.low)
            block, _ = index.descend(low, left=bounds.include_low and not index.spec.secondary)
        else:
            block = header.last_data_blk if reverse else header.first_data_blk
            low = None
        high = index.normalize(bounds.high) if bounds is not None else None
        expected = NO_BLOCK if bounds is None else None
        seen = set()
        while block != NO_BLOCK:
            if block in seen:
                raise ValueError("ciclo na cadeia de folhas B+")
            seen.add(block)
            with index.pages.pin(block, toss=True) as guard:
                data = guard.data
                count, previous, following = leaf_slots(data, index.kind)
                if expected is not None and expected != (following if reverse else previous):
                    raise ValueError("enlace inverso inválido na cadeia de folhas B+")
                if bounds is None:
                    far_end = header.first_data_blk if reverse else header.last_data_blk
                    next_leaf = previous if reverse else following
                    if (next_leaf == NO_BLOCK) != (block == far_end):
                        raise ValueError("extremo inválido na cadeia de folhas B+")
                start, stop = 0, count
                if bounds is not None:
                    def key_at(slot):
                        return tree._order(index.read_key(page.read(data, slot)))

                    start_at = bisect_left if low is not None and bounds.include_low else bisect_right
                    start = start_at(range(count), tree._order(low), key=key_at)
                    if high is not None:
                        stop_at = bisect_right if bounds.include_high else bisect_left
                        stop = stop_at(range(count), tree._order(high), key=key_at)
                slots = range(stop - 1, start - 1, -1) if reverse else range(start, stop)
                records = [(slot, page.read(data, slot)) for slot in slots]
            yield block, records
            if stop < count:
                return
            expected, block = block, previous if reverse else following

    def _scan(self, reverse):
        for block, records in self._walk(None, reverse=reverse):
            rows = (row for slot, raw in records for row in self._decode(block, slot, raw))
            if self.index.spec.secondary:
                # Cada lote referencia um bloco de dados, inclusive em listas com overflow.
                for _, batch in groupby(rows, key=lambda row: row.rid.block_id):
                    yield list(batch)
            else:
                yield list(rows)

    @contextmanager
    def scan(self, *, reverse: bool = False):
        """A ordem inversa percorre folhas e chaves do fim para o começo."""
        cursor = self._scan(reverse)
        try:
            yield cursor
        finally:
            cursor.close()

    def _rows(self, bounds):
        for block, records in self._walk(bounds):
            for slot, raw in records:
                yield from self._decode(block, slot, raw)

    @contextmanager
    def between(self, bounds: Bounds):
        cursor = self._rows(bounds)
        try:
            yield cursor
        finally:
            cursor.close()

    def equal(self, key: Scalar):
        if key is None:
            raise ValueError("use limites escalares para igualdade na B+")
        return self.between(Bounds(low=key, high=key))
