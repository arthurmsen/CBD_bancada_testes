"""Natural join mestre–detalhe da frente 5."""
from collections.abc import Iterator

from src.contracts import AccessPath, Row
from src.operators.work import Workspace


def partition_hash(master: AccessPath, detail: AccessPath, key: str, work: Workspace) -> Iterator[Row]:
    """Particionar as entradas e construir pela menor partição de cada par."""
    raise NotImplementedError("Frente 5: partition_hash")
