"""Natural join mestre–detalhe da frente 4."""
from collections.abc import Iterator

from src.contracts import AccessPath, Row
from src.operators.work import Workspace


def block_nested_loop(master: AccessPath, detail: AccessPath, key: str, work: Workspace) -> Iterator[Row]:
    """Juntar PK e FK em lotes de até B−2 páginas da menor relação física."""
    raise NotImplementedError("Frente 4: block_nested_loop")
