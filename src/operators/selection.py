"""Seleções da frente 4 com escolha explícita do caminho pelo executor."""
from collections.abc import Iterator

from src.contracts import AccessPath, Bounds, Row, Scalar


def equal(path: AccessPath, key: Scalar) -> Iterator[Row]:
    """Projeta o cursor de igualdade do caminho escolhido pelo executor."""
    with path.equal(key) as cursor:
        for located in cursor:
            yield located.row


def between(path: AccessPath, bounds: Bounds) -> Iterator[Row]:
    """Projeta o cursor de faixa usando os limites recebidos do executor."""
    with path.between(bounds) as cursor:
        for located in cursor:
            yield located.row
