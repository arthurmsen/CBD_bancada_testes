"""Área de trabalho paginada compartilhada pelos operadores de junção."""
from dataclasses import dataclass
from typing import ContextManager, Iterator, Protocol, Sequence

from src.contracts import Row, Schema, StorageContext


class TemporaryRelation(Protocol):
    def append(self, row: Row) -> None:
        """Materializar uma tupla em uma run ou partição contabilizada em WORK."""
        ...

    def scan(self) -> ContextManager[Iterator[Sequence[Row]]]:
        """Reler blocos temporários para a etapa de merge ou sondagem."""
        ...


@dataclass(frozen=True)
class Workspace:
    context: StorageContext
    frames: int = 20

    def temporary(self, schema: Schema) -> ContextManager[TemporaryRelation]:
        """Abrir um arquivo de trabalho e liberar seus recursos ao sair do contexto."""
        raise NotImplementedError("Frente 5: ciclo de vida dos temporários")
