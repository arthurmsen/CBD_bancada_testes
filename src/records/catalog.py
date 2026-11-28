"""Catálogo persistente de esquemas e caminhos físicos."""
import json
from dataclasses import asdict, dataclass
from struct import Struct

from src.buffer import PageType
from src.contracts import Field, IndexSpec, Organization, Schema, StorageContext
from src.storage.constants import BLOCK_SIZE, NO_BLOCK

CATALOG_FILE = "catalog.cbd"
_ENTRY = Struct("<4sII")
_MAGIC = b"CAT1"


@dataclass(frozen=True)
class CatalogEntry:
    schema: Schema
    data_file: str
    organization: Organization
    organization_field: str | None
    indexes: tuple[IndexSpec, ...]


def register(context: StorageContext, entry: CatalogEntry) -> None:
    """Anexa a versão da entrada e publica seu bloco inicial no descritor."""
    payload = json.dumps(asdict(entry), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    files, buffer = context.files, context.buffer
    try:
        handle = files.open_file(CATALOG_FILE)
    except FileNotFoundError:
        files.create_file(CATALOG_FILE)
        handle = files.open_file(CATALOG_FILE)
    file_id = handle.file_id
    old_root = handle.header.root_block_id
    data = _ENTRY.pack(_MAGIC, old_root, len(payload)) + payload

    # As versões são imutáveis. A raiz só muda após gravar todos os seus blocos.
    first = handle.header.total_blocks
    for offset in range(0, len(data), BLOCK_SIZE):
        block = files.allocate_block(file_id)
        with buffer.pin_guard(file_id, block, PageType.CATALOG) as guard:
            guard.data[:] = data[offset:offset + BLOCK_SIZE].ljust(BLOCK_SIZE, b"\x00")
            guard.set_dirty()
        buffer.force_page(file_id, block)
    files.update_header_metadata(file_id, root_block_id=first)


def lookup(context: StorageContext, relation: str) -> CatalogEntry:
    """Recupera a versão mais recente dos metadados da relação."""
    try:
        handle = context.files.open_file(CATALOG_FILE)
    except FileNotFoundError as exc:
        raise KeyError(relation) from exc

    block = handle.header.root_block_id
    upper_bound = handle.header.total_blocks
    while block != NO_BLOCK:
        if not 0 < block < upper_bound:
            raise ValueError("enlace inválido no catálogo")
        with context.buffer.pin_guard(handle.file_id, block, PageType.CATALOG) as guard:
            magic, previous, size = _ENTRY.unpack_from(guard.data)
            if magic != _MAGIC or not 0 < size <= (upper_bound - block) * BLOCK_SIZE - _ENTRY.size:
                raise ValueError("entrada de catálogo inválida")
            payload = bytearray(guard.data[_ENTRY.size:_ENTRY.size + size])
        for overflow in range(block + 1, block + (size + _ENTRY.size - 1) // BLOCK_SIZE + 1):
            with context.buffer.pin_guard(handle.file_id, overflow, PageType.CATALOG) as guard:
                payload.extend(guard.data[:size - len(payload)])
        entry = json.loads(payload)
        schema = entry["schema"]
        if schema["relation"] == relation:
            return CatalogEntry(
                Schema(relation, tuple(Field(**field) for field in schema["fields"]),
                       schema["primary_key"]),
                entry["data_file"],
                entry["organization"],
                entry["organization_field"],
                tuple(IndexSpec(**spec) for spec in entry["indexes"]),
            )
        upper_bound, block = block, previous
    raise KeyError(relation)
