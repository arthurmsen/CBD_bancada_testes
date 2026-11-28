"""Medições físicas da árvore e de suas listas auxiliares."""
from dataclasses import dataclass

from src.records import page
from src.storage.constants import BLOCK_SIZE, NO_BLOCK

from . import postings
from .pages import BRANCH, FANOUT, KIND, LEAF_BYTES, children, leaf_slots


@dataclass(frozen=True)
class LevelStats:
    blocks: int
    entries: int
    min_entries: int
    max_entries: int
    used: int
    capacity: int

    @property
    def occupancy(self) -> float:
        return self.used / self.capacity


@dataclass(frozen=True)
class BPlusStats:
    record_count: int
    levels: tuple[LevelStats, ...]
    leaf_blocks: int
    overflow_blocks: int
    overflow_rids: int
    total_blocks: int

    @property
    def height(self) -> int:
        return len(self.levels)

    @property
    def fanout(self) -> int:
        return FANOUT

    @property
    def allocated_bytes(self) -> int:
        return self.total_blocks * BLOCK_SIZE

    @property
    def free_blocks(self) -> int:
        return self.total_blocks - 1 - sum(level.blocks for level in self.levels) - self.overflow_blocks


def measure(index) -> BPlusStats:
    header = index.pages.header
    levels = []
    overflow = set()
    overflow_rids = 0
    leaves = 0
    seen = set()
    current = [header.root_block_id] if header.root_block_id != NO_BLOCK else []
    internal = header.root_block_id != header.first_data_blk
    while current:
        following = []
        next_internal = False
        sizes = []
        used = capacity = 0
        for block in current:
            if block in seen:
                raise ValueError("nó B+ referenciado mais de uma vez")
            seen.add(block)
            data = index.pages.read(block, internal=internal)
            if KIND.unpack_from(data)[0] == BRANCH:
                items = children(data)
                following.extend(item.block for item in items)
                sizes.append(len(items))
                used += len(items)
                capacity += FANOUT
                next_internal = items[0].leaves > 1
            else:
                count, _, _ = leaf_slots(data, index.kind)
                leaves += 1
                sizes.append(count)
                used += LEAF_BYTES - page.header(data)[3]
                capacity += LEAF_BYTES
                if index.spec.secondary:
                    for slot in range(count):
                        posting = postings.Posting.decode(page.read(data, slot))
                        for auxiliary, rids in postings.overflow_blocks(index.pages, posting):
                            if auxiliary in overflow:
                                raise ValueError("bloco de overflow compartilhado entre chaves")
                            overflow.add(auxiliary)
                            overflow_rids += rids
        levels.append(LevelStats(len(sizes), sum(sizes), min(sizes), max(sizes), used, capacity))
        current, internal = following, next_internal
    return BPlusStats(header.record_count, tuple(levels), leaves, len(overflow), overflow_rids,
                      header.total_blocks)
