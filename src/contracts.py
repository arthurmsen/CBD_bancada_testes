"""Tipos comuns às seis frentes. Uma relação dá contexto aos RIDs de seus arquivos."""
from dataclasses import dataclass
from typing import ContextManager, Iterator, Literal, NamedTuple, Protocol, Sequence

from src.buffer import BufferPoolManager
from src.storage import FileManager

Scalar = int | float | str
Row = dict[str, Scalar | tuple[Scalar, ...] | None]
Organization = Literal["heap", "bplus", "hash"]
Access = Literal["scan", "primary", "secondary"]


class RID(NamedTuple):
    block_id: int
    slot_num: int


class Located(NamedTuple):
    rid: RID
    row: Row


@dataclass(frozen=True)
class Mutation:
    """RID da ocorrência inserida/removida e pares (antigo, novo) das realocações."""
    rid: RID
    moved: tuple[tuple[RID, RID], ...] = ()


@dataclass(frozen=True)
class Field:
    name: str
    kind: Literal["INT", "FLOAT", "CHAR", "VARCHAR"]
    nullable: bool = False
    repeated: bool = False
    width: int | None = None


@dataclass(frozen=True)
class Schema:
    relation: str
    fields: tuple[Field, ...]
    primary_key: str


@dataclass(frozen=True)
class Bounds:
    low: Scalar | None = None
    high: Scalar | None = None
    include_low: bool = True
    include_high: bool = True


@dataclass(frozen=True)
class StorageContext:
    files: FileManager
    buffer: BufferPoolManager


@dataclass(frozen=True)
class Descriptor:
    schema: Schema
    organization: Organization
    field: str
    access: Access
    ordered: bool
    data_blocks: int


class AccessPath(Protocol):
    """Cada abertura cria um cursor. Sair do contexto libera suas páginas."""
    descriptor: Descriptor

    def scan(self) -> ContextManager[Iterator[Sequence[Located]]]:
        """Abre um percurso por blocos; o bloco corrente vale até o próximo avanço."""
        ...

    def equal(self, key: Scalar) -> ContextManager[Iterator[Located]]:
        """Abre o caminho escolhido para igualdade e resolve referências secundárias."""
        ...

    def between(self, bounds: Bounds) -> ContextManager[Iterator[Located]]:
        """Abre uma faixa no campo descrito, usando varredura se o caminho exigir."""
        ...


@dataclass(frozen=True)
class RelationFile:
    context: StorageContext
    file_id: str
    schema: Schema


@dataclass(frozen=True)
class IndexSpec:
    file_id: str
    field: str
    unique: bool
    secondary: bool
