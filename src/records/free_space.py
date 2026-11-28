"""Diretório em disco e seleção por capacidade para o heap."""
from collections import OrderedDict
from contextlib import contextmanager
from struct import Struct
from weakref import WeakKeyDictionary

from src.buffer import PageType
from src.contracts import RelationFile
from src.storage.constants import BLOCK_SIZE, NO_BLOCK

from .page import MAX_RECORD_SIZE

DIRECTORY_ROOT = 1
_CAPACITY = Struct("<H")
_ENTRIES = BLOCK_SIZE // _CAPACITY.size
_STRIDE = _ENTRIES + 1


def directory_block_count(total_blocks: int) -> int:
    return (total_blocks - 1 + _STRIDE - 1) // _STRIDE


def is_data_block(block: int, total_blocks: int) -> bool:
    return DIRECTORY_ROOT < block < total_blocks and (block - DIRECTORY_ROOT) % _STRIDE != 0


def _position(block: int) -> tuple[int, int]:
    group, entry = divmod(block - DIRECTORY_ROOT, _STRIDE)
    return DIRECTORY_ROOT + group * _STRIDE, (entry - 1) * _CAPACITY.size


class FreeSpace:
    """Balde por capacidade exata e um bitmap de capacidades com candidatos."""

    def __init__(self) -> None:
        self.buckets: dict[int, OrderedDict[int, None]] = {}
        self.bitmap = 0

    def add(self, block: int, capacity: int) -> None:
        if capacity:
            if capacity not in self.buckets:
                self.buckets[capacity] = OrderedDict()
            self.buckets[capacity][block] = None
            self.bitmap |= 1 << capacity

    def choose(self, required: int) -> int | None:
        candidates = self.bitmap >> required
        if not candidates:
            return None
        capacity = required + (candidates & -candidates).bit_length() - 1
        return next(iter(self.buckets[capacity]))

    def replace(self, block: int, old: int, new: int) -> None:
        if old == new:
            return
        if old:
            bucket = self.buckets[old]
            del bucket[block]
            if not bucket:
                del self.buckets[old]
                self.bitmap &= ~(1 << old)
        self.add(block, new)


# Uma reabertura pelo FileManager cria uma nova alça e invalida a visão anterior.
_open_directories = WeakKeyDictionary()


def get(table: RelationFile) -> FreeSpace:
    context = table.context
    handle = context.files.open_file(table.file_id)
    space = _open_directories.get(handle)
    if space is None:
        space = FreeSpace()
        for directory in range(DIRECTORY_ROOT, handle.header.total_blocks, _STRIDE):
            entries = min(_ENTRIES, handle.header.total_blocks - directory - 1)
            with context.buffer.pin_guard(table.file_id, directory, PageType.CATALOG) as guard:
                for entry in range(entries):
                    capacity = _CAPACITY.unpack_from(guard.data, entry * _CAPACITY.size)[0]
                    if capacity > MAX_RECORD_SIZE:
                        raise ValueError("capacidade inválida no diretório do heap")
                    space.add(directory + entry + 1, capacity)
        _open_directories[handle] = space
    return space


def allocate(table: RelationFile) -> int:
    """Reserva a próxima página de dados e a extensão de diretório, se couber."""
    files = table.context.files
    header = files.get_header(table.file_id)
    block = 2 if header.last_data_blk == NO_BLOCK else header.last_data_blk + 1
    if (block - DIRECTORY_ROOT) % _STRIDE == 0:
        block += 1
    # Se uma tentativa parou antes de publicar o enlace, aproveita a reserva.
    while header.total_blocks <= block:
        files.allocate_block(table.file_id)
    return block


@contextmanager
def edit(table: RelationFile, block: int, old: int, space: FreeSpace):
    """Fixa e valida a entrada antes de permitir a alteração da página de dados."""
    directory, offset = _position(block)
    with table.context.buffer.pin_guard(table.file_id, directory, PageType.CATALOG) as guard:
        if _CAPACITY.unpack_from(guard.data, offset)[0] != old:
            raise ValueError("diretório incompatível com o espaço livre da página")

        def set_capacity(new: int) -> None:
            if old != new:
                space.replace(block, old, new)
                _CAPACITY.pack_into(guard.data, offset, new)
                guard.set_dirty()

        yield set_capacity
