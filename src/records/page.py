"""Operações sobre os bytes de uma página já fixada pelo chamador."""
from struct import Struct

from src.storage.constants import BLOCK_SIZE, NO_BLOCK

HEADER = Struct("<HHHHII")
SLOT = Struct("<HH")
TOMBSTONE_OFFSET = 0xFFFF
HEAP_PAGE_TYPE = 1
MAX_RECORD_SIZE = BLOCK_SIZE - HEADER.size - SLOT.size


class PageFullError(ValueError):
    """A página não comporta outro slot e o registro."""


def initialize(
    page: bytearray,
    page_type: int = HEAP_PAGE_TYPE,
    *,
    previous: int = NO_BLOCK,
    next_block: int = NO_BLOCK,
) -> None:
    """Inicializa uma página de 4 KiB, inclusive quando reutilizada por um índice."""
    if len(page) != BLOCK_SIZE or not page_type:
        raise ValueError("bloco ou tipo inválido para slotted page")
    page[:] = bytes(BLOCK_SIZE)
    HEADER.pack_into(page, 0, page_type, 0, BLOCK_SIZE, BLOCK_SIZE - HEADER.size,
                     next_block, previous)


def header(page: bytearray) -> tuple[int, int, int, int, int, int]:
    """Valida e devolve tipo, slots, início dos registros, espaço e enlaces."""
    if len(page) != BLOCK_SIZE:
        raise ValueError("slotted page deve ter 4096 bytes")
    info = HEADER.unpack_from(page)
    kind, slots, offset, free, _, _ = info
    directory_end = HEADER.size + slots * SLOT.size
    if not kind or not directory_end <= offset <= BLOCK_SIZE:
        raise ValueError("cabeçalho de slotted page inválido")
    if not offset - directory_end <= free <= BLOCK_SIZE - directory_end:
        raise ValueError("contagem de bytes livres inválida")
    return info


def available(page: bytearray) -> int:
    """Maior comprimento inserível, incluindo eventual espaço fragmentado."""
    return max(0, header(page)[3] - SLOT.size)


def _slot_location(slot: int, slots: int) -> int:
    if not 0 <= slot < slots:
        raise IndexError(f"slot fora da página: {slot}")
    return HEADER.size + slot * SLOT.size


def _extent(page: bytearray, location: int, minimum: int) -> tuple[int, int]:
    offset, size = SLOT.unpack_from(page, location)
    if offset == TOMBSTONE_OFFSET and size == 0:
        raise KeyError(f"slot removido: {(location - HEADER.size) // SLOT.size}")
    if size == 0 or offset < minimum or offset + size > BLOCK_SIZE:
        raise ValueError("offset ou comprimento de slot inválido")
    return offset, size


def insert(page: bytearray, record: bytes) -> int:
    """Reserva espaço contíguo e devolve o número do novo slot."""
    if not 0 < len(record) <= MAX_RECORD_SIZE:
        raise ValueError("comprimento de registro incompatível com uma página")
    kind, slots, offset, free, next_block, previous = header(page)
    required = SLOT.size + len(record)
    if free < required:
        raise PageFullError("espaço insuficiente na página")
    directory_end = HEADER.size + slots * SLOT.size
    if offset - directory_end < required:
        compact(page)
        offset = header(page)[2]
    offset -= len(record)
    page[offset:offset + len(record)] = record
    SLOT.pack_into(page, directory_end, offset, len(record))
    HEADER.pack_into(page, 0, kind, slots + 1, offset, free - required, next_block, previous)
    return slots


def read(page: bytearray, slot: int) -> bytes:
    """Localiza e valida um slot vivo antes de copiar seus bytes."""
    _, slots, minimum, _, _, _ = header(page)
    offset, size = _extent(page, _slot_location(slot, slots), minimum)
    return bytes(page[offset:offset + size])


def delete(page: bytearray, slot: int) -> None:
    """Marca o slot como removido, preservando o identificador."""
    kind, slots, minimum, free, next_block, previous = header(page)
    location = _slot_location(slot, slots)
    _, size = _extent(page, location, minimum)
    if free + size > BLOCK_SIZE - HEADER.size - slots * SLOT.size:
        raise ValueError("contagem de bytes livres incompatível com o slot")
    SLOT.pack_into(page, location, TOMBSTONE_OFFSET, 0)
    HEADER.pack_into(page, 0, kind, slots, minimum, free + size, next_block, previous)


def compact(page: bytearray) -> None:
    """Reúne o espaço livre sem renumerar os slots vivos."""
    kind, slots, minimum, free, next_block, previous = header(page)
    live = []
    for slot in range(slots):
        location = _slot_location(slot, slots)
        try:
            offset, size = _extent(page, location, minimum)
        except KeyError:
            continue
        live.append((offset, size, location))
    live.sort()
    directory_end = HEADER.size + slots * SLOT.size
    start = minimum
    used = 0
    for offset, size, _ in live:
        if offset < start:
            raise ValueError("slots sobrepostos")
        start = offset + size
        used += size
    if BLOCK_SIZE - directory_end - used != free:
        raise ValueError("contagem de bytes livres incompatível com os slots")

    records = bytes(page[minimum:])
    page[directory_end:] = bytes(BLOCK_SIZE - directory_end)
    end = BLOCK_SIZE
    for offset, size, location in reversed(live):
        end -= size
        start = offset - minimum
        page[end:end + size] = records[start:start + size]
        SLOT.pack_into(page, location, end, size)
    HEADER.pack_into(page, 0, kind, slots, end, free, next_block, previous)
