"""Esquema e geração da base universitária da frente 6."""
from collections.abc import Iterator

from src.contracts import Row, Schema


def university_schemas() -> tuple[Schema, ...]:
    """Publicar os esquemas usados tanto na carga física quanto no espelho SQLite."""
    raise NotImplementedError("Frente 6: esquemas universitários")


def generate(schema: Schema, seed: int, counts: dict[str, int]) -> Iterator[Row]:
    """Gerar uma relação reproduzível respeitando os domínios das PKs e FKs."""
    raise NotImplementedError("Frente 6: geração da base")
