"""Persistência do esquema e dos caminhos físicos de cada relação."""
from dataclasses import dataclass

from src.contracts import IndexSpec, Organization, Schema, StorageContext


@dataclass(frozen=True)
class CatalogEntry:
    schema: Schema
    data_file: str
    organization: Organization
    organization_field: str | None
    indexes: tuple[IndexSpec, ...]


def register(context: StorageContext, entry: CatalogEntry) -> None:
    """Persistir as informações necessárias para reabrir a relação e seus índices."""
    raise NotImplementedError("Frente 1: gravação do catálogo")


def lookup(context: StorageContext, relation: str) -> CatalogEntry:
    """Recuperar do catálogo o esquema e os caminhos da relação solicitada."""
    raise NotImplementedError("Frente 1: leitura do catálogo")
