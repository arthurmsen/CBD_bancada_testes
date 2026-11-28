"""Adaptadores da bancada para carga, leitura física e manutenção."""
from dataclasses import asdict, dataclass
from math import ceil
from pathlib import Path

from src.bplus import tree
from src.contracts import AccessPath, IndexSpec, Located, Mutation, RelationFile, RID, Row, Schema, StorageContext
from src.hash_index import buckets
from src.records import codec, heap
from src.records.catalog import CATALOG_FILE, CatalogEntry
from src.records.maintenance import update_indexes
from src.storage.constants import BLOCK_SIZE, FILE_TYPE_BTREE, FILE_TYPE_HASH


@dataclass(frozen=True)
class PhysicalRelation:
    schema: Schema
    file_id: str
    organization: str
    field: str
    primary: IndexSpec | None
    secondary: IndexSpec | None
    secondary_kind: str | None

    def table(self, context: StorageContext) -> RelationFile:
        return RelationFile(context, self.file_id, self.schema)

    def path(self, context: StorageContext) -> AccessPath:
        table = self.table(context)
        if self.secondary:
            index = buckets if self.secondary_kind == "hash" else tree
            return index.open_path(table, self.secondary)
        if self.primary:
            index = buckets if self.organization == "hash" else tree
            return index.open_path(table, self.primary)
        return heap.open_scan(table, self.field)

    def occupancy(self, context: StorageContext) -> dict:
        table = self.table(context)
        relation = _statistics(table, self.organization, self.primary)
        result = {"data": relation}
        if self.secondary:
            result["index"] = _statistics(table, self.secondary_kind, self.secondary)
        if self.organization == "heap":
            header = context.files.get_header(CATALOG_FILE)
            result["catalog"] = {"file": CATALOG_FILE, "total_blocks": header.total_blocks,
                                 "allocated_bytes": header.total_blocks * BLOCK_SIZE}
        return result


def _statistics(table, kind, spec):
    if kind == "bplus":
        stats = tree.stats(table, spec)
        physical = dict(height=stats.height, leaf_blocks=stats.leaf_blocks,
                        free_blocks=stats.free_blocks, data_blocks=stats.leaf_blocks)
    elif kind == "hash":
        stats = buckets.stats(table, spec)
        physical = dict(average_overflow=stats.average_overflow, data_blocks=stats.data_blocks,
                        load_factor=stats.load_factor)
    else:
        stats = heap.stats(table)
        physical = {}
    file = spec.file_id if spec else table.file_id
    blocks = table.context.files.get_header(file).total_blocks
    return {**asdict(stats), **physical, "file": Path(file).name, "total_blocks": blocks,
            "allocated_bytes": blocks * BLOCK_SIZE}


def _open_empty(context, filename, kind):
    context.files.create_file(filename, kind)
    context.files.open_file(filename)


def _hash_buckets(widths):
    return max(1, ceil(sum(widths) / (0.75 * (BLOCK_SIZE - 16))))


def build(context: StorageContext, schema: Schema, rows: list[Row], field: str, access: str,
          organization: str, seed: int, *, unique_secondary: bool = False,
          cluster_secondary: bool = True) -> PhysicalRelation:
    """Materializar uma variante física a partir das mesmas tuplas do SQLite."""
    filename = f"{schema.relation}.bin"
    index_file = f"{schema.relation}.idx"
    clustered = (cluster_secondary and access == "secondary" and not unique_secondary
                 and organization in ("hash", "bplus"))
    primary_field = field if access == "primary" or clustered else schema.primary_key
    primary = None
    if organization == "heap":
        table = heap.create(context, filename, schema)
        located = [Located(heap.insert(table, row), row) for row in rows]
    else:
        kind = FILE_TYPE_HASH if organization == "hash" else FILE_TYPE_BTREE
        _open_empty(context, filename, kind)
        table = RelationFile(context, filename, schema)
        primary = IndexSpec(filename, primary_field, primary_field == schema.primary_key, False)
        if organization == "hash":
            count = _hash_buckets(len(codec.encode(schema, row)) + 4 for row in rows)
            buckets.create(table, primary, count, seed & 0xFFFFFFFF)
            if clustered:
                rows = sorted(rows, key=lambda row: (row[field] is not None, row[field]))
            located = [Located(buckets.insert(table, primary, row[primary_field], row), row) for row in rows]
        else:
            tree.bulk_load(table, primary, (Located(RID(0, 0), row) for row in rows))
            located = []
            if access == "secondary":
                with tree.open_path(table, primary).scan() as blocks:
                    located = [item for block in blocks for item in block]

    secondary = secondary_kind = None
    if access == "secondary":
        secondary = IndexSpec(index_file, field, unique_secondary, True)
        if unique_secondary:
            secondary_kind = "hash"
            _open_empty(context, index_file, FILE_TYPE_HASH)
            buckets.create(table, secondary, _hash_buckets(24 for _ in rows), seed & 0xFFFFFFFF)
            for item in located:
                buckets.insert(table, secondary, item.row[field], item.rid)
        else:
            secondary_kind = "bplus"
            _open_empty(context, index_file, FILE_TYPE_BTREE)
            tree.bulk_load(table, secondary, located)
    return PhysicalRelation(schema, table.file_id, organization, field, primary, secondary, secondary_kind)


def maintain(relation: PhysicalRelation, context: StorageContext) -> None:
    """Remover e reinserir uma ocorrência, mantendo o multiconjunto original."""
    table = relation.table(context)
    primary = relation.primary
    path = relation.path(context)
    with path.scan() as blocks:
        located = next((row for block in blocks for row in block), None)
    if located is None:
        return
    row, rid = located.row, located.rid
    entry = CatalogEntry(relation.schema, relation.file_id, relation.organization,
                         primary.field if primary else None,
                         (relation.secondary,) if relation.secondary else ())
    if relation.organization == "heap":
        heap.delete(table, rid)
        update_indexes(table, entry, Mutation(rid), row, None)
        heap.reorganize(table)
        added = Mutation(heap.insert(table, row))
    elif relation.organization == "hash":
        key = row[primary.field]
        buckets.delete(table, primary, key, rid)
        update_indexes(table, entry, Mutation(rid), row, None)
        added = Mutation(buckets.insert(table, primary, key, row))
    else:
        key = row[primary.field]
        update_indexes(table, entry, tree.delete(table, primary, key, rid), row, None)
        added = tree.insert(table, primary, key, row)
    update_indexes(table, entry, added, None, row)
