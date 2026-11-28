"""Arquivo heap e diretório de espaço livre."""
from src.contracts import AccessPath, RID, RelationFile, Row


def insert(table: RelationFile, row: Row) -> RID:
    """Escolher uma página pelo espaço livre e devolver o RID da tupla inserida."""
    raise NotImplementedError("Frente 1: inserção no heap")


def fetch(table: RelationFile, rid: RID) -> Row:
    """Resolver um RID para os índices secundários usando o buffer."""
    raise NotImplementedError("Frente 1: leitura por RID")


def delete(table: RelationFile, rid: RID) -> None:
    """Aplicar tombstone e atualizar o diretório de espaço livre."""
    raise NotImplementedError("Frente 1: remoção no heap")


def open_scan(table: RelationFile, field: str) -> AccessPath:
    """Construir o caminho sem índice para seleção ou junção pelo campo indicado."""
    raise NotImplementedError("Frente 1: caminho de varredura")
