"""Natural join mestre–detalhe da frente 5."""
from collections.abc import Iterator

from src.contracts import AccessPath, Row
from src.operators.work import Workspace


def sort_merge(master: AccessPath, detail: AccessPath, key: str, work: Workspace) -> Iterator[Row]:
    """Preparar runs externas quando necessário e mesclar por chave comum."""
    raise NotImplementedError("Frente 5: sort_merge")
