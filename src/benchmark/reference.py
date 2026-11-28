"""Oráculo SQLite para validação das respostas."""
from collections.abc import Iterable
from sqlite3 import Connection

from src.contracts import Row, Schema


def load(connection: Connection, schema: Schema, rows: Iterable[Row]) -> None:
    """Carregar no espelho as mesmas tuplas lógicas fornecidas à bancada."""
    raise NotImplementedError("Frente 6: carga SQLite")


def compare(connection: Connection, sql: str, parameters: tuple, result: Iterable[Row]) -> None:
    """Conferir colunas e multiplicidades com a consulta SQL, indicando divergências."""
    raise NotImplementedError("Frente 6: validação dos resultados")
