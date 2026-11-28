"""Matriz lógica da avaliação, independente dos arquivos físicos."""
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import product

from src.contracts import Access


@dataclass(frozen=True)
class JoinCase:
    algorithm: str
    master_access: Access
    detail_access: Access
    master_size: str
    detail_size: str


def join_cases() -> Iterator[JoinCase]:
    """Enumerar os 45 cenários básicos antes da escolha física e das repetições."""
    paths = (("scan", "scan"), ("primary", "scan"), ("primary", "primary"),
             ("primary", "secondary"), ("secondary", "secondary"))
    sizes = (("small", "small"), ("small", "large"), ("large", "large"))
    for algorithm, access, size in product(
        ("block_nested_loop", "sort_merge", "partition_hash"), paths, sizes
    ):
        yield JoinCase(algorithm, *access, *size)


@dataclass(frozen=True)
class SelectionCase:
    predicate: str
    access: Access
    target_fraction: float | None
    organization: str | None = None
    comparison: str = "<="


def selection_cases() -> Iterator[SelectionCase]:
    """Enumerar igualdade UNIQUE e as duas faixas por classe de acesso."""
    for access in ("scan", "primary", "secondary"):
        yield SelectionCase("equal", access, None)
        for fraction in (0.01, 0.50):
            yield SelectionCase("between", access, fraction)


def selection_variants() -> Iterator[SelectionCase]:
    """Expandir os casos básicos nas organizações e comparadores do plano."""
    for case in selection_cases():
        if case.predicate == "equal":
            organizations = {"scan": ("heap",), "primary": ("hash", "bplus"),
                             "secondary": ("heap",)}[case.access]
            for organization in organizations:
                yield SelectionCase("equal", case.access, None, organization)
            continue
        organizations = {"scan": ("heap",), "primary": ("bplus", "hash"),
                         "secondary": ("heap", "bplus", "hash")}[case.access]
        for organization, comparison in product(organizations, ("<", "<=", ">", ">=")):
            yield SelectionCase("between", case.access, case.target_fraction, organization, comparison)
