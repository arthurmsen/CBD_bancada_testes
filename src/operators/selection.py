"""Seleções da frente 4 com escolha explícita do caminho pelo executor."""
from collections.abc import Iterator

from src.contracts import AccessPath, Bounds, Row, Scalar


def equal(path: AccessPath, key: Scalar) -> Iterator[Row]:
    """Projetar tuplas do cursor de igualdade, preservando o fechamento do cursor."""
    with path.equal(key) as cursor:
        for located in cursor:
            yield located.row


def between(path: AccessPath, bounds: Bounds) -> Iterator[Row]:
    """Consumir a faixa do caminho escolhido e entregar os registros à bancada."""
    with path.between(bounds) as cursor:
        for located in cursor:
            yield located.row
