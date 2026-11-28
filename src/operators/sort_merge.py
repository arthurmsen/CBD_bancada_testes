"""Ordenação externa por runs e junção dos fluxos ordenados."""
from collections.abc import Iterator
from contextlib import ExitStack, closing
from dataclasses import dataclass
from heapq import merge
from itertools import chain, groupby
from operator import itemgetter

from src.contracts import AccessPath, Row, Schema
from src.operators.work import (
    ExternalJoinStats, JoinColumns, RecordSlot, TemporaryRelation, Workspace, _Operation, path_rows,
)
from src.records import codec, page


@dataclass(frozen=True, eq=False)
class _SortKey:
    """Referência a uma chave. O heap de merge retém um slot por entrada."""
    record: RecordSlot
    schema: Schema
    key: str

    def __lt__(self, other: "_SortKey") -> bool:
        left = codec.decode(self.schema, self.record.read())[self.key]
        right = codec.decode(other.schema, other.record.read())[other.key]
        return left < right


def _sort_slots(data: bytearray, slots: int, schema: Schema, key: str) -> None:
    """Heapsort no diretório de slots, com os registros nas posições originais."""
    def less(first: int, second: int) -> bool:
        left = _SortKey(RecordSlot(data, first), schema, key)
        right = _SortKey(RecordSlot(data, second), schema, key)
        return left < right

    def swap(first: int, second: int) -> None:
        first_offset = page.HEADER.size + first * page.SLOT.size
        second_offset = page.HEADER.size + second * page.SLOT.size
        saved = page.SLOT.unpack_from(data, first_offset)
        page.SLOT.pack_into(data, first_offset, *page.SLOT.unpack_from(data, second_offset))
        page.SLOT.pack_into(data, second_offset, *saved)

    def sift_down(root: int, end: int) -> None:
        while 2 * root + 1 < end:
            child = 2 * root + 1
            if child + 1 < end and less(child, child + 1):
                child += 1
            if not less(root, child):
                return
            swap(root, child)
            root = child

    for root in reversed(range(slots // 2)):
        sift_down(root, slots)
    for end in reversed(range(1, slots)):
        swap(0, end)
        sift_down(0, end)


def _slots(data: bytearray, count: int) -> Iterator[RecordSlot]:
    for slot in range(count):
        yield RecordSlot(data, slot)


def _materialize(
    inputs: list[Iterator[RecordSlot]], schema: Schema, key: str, operation: _Operation,
) -> TemporaryRelation:
    output = operation.temporary(schema)
    with output.writer() as append:
        for record in merge(*inputs, key=lambda slot: _SortKey(slot, schema, key)):
            append(record.read())
    output.seal()
    return output


def _initial_runs(path: AccessPath, key: str, operation: _Operation) -> Iterator[TemporaryRelation]:
    schema = path.descriptor.schema
    with closing(path_rows(path)) as rows:
        candidates = (row for row in rows if row[key] is not None and row[key] == row[key])
        current = next(candidates, None)
        while current is not None:
            operation.set_phase("run_generation")
            with ExitStack() as frames:
                streams = []
                # O último frame é reservado para gravar a run ordenada.
                for _ in range(operation.work.capacity - 1):
                    if current is None:
                        break
                    data = frames.enter_context(operation.reserve_page())
                    page.initialize(data)
                    slots = 0
                    while current is not None:
                        record = codec.encode(schema, current)
                        if page.available(data) < len(record):
                            del record
                            break
                        page.insert(data, record)
                        del record
                        slots += 1
                        current = next(candidates, None)
                    if not slots:
                        raise ValueError("registro incompatível com a página WORK")
                    _sort_slots(data, slots, schema, key)
                    streams.append(_slots(data, slots))
                output = _materialize(streams, schema, key, operation)
            yield output


def _merge_runs(
    runs: list[tuple[TemporaryRelation, int]], key: str, operation: _Operation,
) -> tuple[TemporaryRelation, int]:
    if len(runs) == 1:
        return runs[0]
    operation.set_phase("merge_runs")
    with ExitStack() as stack:
        scans = [stack.enter_context(closing(run.records())) for run, _ in runs]
        output = _materialize(scans, runs[0][0].schema, key, operation)
    for run, _ in runs:
        run.close()
    return output, max(depth for _, depth in runs) + 1


def _prepare(
    path: AccessPath, key: str, operation: _Operation,
) -> tuple[TemporaryRelation | None, int, int]:
    """Intercala merges durante a carga para limitar os arquivos pendentes."""
    fan_in = operation.work.capacity - 1
    levels: list[list[tuple[TemporaryRelation, int]]] = []
    initial_count = 0
    with closing(_initial_runs(path, key, operation)) as runs:
        for run in runs:
            initial_count += 1
            pending = run, 0
            for level in levels:
                level.append(pending)
                if len(level) < fan_in:
                    break
                pending = _merge_runs(level, key, operation)
                level.clear()
            else:
                levels.append([pending])

    pending = None
    for level in levels:
        if pending is not None:
            level.append(pending)
        if level:
            pending = _merge_runs(level, key, operation)
    if pending is None:
        return None, 0, 0
    return pending[0], initial_count, pending[1]


def _sorted_rows(
    path: AccessPath, ordered: bool, run: TemporaryRelation | None, key: str,
) -> Iterator[Row]:
    if ordered:
        with closing(path_rows(path)) as rows:
            for row in rows:
                if row[key] is not None and row[key] == row[key]:
                    yield row
    elif run is not None:
        with closing(run.records()) as records:
            for record in records:
                yield codec.decode(run.schema, record.read())


def _matching_groups(
    masters: Iterator[Row],
    details: Iterator[Row],
    columns: JoinColumns,
    master_schema: Schema,
    operation: _Operation,
) -> Iterator[Row]:
    first = next(masters)
    second = next(masters, None)
    if second is None:
        for detail in details:
            if columns.matches(first, detail):
                yield columns.combine(first, detail)
        return

    # Se o caminho mestre contiver duplicatas, o produto preserva as
    # ocorrências dos dois lados sem reter um grupo inteiro em memória.
    group = operation.temporary(master_schema)
    with group.writer() as append:
        for master in chain((first, second), masters):
            append(codec.encode(master_schema, master))
    group.seal()
    for detail in details:
        with closing(group.records()) as records:
            for record in records:
                master = codec.decode(master_schema, record.read())
                if columns.matches(master, detail):
                    yield columns.combine(master, detail)
    group.close()


def sort_merge(
    master: AccessPath,
    detail: AccessPath,
    key: str,
    work: Workspace,
    *,
    stats: ExternalJoinStats | None = None,
) -> Iterator[Row]:
    """Reusa ordenação anunciada no campo da junção e intercala runs externas."""
    columns = JoinColumns.from_paths(master, detail, key)
    master_desc, detail_desc = master.descriptor, detail.descriptor
    ordered = (
        master_desc.ordered and master_desc.field == key,
        detail_desc.ordered and detail_desc.field == key,
    )
    with work.operation("sort_merge", master, detail, stats, minimum_frames=3) as operation:
        operation.stats.ordered_inputs = ordered
        left, left_runs, left_passes = (None, 0, 0) if ordered[0] else _prepare(master, key, operation)
        right, right_runs, right_passes = (None, 0, 0) if ordered[1] else _prepare(detail, key, operation)
        operation.stats.initial_runs = left_runs, right_runs
        operation.stats.merge_passes = left_passes, right_passes

        operation.set_phase("join")
        with (
            closing(_sorted_rows(master, ordered[0], left, key)) as masters,
            closing(_sorted_rows(detail, ordered[1], right, key)) as details,
        ):
            left_groups = groupby(masters, key=itemgetter(key))
            right_groups = groupby(details, key=itemgetter(key))
            left_group = next(left_groups, None)
            right_group = next(right_groups, None)
            while left_group is not None and right_group is not None:
                if left_group[0] < right_group[0]:
                    left_group = next(left_groups, None)
                elif right_group[0] < left_group[0]:
                    right_group = next(right_groups, None)
                else:
                    yield from _matching_groups(
                        left_group[1], right_group[1], columns, master_desc.schema, operation,
                    )
                    left_group = next(left_groups, None)
                    right_group = next(right_groups, None)
