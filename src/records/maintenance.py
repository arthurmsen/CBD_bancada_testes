"""Coordenação entre a relação primária e seus caminhos secundários."""
from src.contracts import Mutation, RelationFile, Row
from src.records.catalog import CatalogEntry


def update_indexes(table: RelationFile, entry: CatalogEntry, change: Mutation,
                   before: Row | None, after: Row | None) -> None:
    """Aplicar inclusão, exclusão e realocações de RID aos secundários da relação."""
    raise NotImplementedError("Frente 1 com frentes 2 e 3: manutenção dos secundários")
