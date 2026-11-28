"""Árvore primária com tuplas nas folhas e secundária com listas de RIDs."""
from collections.abc import Iterable

from src.contracts import AccessPath, IndexSpec, Located, Mutation, RelationFile, RID, Row, Scalar


def open_path(table: RelationFile, spec: IndexSpec) -> AccessPath:
    """Abrir o cursor ordenado da B+ primária ou secundária indicada."""
    raise NotImplementedError("Frente 2: navegação pelas folhas")


def bulk_load(table: RelationFile, spec: IndexSpec, rows: Iterable[Located]) -> None:
    """Construir os níveis e encadear folhas a partir da carga inicial."""
    raise NotImplementedError("Frente 2: carga em massa")


def insert(table: RelationFile, spec: IndexSpec, key: Scalar, value: Row | RID) -> Mutation:
    """Inserir tupla ou referência, propagar splits e devolver realocações de RIDs vivos."""
    raise NotImplementedError("Frente 2: inserção e splits")


def delete(table: RelationFile, spec: IndexSpec, key: Scalar, rid: RID) -> Mutation:
    """Remover a ocorrência indicada e comunicar realocações após fusão ou redistribuição."""
    raise NotImplementedError("Frente 2: remoção e rebalanceamento")



def fetch(table: RelationFile, rid: RID) -> Row:
    """Resolver um RID da organização primária para leitura pelo índice secundário."""
    raise NotImplementedError("Frente 2: leitura por RID")
