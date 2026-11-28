"""Layout físico e acesso às páginas da árvore B+."""
from dataclasses import dataclass
from struct import Struct

from src.buffer import PageType, PRIORITY_INDEX_INTERNAL, PRIORITY_INDEX_LEAF
from src.contracts import RID, Scalar
from src.records import page
from src.storage.constants import BLOCK_SIZE, NO_BLOCK

PRIMARY_LEAF = 0xB201
SECONDARY_LEAF = 0xB202
BRANCH = 0xB203
OVERFLOW = 0xB204

KIND = Struct("<H")
BRANCH_HEADER = Struct("<HH")
CHILD = Struct("<14sII")
FANOUT = (BLOCK_SIZE - BRANCH_HEADER.size) // CHILD.size
MIN_CHILDREN = (FANOUT + 1) // 2
LEAF_BYTES = BLOCK_SIZE - page.HEADER.size
RID_BYTES = Struct("<IH")
REFERENCE = Struct("<I")


@dataclass(frozen=True)
class Entry:
    key: Scalar | None
    data: bytes
    origin: RID | None = None

    @property
    def space(self) -> int:
        return page.SLOT.size + len(self.data)


@dataclass(frozen=True)
class Child:
    block: int
    leaves: int
    minimum: bytes


def fence(key: bytes, leaf: int) -> bytes:
    if len(key) < 14:
        return bytes([len(key)]) + key.ljust(13, b"\0")
    return b"\xff" + REFERENCE.pack(leaf) + bytes(9)


def children(data: bytearray | bytes) -> list[Child]:
    kind, count = BRANCH_HEADER.unpack_from(data)
    if kind != BRANCH or not 1 <= count <= FANOUT:
        raise ValueError("nó interno B+ inválido")
    items = []
    for slot in range(count):
        minimum, block, leaves = CHILD.unpack_from(data, BRANCH_HEADER.size + slot * CHILD.size)
        items.append(Child(block, leaves, minimum))
    return items


def branch_image(items: list[Child]) -> bytearray:
    data = bytearray(BLOCK_SIZE)
    BRANCH_HEADER.pack_into(data, 0, BRANCH, len(items))
    for slot, item in enumerate(items):
        CHILD.pack_into(data, BRANCH_HEADER.size + slot * CHILD.size,
                        item.minimum, item.block, item.leaves)
    return data


def leaf_image(kind: int, entries: list[Entry], previous: int, following: int) -> bytearray:
    data = bytearray(BLOCK_SIZE)
    page.initialize(data, kind, previous=previous, next_block=following)
    for entry in entries:
        page.insert(data, entry.data)
    return data


def leaf_slots(data: bytearray | bytes, kind: int):
    found, count, _, _, following, previous = page.header(data)
    if found != kind:
        raise ValueError("tipo de folha B+ incompatível com o índice")
    return count, previous, following


class Pages:
    def __init__(self, context, file_id):
        self.files, self.buffer, self.file_id = context.files, context.buffer, file_id

    def pin(self, block: int, *, internal=False, toss=False):
        header = self.header
        if not 0 < block < header.total_blocks:
            raise ValueError(f"bloco B+ fora do arquivo: {block}")
        is_root = block == header.root_block_id
        priority = PRIORITY_INDEX_INTERNAL if internal or is_root else PRIORITY_INDEX_LEAF
        return self.buffer.pin_guard(
            self.file_id, block, PageType.INDEX, toss_immediate=toss, priority=priority,
        )

    @property
    def header(self):
        return self.files.get_header(self.file_id)

    def read(self, block: int, *, internal=False) -> bytearray:
        with self.pin(block, internal=internal) as guard:
            return guard.data.copy()

    def write(self, block: int, data: bytearray, *, internal=False) -> None:
        with self.pin(block, internal=internal) as guard:
            guard.data[:] = data
            guard.set_dirty()


class Edit:
    """Prepara a alteração antes de publicar páginas e o descritor da árvore."""

    def __init__(self, pages: Pages):
        self.pages = pages
        self.first = pages.header.first_data_blk
        self.last = pages.header.last_data_blk
        self.root = pages.header.root_block_id
        self.count = pages.header.record_count
        self.images: dict[int, bytearray] = {}
        self.allocated: list[int] = []
        self.retired: list[int] = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc_type is not None:
            for block in reversed(self.allocated):
                self._free(block)

    def read(self, block: int, *, internal=False) -> bytearray:
        if block in self.images:
            return self.images[block].copy()
        return self.pages.read(block, internal=internal)

    def allocate(self) -> int:
        block = self.pages.files.allocate_block(self.pages.file_id)
        self.allocated.append(block)
        return block

    def retire(self, block: int) -> None:
        self.images.pop(block, None)
        self.retired.append(block)

    def _free(self, block: int) -> None:
        if self.pages.buffer.is_page_resident(self.pages.file_id, block):
            self.pages.write(block, bytearray(BLOCK_SIZE))
            self.pages.buffer.force_page(self.pages.file_id, block)
        self.pages.files.free_block(self.pages.file_id, block)

    def commit(self) -> None:
        pages = self.pages
        installed = {}
        allocated = set(self.allocated)
        old = (pages.header.first_data_blk, pages.header.last_data_blk,
               pages.header.root_block_id, pages.header.record_count)
        update = pages.files.update_header_metadata
        try:
            for block, data in self.images.items():
                internal = KIND.unpack_from(data)[0] == BRANCH or block == self.root
                with pages.pin(block, internal=internal) as guard:
                    if block not in allocated:
                        installed[block] = guard.data.copy()
                    guard.data[:] = data
                    guard.set_dirty()
            update(pages.file_id, self.first, self.last, self.root, self.count)
        except Exception:
            for block, prior in installed.items():
                pages.write(block, prior, internal=KIND.unpack_from(prior)[0] == BRANCH)
            header = pages.header
            if (header.first_data_blk, header.last_data_blk, header.root_block_id,
                    header.record_count) != old:
                update(pages.file_id, *old)
            raise
        self.allocated.clear()
        for block in self.retired:
            self._free(block)
