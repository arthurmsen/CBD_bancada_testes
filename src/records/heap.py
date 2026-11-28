"""Arquivo heap e seus caminhos de varredura, igualdade e faixa."""
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

from src.contracts import (
    AccessPath, Bounds, Descriptor, Located, RID, RelationFile, Row, Scalar, Schema, StorageContext,
)
from src.storage.constants import BLOCK_SIZE, FILE_TYPE_HEAP, NO_BLOCK
from src.storage.file_header import FileHeader

from . import codec, free_space, page
from .catalog import CATALOG_FILE, CatalogEntry, lookup, register


@dataclass(frozen=True)
class HeapStats:
    record_count: int
    data_blocks: int
    directory_blocks: int
    total_blocks: int
    record_bytes: int
    free_bytes: int
    reserved_data_blocks: int

    @property
    def allocated_bytes(self) -> int:
        return self.total_blocks * BLOCK_SIZE


def create(context: StorageContext, path: str | Path, schema: Schema) -> RelationFile:
    """Cria um heap vazio e registra seu esquema no catálogo."""
    target = (context.files.base_directory / path).resolve()
    catalog = (context.files.base_directory / CATALOG_FILE).resolve()
    if target == catalog or target.exists():
        raise FileExistsError(target)
    try:
        lookup(context, schema.relation)
    except KeyError:
        pass
    else:
        raise FileExistsError(f"relação já cadastrada: {schema.relation}")

    context.files.create_file(path)
    handle = context.files.open_file(path)
    table = RelationFile(context, handle.file_id, schema)
    _initialize_directory(table)
    register(context, CatalogEntry(schema, str(path), "heap", None, ()))
    return table


def open_relation(context: StorageContext, relation: str) -> RelationFile:
    """Reabre pelo nome lógico cadastrado."""
    entry = lookup(context, relation)
    if entry.organization != "heap":
        raise ValueError(f"relação não organizada como heap: {relation}")
    handle = context.files.open_file(entry.data_file)
    table = RelationFile(context, handle.file_id, entry.schema)
    _header(table)
    return table


def close(table: RelationFile) -> None:
    """Persiste as páginas da relação e fecha sua alça."""
    context = table.context
    current = _header(table)
    for block in range(1, current.total_blocks):
        context.buffer.force_page(table.file_id, block)
    context.files.close_file(table.file_id)


def _header(table: RelationFile) -> FileHeader:
    current = table.context.files.get_header(table.file_id)
    if current.file_type != FILE_TYPE_HEAP:
        raise ValueError("arquivo incompatível com heap")
    valid_root = current.root_block_id == free_space.DIRECTORY_ROOT and current.total_blocks > 1
    new_file = current.root_block_id == NO_BLOCK and current.total_blocks == 1
    if not (valid_root or new_file):
        raise ValueError("descritor do diretório de espaço livre inválido")
    if current.first_data_blk == current.last_data_blk == NO_BLOCK:
        return current
    if (
        not free_space.is_data_block(current.first_data_blk, current.total_blocks)
        or not free_space.is_data_block(current.last_data_blk, current.total_blocks)
        or current.first_data_blk > current.last_data_blk
    ):
        raise ValueError("extremos da cadeia de páginas do heap inválidos")
    return current


def _initialize_directory(table: RelationFile) -> None:
    files = table.context.files
    directory = files.allocate_block(table.file_id)
    files.update_header_metadata(table.file_id, root_block_id=directory)


@contextmanager
def _pin_data(table: RelationFile, block: int, *, toss: bool = False):
    current = _header(table)
    if not free_space.is_data_block(block, current.total_blocks):
        raise IndexError(f"bloco fora da área de dados do heap: {block}")
    with table.context.buffer.pin_guard(table.file_id, block, toss_immediate=toss) as guard:
        info = page.header(guard.data)
        if info[0] != page.HEAP_PAGE_TYPE:
            raise ValueError("tipo de página incompatível com heap")
        yield guard, info


def insert(table: RelationFile, row: Row) -> RID:
    """Escolhe uma página pelo espaço livre e devolve o RID inserido."""
    record = codec.encode(table.schema, row)
    if len(record) > page.MAX_RECORD_SIZE:
        raise ValueError("registro grande demais para o heap")
    files, buffer = table.context.files, table.context.buffer
    current = _header(table)
    if current.root_block_id == NO_BLOCK:
        _initialize_directory(table)
    space = free_space.get(table)
    block = space.choose(len(record))
    if block is None:
        previous = current.last_data_blk
        block = free_space.allocate(table)
        with free_space.edit(table, block, 0, space) as set_capacity:
            with buffer.pin_guard(table.file_id, block) as guard:
                page.initialize(guard.data, previous=previous)
                slot = page.insert(guard.data, record)
                new_capacity = page.available(guard.data)
                guard.set_dirty()
            if previous != NO_BLOCK:
                with _pin_data(table, previous) as (guard, info):
                    page.HEADER.pack_into(guard.data, 0, *info[:4], block, info[5])
                    guard.set_dirty()
            set_capacity(new_capacity)
        files.update_header_metadata(
            table.file_id,
            first_data_blk=block if previous == NO_BLOCK else None,
            last_data_blk=block,
            record_count=current.record_count + 1,
        )
    else:
        with _pin_data(table, block) as (guard, _):
            old_capacity = page.available(guard.data)
            with free_space.edit(table, block, old_capacity, space) as set_capacity:
                slot = page.insert(guard.data, record)
                set_capacity(page.available(guard.data))
                guard.set_dirty()
        files.update_header_metadata(table.file_id, record_count=current.record_count + 1)
    return RID(block, slot)


def fetch(table: RelationFile, rid: RID) -> Row:
    """Resolve um RID vivo por meio do buffer."""
    with _pin_data(table, rid.block_id) as (guard, _):
        return codec.decode(table.schema, page.read(guard.data, rid.slot_num))


def delete(table: RelationFile, rid: RID) -> None:
    """Aplica tombstone e devolve o espaço do registro ao diretório."""
    current = _header(table)
    space = free_space.get(table)
    with _pin_data(table, rid.block_id) as (guard, _):
        old_capacity = page.available(guard.data)
        with free_space.edit(table, rid.block_id, old_capacity, space) as set_capacity:
            page.delete(guard.data, rid.slot_num)
            set_capacity(page.available(guard.data))
            guard.set_dirty()
    table.context.files.update_header_metadata(table.file_id, record_count=current.record_count - 1)


def _pages(table: RelationFile):
    current = _header(table)
    block = current.first_data_blk
    previous = NO_BLOCK
    while block != NO_BLOCK:
        with _pin_data(table, block, toss=True) as (guard, info):
            next_block = info[4]
            if (
                info[5] != previous
                or (next_block == NO_BLOCK) != (block == current.last_data_blk)
                or (next_block != NO_BLOCK and not block < next_block <= current.last_data_blk)
            ):
                raise ValueError("encadeamento do heap fora da ordem física")
            yield block, guard, info
        previous, block = block, next_block


def reorganize(table: RelationFile) -> None:
    """Compacta as páginas de dados, mantendo todos os RIDs."""
    with closing(_pages(table)) as pages:
        for _, guard, info in pages:
            _, slots, offset, free, _, _ = info
            if free > offset - page.HEADER.size - slots * page.SLOT.size:
                page.compact(guard.data)
                guard.set_dirty()


def stats(table: RelationFile) -> HeapStats:
    """Mede cardinalidade e ocupação física para a bancada."""
    current = _header(table)
    data_blocks = free_bytes = record_bytes = 0
    with closing(_pages(table)) as pages:
        for _, _, info in pages:
            _, slots, _, free, _, _ = info
            data_blocks += 1
            free_bytes += free
            record_bytes += BLOCK_SIZE - page.HEADER.size - slots * page.SLOT.size - free
    directories = free_space.directory_block_count(current.total_blocks)
    reserved = current.total_blocks - 1 - directories - data_blocks
    return HeapStats(current.record_count, data_blocks, directories, current.total_blocks,
                     record_bytes, free_bytes, reserved)


class _HeapPath:
    def __init__(self, table: RelationFile, field: str) -> None:
        self.table = table
        self.field = field

    @property
    def descriptor(self) -> Descriptor:
        last = _header(self.table).last_data_blk
        end = 1 if last == NO_BLOCK else last + 1
        blocks = end - 1 - free_space.directory_block_count(end)
        return Descriptor(self.table.schema, "heap", self.field, "scan", False, blocks)

    def _scan(self) -> Iterator[list[Located]]:
        with closing(_pages(self.table)) as pages:
            for block, guard, info in pages:
                rows = []
                for slot in range(info[1]):
                    try:
                        record = page.read(guard.data, slot)
                    except KeyError:
                        continue
                    rows.append(Located(RID(block, slot), codec.decode(self.table.schema, record)))
                yield rows

    @contextmanager
    def scan(self):
        cursor = self._scan()
        try:
            yield cursor
        finally:
            cursor.close()

    def equal(self, key: Scalar):
        return self._matching(lambda value: value == key)

    def between(self, bounds: Bounds):
        def in_bounds(value):
            lower = bounds.low is None or value > bounds.low or (
                bounds.include_low and value == bounds.low
            )
            upper = bounds.high is None or value < bounds.high or (
                bounds.include_high and value == bounds.high
            )
            return lower and upper

        return self._matching(in_bounds)

    @contextmanager
    def _matching(self, accepts):
        def filtered(blocks):
            for rows in blocks:
                for located in rows:
                    value = located.row[self.field]
                    if value is not None and accepts(value):
                        yield located

        with self.scan() as blocks:
            cursor = filtered(blocks)
            try:
                yield cursor
            finally:
                cursor.close()


def open_scan(table: RelationFile, field: str) -> AccessPath:
    """Abre um descritor do heap para seleção ou junção no campo indicado."""
    if not any(item.name == field for item in table.schema.fields):
        raise KeyError(field)
    _header(table)
    return _HeapPath(table, field)
