"""Natural join mestre–detalhe da frente 4."""
from collections.abc import Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from typing import Sequence

from src.contracts import AccessPath, Located, Row, Schema
from src.operators.work import Workspace
from src.records import codec, page


@dataclass
class JoinStats:
    """Escolha da relação externa e trabalho observado durante a execução."""

    outer_relation: str = ""
    outer_blocks: int = 0
    inner_blocks: int = 0
    inner_scans: int = 0
    peak_outer_frames: int = 0


def _join_block(
    frames: list[tuple[bytearray, int]],
    inner_rows: Sequence[Located],
    outer_schema: Schema,
    common: tuple[str, ...],
    detail_only: tuple[str, ...],
    master_is_outer: bool,
) -> Iterator[Row]:
    for frame, slots in frames:
        for slot in range(slots):
            outer_row = codec.decode(outer_schema, page.read(frame, slot))
            for located in inner_rows:
                inner_row = located.row
                if all(outer_row[name] is not None and outer_row[name] == inner_row[name]
                       for name in common):
                    left, right = (outer_row, inner_row) if master_is_outer else (inner_row, outer_row)
                    yield {**left, **{name: right[name] for name in detail_only}}


def block_nested_loop(
    master: AccessPath,
    detail: AccessPath,
    key: str,
    work: Workspace,
    *,
    stats: JoinStats | None = None,
) -> Iterator[Row]:
    """Junta PK e FK em lotes da menor relação e transmite uma saída por vez."""
    master_desc, detail_desc = master.descriptor, detail.descriptor
    detail_fields = {field.name for field in detail_desc.schema.fields}
    master_fields = {field.name for field in master_desc.schema.fields}
    if key not in master_fields & detail_fields:
        raise ValueError(f"chave ausente em um dos esquemas: {key}")
    common = (key,) + tuple(
        field.name for field in master_desc.schema.fields if field.name != key and field.name in detail_fields
    )
    detail_only = tuple(field.name for field in detail_desc.schema.fields if field.name not in common)

    master_is_outer = master_desc.data_blocks <= detail_desc.data_blocks
    outer, inner = (master, detail) if master_is_outer else (detail, master)
    outer_desc, inner_desc = (master_desc, detail_desc) if master_is_outer else (detail_desc, master_desc)
    if stats is not None:
        stats.outer_relation = outer_desc.schema.relation
        stats.outer_blocks = outer_desc.data_blocks
        stats.inner_blocks = inner_desc.data_blocks
        stats.inner_scans = stats.peak_outer_frames = 0
    if not outer_desc.data_blocks:
        return

    buffer = work.context.buffer
    # Um bloco interno é lido por vez e a saída é transmitida ao consumidor.
    batch_size = min(work.frames, buffer.work_capacity, 20) - 2
    if batch_size < 1:
        raise ValueError("o BNLJ requer pelo menos três frames de trabalho")
    outer_schema = outer_desc.schema
    with outer.scan() as outer_blocks:
        while True:
            with ExitStack() as batch:
                frames = []
                for _ in range(batch_size):
                    rows = next(outer_blocks, None)
                    if rows is None:
                        break
                    frame = batch.enter_context(buffer.reserve_work_page())
                    page.initialize(frame)
                    for located in rows:
                        page.insert(frame, codec.encode(outer_schema, located.row))
                    frames.append((frame, len(rows)))
                if not frames:
                    return
                if stats is not None:
                    stats.inner_scans += 1
                    stats.peak_outer_frames = max(stats.peak_outer_frames, len(frames))
                with inner.scan() as inner_blocks:
                    for inner_rows in inner_blocks:
                        yield from _join_block(frames, inner_rows, outer_schema, common, detail_only, master_is_outer)
