"""Junção por particionamento externo e tabela hash paginada em memória."""
from collections.abc import Iterator
from contextlib import ExitStack, closing, contextmanager
from hashlib import blake2s
from struct import Struct

from src.contracts import AccessPath, Row, Scalar
from src.operators.work import ExternalJoinStats, JoinColumns, TemporaryRelation, Workspace, _Operation, path_rows
from src.records import codec, page
from src.storage.constants import BLOCK_SIZE

_BUCKETS = 256
_HEAD = Struct("<H")
_NODE = Struct("<HHH")  # página fixada, slot e próximo nó
_HEAD_BYTES = _BUCKETS * _HEAD.size
_FIRST_FRAME_NODES = (BLOCK_SIZE - _HEAD_BYTES) // _NODE.size
_FRAME_NODES = BLOCK_SIZE // _NODE.size
_NUMBER_HASH = Struct("<q")


def _hash_value(value: Scalar, seed: bytes) -> int:
    if isinstance(value, str):
        data = b"s" + value.encode("utf-8")
    else:
        # Valores numéricos iguais, incluindo 0 e -0.0, têm o mesmo hash.
        data = b"n" + _NUMBER_HASH.pack(hash(value))
    return int.from_bytes(blake2s(data, digest_size=4, person=seed).digest(), "little")


class _HashTable:
    """Cabeças e nós são armazenados em frames WORK reservados pelo operador."""

    def __init__(self, data: bytearray):
        self.frames = [data]
        self.count = 0

    @property
    def full(self) -> bool:
        return self.count == _FIRST_FRAME_NODES + (len(self.frames) - 1) * _FRAME_NODES

    def _node(self, index: int) -> tuple[bytearray, int]:
        if index < _FIRST_FRAME_NODES:
            return self.frames[0], _HEAD_BYTES + index * _NODE.size
        frame, offset = divmod(index - _FIRST_FRAME_NODES, _FRAME_NODES)
        return self.frames[frame + 1], offset * _NODE.size

    def add(self, value: Scalar, frame: int, slot: int) -> None:
        head_offset = self._head_offset(value)
        heads = self.frames[0]
        previous = _HEAD.unpack_from(heads, head_offset)[0]
        data, offset = self._node(self.count)
        _NODE.pack_into(data, offset, frame, slot, previous)
        self.count += 1
        _HEAD.pack_into(heads, head_offset, self.count)

    @staticmethod
    def _head_offset(value: Scalar) -> int:
        return _HEAD.size * (_hash_value(value, b"join-h2") % _BUCKETS)

    def candidates(self, value: Scalar) -> Iterator[tuple[int, int]]:
        node = _HEAD.unpack_from(self.frames[0], self._head_offset(value))[0]
        while node:
            frame, slot, node = _NODE.unpack_from(*self._node(node - 1))
            yield frame, slot


def _partition(path: AccessPath, key: str, count: int, operation: _Operation) -> list[TemporaryRelation]:
    schema = path.descriptor.schema
    partitions = [operation.temporary(schema) for _ in range(count)]
    with ExitStack() as stack, closing(path_rows(path)) as rows:
        writers = [stack.enter_context(part.writer()) for part in partitions]
        for row in rows:
            value = row[key]
            if value is not None and value == value:
                bucket = _hash_value(value, b"join-h1") % count
                writers[bucket](codec.encode(schema, row))
    for part in partitions:
        part.seal()
    return partitions


@contextmanager
def _build_batch(
    build: TemporaryRelation,
    key: str,
    operation: _Operation,
    block: int,
    slot: int,
):
    # Um frame permanece disponível para sondagem. Os demais acomodam
    # a tabela e as páginas referenciadas por ela.
    with ExitStack() as stack:
        table = _HashTable(stack.enter_context(operation.reserve_page()))
        pages: list[bytearray] = []
        available = operation.work.capacity - 2
        while block <= build.blocks and available:
            if table.full:
                if available == 1:
                    break
                table.frames.append(stack.enter_context(operation.reserve_page()))
                available -= 1
            data, slots = stack.enter_context(build.read_page(block))
            available -= 1
            frame_index = len(pages)
            pages.append(data)
            while slot < slots:
                if table.full:
                    if not available:
                        break
                    table.frames.append(stack.enter_context(operation.reserve_page()))
                    available -= 1
                record = page.read(data, slot)
                value = codec.decode(build.schema, record)[key]
                table.add(value, frame_index, slot)
                slot += 1
            if slot < slots:
                break
            block += 1
            slot = 0
        yield table, pages, block, slot


def _join_pair(
    build: TemporaryRelation,
    probe: TemporaryRelation,
    build_is_master: bool,
    key: str,
    columns: JoinColumns,
    operation: _Operation,
) -> Iterator[Row]:
    stats = operation.stats
    block, slot = 1, 0
    overflow_counted = False
    while block <= build.blocks:
        with _build_batch(build, key, operation, block, slot) as (table, pages, block, slot):
            stats.build_batches += 1
            if block <= build.blocks and not overflow_counted:
                stats.overflow_pairs += 1
                overflow_counted = True
            with closing(probe.records()) as records:
                for record in records:
                    if record.slot == 0:
                        stats.probe_blocks += 1
                    probe_row = codec.decode(probe.schema, record.read())
                    value = probe_row[key]
                    for frame, position in table.candidates(value):
                        build_row = codec.decode(build.schema, page.read(pages[frame], position))
                        master, detail = (build_row, probe_row) if build_is_master else (probe_row, build_row)
                        if columns.matches(master, detail):
                            yield columns.combine(master, detail)


def partition_hash(
    master: AccessPath,
    detail: AccessPath,
    key: str,
    work: Workspace,
    *,
    stats: ExternalJoinStats | None = None,
) -> Iterator[Row]:
    """Particiona em B−1 pares e sonda o lado maior para cada lote do menor."""
    columns = JoinColumns.from_paths(master, detail, key)
    with work.operation("partition_hash", master, detail, stats, minimum_frames=3) as operation:
        count = work.capacity - 1
        operation.stats.partitions = count
        operation.set_phase("partition")
        masters = _partition(master, key, count, operation)
        details = _partition(detail, key, count, operation)
        operation.set_phase("probe")
        for master_part, detail_part in zip(masters, details):
            if not master_part.blocks or not detail_part.blocks:
                operation.stats.empty_pairs += 1
            else:
                build_is_master = master_part.blocks <= detail_part.blocks
                build, probe = (master_part, detail_part) if build_is_master else (detail_part, master_part)
                side = "master" if build_is_master else "detail"
                sides = operation.stats.build_sides
                sides[side] = sides.get(side, 0) + 1
                yield from _join_pair(build, probe, build_is_master, key, columns, operation)
            master_part.close()
            detail_part.close()
