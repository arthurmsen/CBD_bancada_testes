"""Hash estático em disco com baldes de 4 KiB e overflow encadeado."""
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from math import isnan
from pathlib import Path
from struct import Struct

from src.buffer import PageType, PRIORITY_INDEX_INTERNAL, PRIORITY_INDEX_LEAF
from src.contracts import (
    AccessPath, Bounds, Descriptor, IndexSpec, Located, RID, RelationFile, Row, Scalar, Schema,
)
from src.records import codec, heap, page
from src.storage.constants import BLOCK_SIZE, FILE_TYPE_HASH, FILE_TYPE_HEAP, NO_BLOCK

_MASK32 = 0xFFFFFFFF
_PRIMARY_BUCKET = 3
_SECONDARY_BUCKET = 4
_DIRECTORY = Struct("<4s4I")  # assinatura, número de baldes, semente, campo, flags
_BLOCK_ID = Struct("<I")
_REFERENCE = Struct("<II")
_DIRECTORY_CAPACITY = (BLOCK_SIZE - _DIRECTORY.size) // _BLOCK_ID.size
DEFAULT_SEED = 0
TARGET_LOAD_FACTOR = 0.75


def _rotate32(value: int, bits: int) -> int:
    return ((value << bits) | (value >> (32 - bits))) & _MASK32


def _mix_word(word: int) -> int:
    word = (word * 0xCC9E2D51) & _MASK32
    return (_rotate32(word, 15) * 0x1B873593) & _MASK32


def murmur32(key_bytes: bytes, seed: int) -> int:
    """Calcula MurmurHash3 x86_32 e devolve o resultado sem sinal."""
    value = seed & _MASK32
    whole_words = len(key_bytes) & ~3
    for offset in range(0, whole_words, 4):
        value ^= _mix_word(_BLOCK_ID.unpack_from(key_bytes, offset)[0])
        value = (_rotate32(value, 13) * 5 + 0xE6546B64) & _MASK32
    if whole_words < len(key_bytes):
        value ^= _mix_word(int.from_bytes(key_bytes[whole_words:], "little"))
    value ^= len(key_bytes)
    value ^= value >> 16
    value = (value * 0x85EBCA6B) & _MASK32
    value ^= value >> 13
    value = (value * 0xC2B2AE35) & _MASK32
    return value ^ (value >> 16)


def _directory_blocks(buckets: int) -> int:
    return (buckets + _DIRECTORY_CAPACITY - 1) // _DIRECTORY_CAPACITY


@dataclass(frozen=True)
class HashStats:
    bucket_count: int
    seed: int
    directory_blocks: int
    overflow_blocks: int
    max_overflow: int
    record_count: int
    used_bytes: int

    @property
    def data_blocks(self) -> int:
        return self.bucket_count + self.overflow_blocks

    @property
    def average_overflow(self) -> float:
        return self.overflow_blocks / self.bucket_count

    @property
    def load_factor(self) -> float:
        """Ocupação total em relação à capacidade inicial dos baldes."""
        return self.used_bytes / (self.bucket_count * (BLOCK_SIZE - page.HEADER.size))


class _HashFile:
    def __init__(self, table: RelationFile, spec: IndexSpec) -> None:
        self.table = table
        self.spec = spec
        self.files = table.context.files
        self.buffer = table.context.buffer
        self.file_id = str((self.files.base_directory / spec.file_id).resolve())
        index_header = self.files.get_header(self.file_id)
        if index_header.file_type != FILE_TYPE_HASH:
            raise ValueError("arquivo incompatível com hash")
        table_header = self.files.get_header(table.file_id)
        if spec.secondary:
            if not spec.unique or table_header.file_type != FILE_TYPE_HEAP:
                raise ValueError("hash secundário exige índice UNIQUE sobre heap")
        elif Path(self.file_id) != (self.files.base_directory / table.file_id).resolve():
            raise ValueError("hash primário deve usar o arquivo da relação")

        for number, field in enumerate(table.schema.fields):
            if field.name == spec.field:
                if field.repeated:
                    raise ValueError("hash exige um campo escalar")
                self.field = field
                self.key_schema = Schema("", (field,), field.name)
                self.field_number = number
                break
        else:
            raise KeyError(spec.field)
        self.flags = int(spec.unique) | (int(spec.secondary) << 1)

    @property
    def header(self):
        return self.files.get_header(self.file_id)

    def pin_directory(self, block: int):
        return self.buffer.pin_guard(
            self.file_id, block, PageType.INDEX, priority=PRIORITY_INDEX_INTERNAL,
        )

    def pin_bucket(self, block: int, *, toss: bool = False):
        return _pin_bucket(self.table, self.file_id, block, toss=toss, secondary=self.spec.secondary)

    def configuration(self) -> tuple[int, int]:
        header = self.header
        if header.root_block_id != 1 or header.total_blocks < 3:
            raise ValueError("hash sem diretório estático inicializado")
        with self.pin_directory(header.root_block_id) as guard:
            magic, count, seed, field, flags = _DIRECTORY.unpack_from(guard.data)
        first = 1 + _directory_blocks(count)
        if (
            magic != b"HSH1" or not count or field != self.field_number or flags != self.flags
            or header.first_data_blk != first
            or not first + count - 1 <= header.last_data_blk < header.total_blocks
        ):
            raise ValueError("diretório hash incompatível com o descritor ou com o índice")
        return count, seed

    def heads(self, first: int, stop: int) -> Iterator[int]:
        """Lê cada página do diretório uma vez por trecho percorrido."""
        while first < stop:
            directory, slot = divmod(first, _DIRECTORY_CAPACITY)
            size = min(stop - first, _DIRECTORY_CAPACITY - slot)
            expected = self.header.first_data_blk + first
            with self.pin_directory(1 + directory) as guard:
                heads = [
                    _BLOCK_ID.unpack_from(guard.data, _DIRECTORY.size + i * _BLOCK_ID.size)[0]
                    for i in range(slot, slot + size)
                ]
            if any(head != expected + offset for offset, head in enumerate(heads)):
                raise ValueError("ponteiro do diretório hash inválido")
            yield from heads
            first += size

    def head_for(self, encoded: bytes, count: int, seed: int) -> int:
        bucket = murmur32(encoded, seed) % count
        return next(self.heads(bucket, bucket + 1))

    def chain(self, head: int, count: int, *, toss: bool = False):
        first_overflow = self.header.first_data_blk + count
        block = head
        while block != NO_BLOCK:
            with self.pin_bucket(block, toss=toss) as (guard, info):
                next_block = info[4]
                if next_block != NO_BLOCK and not (
                    max(block + 1, first_overflow) <= next_block <= self.header.last_data_blk
                ):
                    raise ValueError("ponteiro de overflow hash inválido")
                yield block, guard, info
            block = next_block

    def entries(self, block: int, data: bytearray, slots: int):
        for entry_rid, record in _records(block, data, slots):
            if self.spec.secondary:
                if len(record) <= _REFERENCE.size:
                    raise ValueError("referência hash truncada")
                target = RID(*_REFERENCE.unpack_from(record))
                yield entry_rid, record[_REFERENCE.size:], target
            else:
                row = codec.decode(self.table.schema, record)
                yield entry_rid, self.key(row[self.field.name]), row

    def key(self, key: Scalar | None) -> bytes:
        if key is None and (self.spec.unique or not self.field.nullable):
            raise ValueError("chave nula incompatível com o índice")
        if self.field.kind == "FLOAT" and type(key) in (int, float):
            if isnan(key):
                raise ValueError("NaN não é uma chave hash válida")
            if key == 0:
                key = 0.0
        return codec.encode(self.key_schema, {self.field.name: key})


def _records(block: int, data: bytearray, slots: int) -> Iterator[tuple[RID, bytes]]:
    for slot in range(slots):
        try:
            record = page.read(data, slot)
        except KeyError:
            continue
        yield RID(block, slot), record


def _bucket_guard(table: RelationFile, file_id: str, block: int, secondary: bool, *, toss=False):
    page_type = PageType.INDEX if secondary else PageType.DATA
    priority = PRIORITY_INDEX_LEAF if secondary else None
    return table.context.buffer.pin_guard(
        file_id, block, page_type, toss_immediate=toss, priority=priority,
    )


@contextmanager
def _pin_bucket(table: RelationFile, file_id: str, block: int, *, toss=False, secondary=False):
    kind = _SECONDARY_BUCKET if secondary else _PRIMARY_BUCKET
    with _bucket_guard(table, file_id, block, secondary, toss=toss) as guard:
        info = page.header(guard.data)
        if info[0] != kind or info[5] != NO_BLOCK:
            raise ValueError("página incompatível com balde hash")
        yield guard, info


def create(table: RelationFile, spec: IndexSpec, buckets: int, seed: int = DEFAULT_SEED) -> None:
    """Inicializa um arquivo HASH aberto com diretório estático e baldes vazios."""
    file = _HashFile(table, spec)
    directories = _directory_blocks(buckets)
    first = 1 + directories
    end = first + buckets
    if not 0 < buckets <= _MASK32 or end >= NO_BLOCK or not 0 <= seed <= _MASK32:
        raise ValueError("quantidade de baldes ou semente inválida")
    header = file.header
    if header.root_block_id != NO_BLOCK or header.total_blocks > end or header.free_list_head != NO_BLOCK:
        raise ValueError("a criação exige um arquivo hash ainda não inicializado")
    metadata = _DIRECTORY.pack(b"HSH1", buckets, seed, file.field_number, file.flags)
    for directory in range(directories):
        block = 1 + directory
        if block == file.header.total_blocks:
            file.files.allocate_block(file.file_id)
        with file.pin_directory(block) as guard:
            guard.data[:] = bytes(BLOCK_SIZE)
            guard.data[:_DIRECTORY.size] = metadata
            base = directory * _DIRECTORY_CAPACITY
            for slot in range(min(_DIRECTORY_CAPACITY, buckets - base)):
                _BLOCK_ID.pack_into(
                    guard.data, _DIRECTORY.size + slot * _BLOCK_ID.size, first + base + slot,
                )
            guard.set_dirty()
        file.buffer.force_page(file.file_id, block)

    for block in range(first, end):
        if block == file.header.total_blocks:
            file.files.allocate_block(file.file_id)
        _initialize_bucket(file, block)
        file.buffer.force_page(file.file_id, block)

    file.files.update_header_metadata(
        file.file_id, root_block_id=1, first_data_blk=first, last_data_blk=end - 1,
    )


def _initialize_bucket(file: _HashFile, block: int, record: bytes | None = None) -> int | None:
    secondary = file.spec.secondary
    kind = _SECONDARY_BUCKET if secondary else _PRIMARY_BUCKET
    with _bucket_guard(file.table, file.file_id, block, secondary) as guard:
        page.initialize(guard.data, kind)
        slot = None if record is None else page.insert(guard.data, record)
        guard.set_dirty()
        return slot


def insert(table: RelationFile, spec: IndexSpec, key: Scalar | None, value: Row | RID) -> RID:
    """Insere uma tupla ou referência e devolve o RID físico da entrada hash."""
    file = _HashFile(table, spec)
    encoded = file.key(key)
    if spec.secondary:
        if not isinstance(value, RID) or not (
            0 < value.block_id < NO_BLOCK and 0 <= value.slot_num < BLOCK_SIZE // page.SLOT.size
        ):
            raise ValueError("hash secundário exige um RID válido")
        record = _REFERENCE.pack(*value) + encoded
    else:
        if not isinstance(value, dict) or encoded != file.key(value.get(spec.field)):
            raise ValueError("a chave informada difere da chave da tupla")
        record = codec.encode(table.schema, value)
    if not 0 < len(record) <= page.MAX_RECORD_SIZE:
        raise ValueError("entrada grande demais para um balde hash")

    count, seed = file.configuration()
    head = file.head_for(encoded, count, seed)
    candidate = None
    tail = head
    with closing(file.chain(head, count)) as chain:
        for block, guard, info in chain:
            tail = block
            if spec.unique and any(
                stored == encoded for _, stored, _ in file.entries(block, guard.data, info[1])
            ):
                raise ValueError(f"chave duplicada no hash UNIQUE: {key!r}")
            if candidate is None and page.available(guard.data) >= len(record):
                if not spec.unique:
                    slot = page.insert(guard.data, record)
                    guard.set_dirty()
                    return _finish_insert(file, block, slot)
                candidate = block

    if candidate is not None:
        with file.pin_bucket(candidate) as (guard, _):
            slot = page.insert(guard.data, record)
            guard.set_dirty()
        return _finish_insert(file, candidate, slot)

    # O descritor publica last_data_blk após o enlace da cauda.
    # Uma falha durante a inicialização deixa o último bloco reservado para uso na próxima tentativa.
    overflow = file.header.last_data_blk + 1
    if overflow == file.header.total_blocks:
        allocated = file.files.allocate_block(file.file_id)
        if allocated != overflow:
            raise ValueError("a alocação de overflow deve estender o arquivo hash")
    slot = _initialize_bucket(file, overflow, record)
    with file.pin_bucket(tail) as (guard, info):
        page.HEADER.pack_into(guard.data, 0, *info[:4], overflow, info[5])
        guard.set_dirty()
    return _finish_insert(file, overflow, slot)


def _finish_insert(file: _HashFile, block: int, slot: int) -> RID:
    header = file.header
    file.files.update_header_metadata(
        file.file_id, record_count=header.record_count + 1, last_data_blk=max(header.last_data_blk, block),
    )
    return RID(block, slot)


def delete(table: RelationFile, spec: IndexSpec, key: Scalar | None, rid: RID) -> None:
    """Remove a ocorrência pelo RID da tupla na organização primária."""
    file = _HashFile(table, spec)
    encoded = file.key(key)
    count, seed = file.configuration()
    head = file.head_for(encoded, count, seed)
    with closing(file.chain(head, count)) as chain:
        for block, guard, info in chain:
            if not spec.secondary and rid.block_id != block:
                continue
            for entry_rid, stored, value in file.entries(block, guard.data, info[1]):
                target = value if spec.secondary else entry_rid
                if target == rid and stored == encoded:
                    page.delete(guard.data, entry_rid.slot_num)
                    guard.set_dirty()
                    file.files.update_header_metadata(file.file_id, record_count=file.header.record_count - 1)
                    return
    raise KeyError((key, rid))


def fetch(table: RelationFile, rid: RID) -> Row:
    """Lê a tupla de um RID primário sem percorrer o diretório ou recalcular o hash."""
    header = table.context.files.get_header(table.file_id)
    if header.file_type != FILE_TYPE_HASH or header.root_block_id != 1:
        raise ValueError("arquivo incompatível com hash primário")
    if not header.first_data_blk <= rid.block_id <= header.last_data_blk:
        raise IndexError(f"bloco fora da área de dados do hash: {rid.block_id}")
    with _pin_bucket(table, table.file_id, rid.block_id) as (guard, _):
        return codec.decode(table.schema, page.read(guard.data, rid.slot_num))


class _HashPath:
    def __init__(self, file: _HashFile, count: int, seed: int) -> None:
        self.file = file
        self.count = count
        self.seed = seed
        self.heap_scan = heap.open_scan(file.table, file.spec.field) if file.spec.secondary else None

    @property
    def descriptor(self) -> Descriptor:
        header = self.file.header
        if self.heap_scan is not None:
            origin = self.heap_scan.descriptor
            return Descriptor(origin.schema, "heap", origin.field, "secondary", False, origin.data_blocks)
        return Descriptor(
            self.file.table.schema, "hash", self.file.spec.field, "primary", False,
            header.last_data_blk - header.first_data_blk + 1,
        )

    def _scan(self) -> Iterator[list[Located]]:
        for head in self.file.heads(0, self.count):
            with closing(self.file.chain(head, self.count, toss=True)) as chain:
                for block, guard, info in chain:
                    yield [
                        Located(rid, codec.decode(self.file.table.schema, record))
                        for rid, record in _records(block, guard.data, info[1])
                    ]

    @contextmanager
    def scan(self):
        if self.heap_scan is not None:
            with self.heap_scan.scan() as rows:
                yield rows
        else:
            with closing(self._scan()) as rows:
                yield rows

    def _equal(self, key: Scalar) -> Iterator[Located]:
        if key is None:
            return
        encoded = self.file.key(key)
        head = self.file.head_for(encoded, self.count, self.seed)
        match = None
        with closing(self.file.chain(head, self.count)) as chain:
            for block, guard, info in chain:
                for rid, stored, value in self.file.entries(block, guard.data, info[1]):
                    if stored != encoded:
                        continue
                    if self.file.spec.secondary:
                        match = value
                        break
                    yield Located(rid, value)
                    if self.file.spec.unique:
                        return
                if match is not None:
                    break
        if match is not None:
            row = heap.fetch(self.file.table, match)
            if row[self.file.spec.field] is None or self.file.key(row[self.file.spec.field]) != encoded:
                raise ValueError("referência hash divergente da tupla no heap")
            yield Located(match, row)

    @contextmanager
    def equal(self, key: Scalar):
        with closing(self._equal(key)) as rows:
            yield rows

    def _between(self, bounds: Bounds) -> Iterator[Located]:
        with self.scan() as blocks:
            for block in blocks:
                for located in block:
                    value = located.row[self.file.spec.field]
                    if value is None:
                        continue
                    lower = bounds.low is None or value > bounds.low or (
                        bounds.include_low and value == bounds.low
                    )
                    upper = bounds.high is None or value < bounds.high or (
                        bounds.include_high and value == bounds.high
                    )
                    if lower and upper:
                        yield located

    def between(self, bounds: Bounds):
        if self.heap_scan is not None:
            return self.heap_scan.between(bounds)
        return closing(self._between(bounds))


def open_path(table: RelationFile, spec: IndexSpec) -> AccessPath:
    """Abre igualdade por hash e varredura reiniciável sem ordem garantida."""
    file = _HashFile(table, spec)
    count, seed = file.configuration()
    return _HashPath(file, count, seed)


def stats(table: RelationFile, spec: IndexSpec) -> HashStats:
    """Percorre os baldes para medir ocupação e overflow fora da consulta."""
    file = _HashFile(table, spec)
    count, seed = file.configuration()
    overflow = max_overflow = used = 0
    for head in file.heads(0, count):
        chain_length = 0
        with closing(file.chain(head, count, toss=True)) as chain:
            for _, _, info in chain:
                chain_length += 1
                used += BLOCK_SIZE - page.HEADER.size - info[3]
        overflow += chain_length - 1
        max_overflow = max(max_overflow, chain_length - 1)
    return HashStats(count, seed, _directory_blocks(count), overflow, max_overflow,
                     file.header.record_count, used)
