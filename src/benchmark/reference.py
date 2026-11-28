"""Oráculo SQLite para validação das respostas."""
from collections.abc import Iterable
from collections import Counter
import json
from sqlite3 import Connection

from src.benchmark.dataset import FOREIGN_KEYS
from src.contracts import Row, Schema


def identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def load(connection: Connection, schema: Schema, rows: Iterable[Row]) -> None:
    """Carregar no espelho as mesmas tuplas lógicas fornecidas à bancada."""
    table = identifier(schema.relation)
    fields = tuple(field.name for field in schema.fields)
    types = {"INT": "INTEGER", "FLOAT": "REAL", "CHAR": "TEXT", "VARCHAR": "TEXT"}
    definitions = []
    for field in schema.fields:
        kind = "TEXT" if field.repeated else types[field.kind]
        nullability = "" if field.nullable else " NOT NULL"
        primary = " PRIMARY KEY" if field.name == schema.primary_key else ""
        definitions.append(f"{identifier(field.name)} {kind}{nullability}{primary}")
    for field, (parent, key) in FOREIGN_KEYS.get(schema.relation, {}).items():
        definitions.append(f"FOREIGN KEY ({identifier(field)}) REFERENCES {identifier(parent)} ({identifier(key)})")

    def values(row):
        if row.keys() != set(fields):
            raise ValueError(f"colunas inesperadas em {schema.relation}")
        return tuple(json.dumps(row[name], ensure_ascii=False) if isinstance(row[name], tuple) else row[name]
                     for name in fields)

    placeholders = ", ".join("?" for _ in fields)
    connection.execute("SAVEPOINT load_relation")
    try:
        connection.execute(f"CREATE TABLE {table} ({', '.join(definitions)})")
        connection.executemany(f"INSERT INTO {table} VALUES ({placeholders})", map(values, rows))
    except BaseException:
        connection.execute("ROLLBACK TO load_relation")
        raise
    finally:
        connection.execute("RELEASE load_relation")


def compare(connection: Connection, sql: str, parameters: tuple, result: Iterable[Row]) -> None:
    """Conferir colunas e multiplicidades com a consulta SQL, indicando divergências."""
    expected = connection.execute(sql, parameters)
    columns = tuple(item[0] for item in expected.description)
    if len(set(columns)) != len(columns):
        raise ValueError("a consulta SQLite precisa de nomes de coluna distintos")
    column_set = set(columns)
    counts = Counter(tuple(row) for row in expected)
    excess = Counter()
    for row in result:
        if row.keys() != column_set:
            raise AssertionError(f"colunas esperadas {columns}, obtidas {tuple(row)}")
        values = tuple(json.dumps(row[name], ensure_ascii=False) if isinstance(row[name], tuple) else row[name]
                       for name in columns)
        if counts[values] > 0:
            counts[values] -= 1
        else:
            excess[values] += 1
    missing = +counts
    if missing or excess:
        raise AssertionError(
            f"SQLite divergiu: {missing.total()} ocorrências ausentes e {excess.total()} excedentes. "
            f"Ausentes {missing.most_common(2)}. Excedentes {excess.most_common(2)}."
        )
