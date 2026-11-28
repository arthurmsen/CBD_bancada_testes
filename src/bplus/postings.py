"""Listas de RIDs armazenadas nas folhas secundárias e em blocos de overflow."""
from bisect import bisect_left
from dataclasses import dataclass
from struct import Struct

from src.contracts import RID
from src.records.page import MAX_RECORD_SIZE
from src.storage.constants import BLOCK_SIZE, NO_BLOCK

from .pages import Edit, OVERFLOW, Pages, RID_BYTES

_POSTING = Struct("<HI")
_OVERFLOW = Struct("<HHI")
OVERFLOW_CAPACITY = (BLOCK_SIZE - _OVERFLOW.size) // RID_BYTES.size


@dataclass(frozen=True)
class Posting:
    key: bytes
    inline: tuple[RID, ...]
    head: int = NO_BLOCK

    @property
    def capacity(self) -> int:
        space = MAX_RECORD_SIZE - _POSTING.size - len(self.key)
        if space < 0:
            raise ValueError("chave secundária grande demais para a folha")
        return space // RID_BYTES.size

    def encode(self) -> bytes:
        return (_POSTING.pack(len(self.key), self.head) + self.key
                + b"".join(RID_BYTES.pack(*rid) for rid in self.inline))

    @classmethod
    def decode(cls, data: bytes):
        key_end, head = _posting_header(data)
        inline = tuple(RID(*item) for item in RID_BYTES.iter_unpack(data[key_end:]))
        posting = cls(data[_POSTING.size:key_end], inline, head)
        if len(inline) > posting.capacity or (not inline and head == NO_BLOCK):
            raise ValueError("quantidade inválida de RIDs na folha")
        return posting


def _posting_header(data: bytes) -> tuple[int, int]:
    if len(data) < _POSTING.size:
        raise ValueError("lista de RIDs truncada")
    size, head = _POSTING.unpack_from(data)
    end = _POSTING.size + size
    if end > len(data) or (len(data) - end) % RID_BYTES.size:
        raise ValueError("comprimento inválido em lista de RIDs")
    return end, head


def key_bytes(data: bytes) -> bytes:
    end, _ = _posting_header(data)
    return data[_POSTING.size:end]

def _image(rids: tuple[RID, ...], following: int) -> bytearray:
    data = bytearray(BLOCK_SIZE)
    _OVERFLOW.pack_into(data, 0, OVERFLOW, len(rids), following)
    for offset, rid in enumerate(rids, start=0):
        RID_BYTES.pack_into(data, _OVERFLOW.size + offset * RID_BYTES.size, *rid)
    return data


def _chain(reader: Edit | Pages, start: int):
    seen = set()
    block = start
    while block != NO_BLOCK:
        if block in seen:
            raise ValueError("ciclo na lista de overflow B+")
        seen.add(block)
        data = reader.read(block)
        kind, count, following = _OVERFLOW.unpack_from(data)
        if kind != OVERFLOW or not 0 < count <= OVERFLOW_CAPACITY:
            raise ValueError("página de overflow B+ inválida")
        end = _OVERFLOW.size + count * RID_BYTES.size
        rids = tuple(RID(*item) for item in RID_BYTES.iter_unpack(data[_OVERFLOW.size:end]))
        yield block, rids, following
        block = following


def references(pages: Pages, posting: Posting):
    yield from posting.inline
    for _, rids, _ in _chain(pages, posting.head):
        yield from rids


def overflow_blocks(pages: Pages, posting: Posting):
    for block, rids, _ in _chain(pages, posting.head):
        yield block, len(rids)


def build(edit: Edit, key: bytes, rids: tuple[RID, ...]) -> Posting:
    capacity = Posting(key, ()).capacity
    start = NO_BLOCK
    for end in range(len(rids), capacity, -OVERFLOW_CAPACITY):
        block = edit.allocate()
        chunk = rids[max(capacity, end - OVERFLOW_CAPACITY):end]
        edit.images[block] = _image(chunk, start)
        start = block
    return Posting(key, rids[:capacity], start)


def add(edit: Edit, posting: Posting, rid: RID) -> Posting:
    inline, head = posting.inline, posting.head
    at = bisect_left(inline, rid)
    if at < len(inline) and inline[at] == rid:
        raise ValueError(f"RID já indexado: {rid}")
    if len(inline) < posting.capacity:
        return Posting(posting.key, inline[:at] + (rid,) + inline[at:], head)
    if at < len(inline):
        rid, inline = inline[-1], inline[:at] + (rid,) + inline[at:-1]
    tail = None
    for block, rids, following in _chain(edit, head):
        if rid <= rids[-1] or following == NO_BLOCK:
            tail = block, rids, following
            break
    if tail is None:
        head = edit.allocate()
        edit.images[head] = _image((rid,), NO_BLOCK)
    else:
        block, rids, following = tail
        at = bisect_left(rids, rid)
        if at < len(rids) and rids[at] == rid:
            raise ValueError(f"RID já indexado: {rid}")
        rids = rids[:at] + (rid,) + rids[at:]
        if len(rids) > OVERFLOW_CAPACITY:
            right = edit.allocate()
            cut = OVERFLOW_CAPACITY if at == OVERFLOW_CAPACITY else len(rids) // 2
            edit.images[right] = _image(rids[cut:], following)
            rids, following = rids[:cut], right
        edit.images[block] = _image(rids, following)
    return Posting(posting.key, inline, head)

def remove(edit: Edit, posting: Posting, rid: RID) -> Posting | None:
    inline, head = posting.inline, posting.head
    if rid in inline:
        inline = tuple(item for item in inline if item != rid)
        if head != NO_BLOCK:
            block, rids, following = next(_chain(edit, head))
            inline += (rids[0],)
            if len(rids) == 1:
                edit.retire(block)
                head = following
            else:
                edit.images[block] = _image(rids[1:], following)
        return Posting(posting.key, inline, head) if inline else None
    previous = None
    for block, rids, following in _chain(edit, head):
        if rid in rids:
            if len(rids) > 1:
                edit.images[block] = _image(tuple(item for item in rids if item != rid), following)
            else:
                edit.retire(block)
                if previous is None:
                    head = following
                else:
                    old_block, old_rids = previous
                    edit.images[old_block] = _image(old_rids, following)
            return Posting(posting.key, inline, head) if inline or head != NO_BLOCK else None
        previous = block, rids
    raise KeyError(rid)
