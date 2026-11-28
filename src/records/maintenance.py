"""Coordenação entre a relação primária e seus caminhos secundários."""
from src.bplus import tree
from src.contracts import IndexSpec, Mutation, RelationFile, RID, Row, Scalar
from src.hash_index import buckets
from src.storage.constants import FILE_TYPE_BTREE, FILE_TYPE_HASH

from . import heap
from .catalog import CatalogEntry

_PRIMARY = {"heap": heap, "bplus": tree, "hash": buckets}
_SECONDARY = {FILE_TYPE_BTREE: tree, FILE_TYPE_HASH: buckets}


def _key(row: Row, spec: IndexSpec) -> Scalar | None:
    value = row[spec.field]
    if isinstance(value, tuple):
        raise ValueError(f"o índice exige uma chave escalar: {spec.field}")
    return value


def update_indexes(table: RelationFile, entry: CatalogEntry, change: Mutation,
                   before: Row | None, after: Row | None) -> None:
    """Aplica aos secundários uma mutação já realizada pela primária.

    Os pares realocados referenciam registros vivos em seu RID novo. A chave
    nula fica fora do índice. Remover as antigas antes de inserir as novas
    permite movimentar referências de chaves UNIQUE.
    """
    if entry.schema != table.schema:
        raise ValueError("esquema do catálogo difere do esquema da relação")

    specs = [spec for spec in entry.indexes if spec.secondary]
    if not specs:
        return
    moves = [(old, new, _PRIMARY[entry.organization].fetch(table, new))
             for old, new in change.moved if old != new]
    removals = []
    additions = []
    for spec in specs:
        header = table.context.files.get_header(spec.file_id)
        if header.file_type not in _SECONDARY:
            raise ValueError(f"arquivo incompatível com índice secundário: {spec.file_id}")
        index = _SECONDARY[header.file_type]
        old_key = None if before is None else _key(before, spec)
        new_key = None if after is None else _key(after, spec)
        if old_key != new_key:
            if old_key is not None:
                removals.append((index, spec, old_key, change.rid))
            if new_key is not None:
                additions.append((index, spec, new_key, change.rid))
        for old, new, row in moves:
            key = _key(row, spec)
            if key is not None:
                removals.append((index, spec, key, old))
                additions.append((index, spec, key, new))

    undo = []
    try:
        for index, spec, key, rid in removals:
            index.delete(table, spec, key, rid)
            undo.append((index.insert, spec, key, rid))
        for index, spec, key, rid in additions:
            index.insert(table, spec, key, rid)
            undo.append((index.delete, spec, key, rid))
    except Exception as original:
        failures = [original]
        for operation, spec, key, rid in reversed(undo):
            try:
                operation(table, spec, key, rid)
            except Exception as rollback_error:
                failures.append(rollback_error)
        if len(failures) > 1:
            raise ExceptionGroup("falha ao reverter a manutenção dos índices", failures) from None
        raise
