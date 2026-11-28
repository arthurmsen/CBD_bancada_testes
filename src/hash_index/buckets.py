"""Hash estático primário e secundário, com baldes e overflow."""
from src.contracts import AccessPath, IndexSpec, RelationFile, RID, Row, Scalar


def murmur32(key_bytes: bytes, seed: int) -> int:
    """Calcular MurmurHash3 x86 de 32 bits antes da redução ao número de baldes."""
    raise NotImplementedError("Frente 3: função de dispersão")


def create(table: RelationFile, spec: IndexSpec, buckets: int, seed: int) -> None:
    """Alocar o diretório estático e persistir tamanho e semente para reabertura."""
    raise NotImplementedError("Frente 3: diretório")


def open_path(table: RelationFile, spec: IndexSpec) -> AccessPath:
    """Abrir igualdade pelo balde ou varredura sem garantia de ordem."""
    raise NotImplementedError("Frente 3: busca e varredura")


def insert(table: RelationFile, spec: IndexSpec, key: Scalar, value: Row | RID) -> RID:
    """Inserir no balde ou overflow e devolver a localização física da entrada."""
    raise NotImplementedError("Frente 3: inserção")


def delete(table: RelationFile, spec: IndexSpec, key: Scalar, rid: RID) -> None:
    """Percorrer a cadeia e remover apenas a ocorrência identificada."""
    raise NotImplementedError("Frente 3: remoção")



def fetch(table: RelationFile, rid: RID) -> Row:
    """Resolver um RID da organização primária para leitura pelo índice secundário."""
    raise NotImplementedError("Frente 3: leitura por RID")
