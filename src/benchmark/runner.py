"""Carga, execução dos operadores, validação e exportação por repetição."""
import csv
import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing
from dataclasses import asdict, dataclass
from math import ceil
from pathlib import Path

from src.benchmark import physical, reference
from src.benchmark.dataset import REFERENCE_COUNTS, SAMPLE_COUNTS, generate, university_schemas
from src.benchmark.scenarios import JoinCase, SelectionCase
from src.buffer import BufferPoolManager, PageType
from src.contracts import Bounds, Row, StorageContext
from src.operators import nested_loop, partition_hash, selection, sort_merge, work


Case = JoinCase | SelectionCase
_WORK_FRAMES = 20
_JOIN_FIELD = "cpf"


@dataclass
class PreparedCase:
    case: Case
    relations: tuple[physical.PhysicalRelation, ...]
    sql: str
    parameters: tuple
    predicate: int | Bounds | None
    cardinality: int
    before: dict
    after: dict
    load_cost: dict
    maintenance_cost: dict | None


def _reset(context):
    context.files.reset_counters()
    context.buffer.reset_metrics()


def _counters(context):
    return {**context.files.global_counters.to_dict(), **context.buffer.get_metrics().to_dict()}


def _ranges(case: SelectionCase, rows: list[Row]):
    fraction = case.target_fraction
    if case.comparison not in ("<", "<=", ">", ">=") or fraction is None or not 0 < fraction <= 1:
        raise ValueError("comparador ou seletividade inválida")
    ordered = sorted(row["nota"] for row in rows)
    count = max(1, round(len(ordered) * fraction))
    if case.comparison in ("<", "<="):
        limit = ordered[count - 1] + (case.comparison == "<")
        return limit, Bounds(high=limit, include_high=case.comparison == "<=")
    limit = ordered[-count] - (case.comparison == ">")
    return limit, Bounds(low=limit, include_low=case.comparison == ">=")


def _prepare(case, context, oracle, seed, profile, maintenance):
    counts = dict(REFERENCE_COUNTS)
    if isinstance(case, JoinCase):
        if case.master_size not in ("small", "large") or case.detail_size not in ("small", "large"):
            raise ValueError("classe de tamanho desconhecida")
        small = {"Aluno": 100, "Inscricao_Aluno_Turma": 300}
        scaled_large = {"Aluno": 650, "Inscricao_Aluno_Turma": 1_000}
        for relation, size in (("Aluno", case.master_size), ("Inscricao_Aluno_Turma", case.detail_size)):
            if size == "small":
                counts[relation] = small[relation]
            elif profile == "sample":
                counts[relation] = scaled_large[relation]
        counts["Detalhes_do_Aluno"] = counts["Aluno"]
    elif profile == "sample":
        counts = dict(SAMPLE_COUNTS)

    oracle.execute("PRAGMA foreign_keys = ON")
    data = {}
    schemas = {}
    for schema in university_schemas():
        rows = list(generate(schema, seed, counts))
        schemas[schema.relation] = schema
        data[schema.relation] = rows
        reference.load(oracle, schema, rows)

    _reset(context)
    if isinstance(case, JoinCase):
        relations = tuple(
            physical.build(context, schemas[name], data[name], _JOIN_FIELD, access,
                           "bplus" if access == "primary" else "heap", seed)
            for name, access in (("Aluno", case.master_access), ("Inscricao_Aluno_Turma", case.detail_access))
        )
        predicate = None
        parameters = ()
        sql = 'SELECT * FROM "Aluno" NATURAL JOIN "Inscricao_Aluno_Turma"'
        cardinality = len(data["Aluno"]) * len(data["Inscricao_Aluno_Turma"])
    else:
        if case.predicate not in ("equal", "between"):
            raise ValueError(f"predicado desconhecido: {case.predicate}")
        equal = case.predicate == "equal"
        name = "Inscricao_Aluno_Turma"
        rows = data[name]
        field = "inscricao_id" if equal else "nota"
        organization = case.organization or ("bplus" if case.access == "primary" else "heap")
        allowed = {"scan": ("heap",), "primary": ("hash", "bplus"),
                   "secondary": ("heap", "bplus", "hash")}
        if organization not in allowed.get(case.access, ()):
            raise ValueError("organização incompatível com o acesso")
        if equal and case.access == "secondary" and organization != "heap":
            raise ValueError("o hash secundário UNIQUE requer heap")
        relations = (physical.build(context, schemas[name], rows, field, case.access, organization, seed,
                                    unique_secondary=equal and case.access == "secondary"),)
        if equal:
            limit = predicate = rows[len(rows) // 2][field]
        else:
            limit, predicate = _ranges(case, rows)
        parameters = (limit,)
        comparison = "=" if equal else case.comparison
        sql = f'SELECT * FROM "{name}" WHERE "{field}" {comparison} ?'
        cardinality = len(rows)

    context.buffer.flush_all()
    load_cost = _counters(context)
    before = {relation.schema.relation: relation.occupancy(context) for relation in relations}
    after = before
    maintenance_cost = None
    if maintenance:
        _reset(context)
        for relation in relations:
            physical.maintain(relation, context)
        context.buffer.flush_all()
        maintenance_cost = _counters(context)
        after = {relation.schema.relation: relation.occupancy(context) for relation in relations}

    if isinstance(case, JoinCase):
        for relation, size in zip(relations, (case.master_size, case.detail_size)):
            blocks = after[relation.schema.relation]["data"]["data_blocks"]
            actual = "small" if blocks <= _WORK_FRAMES else "large"
            if actual != size:
                raise ValueError(f"{relation.schema.relation}: {blocks} blocos ({actual}), cenário exige {size}")
    return PreparedCase(case, relations, sql, parameters, predicate, cardinality,
                        before, after, load_cost, maintenance_cost)


def _operator(prepared, paths, context):
    case = prepared.case
    stats = {}
    if isinstance(case, SelectionCase):
        operation = selection.equal if case.predicate == "equal" else selection.between
        return operation(paths[0], prepared.predicate), stats
    workspace = work.Workspace(context, _WORK_FRAMES)
    if case.algorithm == "block_nested_loop":
        if hasattr(nested_loop, "JoinStats"):
            actual = nested_loop.JoinStats()
            stats["bnlj"] = actual
            return nested_loop.block_nested_loop(*paths, _JOIN_FIELD, workspace, stats=actual), stats
        return nested_loop.block_nested_loop(*paths, _JOIN_FIELD, workspace), stats
    operators = {"sort_merge": sort_merge.sort_merge, "partition_hash": partition_hash.partition_hash}
    operation = operators[case.algorithm]
    if hasattr(work, "ExternalJoinStats"):
        actual = work.ExternalJoinStats()
        stats["external_join"] = actual
        return operation(*paths, _JOIN_FIELD, workspace, stats=actual), stats
    return operation(*paths, _JOIN_FIELD, workspace), stats


def _estimate(prepared, count):
    case = prepared.case
    stats = tuple(prepared.after[relation.schema.relation] for relation in prepared.relations)
    if isinstance(case, JoinCase):
        outer, inner = sorted(item["data"]["data_blocks"] for item in stats)
        if case.algorithm == "block_nested_loop":
            return outer + ceil(outer / (_WORK_FRAMES - 2)) * inner, "BNLJ por blocos físicos"
        model = ("sort-merge em duas passadas" if case.algorithm == "sort_merge"
                 else "partition-hash em uma rodada")
        return 3 * (outer + inner), model

    relation = prepared.relations[0]
    data = stats[0]["data"]
    index = stats[0].get("index", data)
    kind = relation.secondary_kind or relation.organization
    blocks = data["data_blocks"]
    if case.access == "scan" or (kind == "hash" and case.predicate == "between"):
        return blocks, "varredura dos blocos de dados"
    if kind == "hash":
        fetch = int(case.access == "secondary" and count > 0)
        return 1 + index["average_overflow"] + fetch, "balde + overflow médio + acesso à tupla"
    height = index["height"]
    if case.predicate == "equal":
        return height, "altura da B+"
    fraction = count / prepared.cardinality
    if case.access == "secondary":
        return height + ceil(fraction * index["leaf_blocks"]) + count, "altura + folhas proporcionais + um acesso por RID"
    return height + ceil(fraction * blocks), "altura + blocos de dados proporcionais"


def _run(prepared, load_context, oracle, seed, repetition, cache, profile):
    buffer = BufferPoolManager(load_context.files, load_context.buffer.pool_size, load_context.buffer.replacer_type)
    context = StorageContext(load_context.files, buffer)
    if cache == "warm":
        paths = tuple(relation.path(context) for relation in prepared.relations)
        rows, _ = _operator(prepared, paths, context)
        with closing(rows):
            for _ in rows:
                pass
        buffer.flush_all()
    before_pins = buffer.get_metrics().pinned_count_current
    if before_pins:
        raise AssertionError(f"cache inicial com {before_pins} pins")
    resident = buffer.get_resident_pages_count()
    _reset(context)
    paths = tuple(relation.path(context) for relation in prepared.relations)
    descriptors = tuple(path.descriptor for path in paths)
    rows, observations = _operator(prepared, paths, context)
    with closing(rows):
        result = list(rows)
    buffer.flush_all()
    counters = _counters(context)
    if counters["pinned_count_current"] != before_pins:
        raise AssertionError("a operação deixou páginas fixadas")
    external = observations.get("external_join")
    if external is not None and external.peak_work_frames > _WORK_FRAMES:
        raise AssertionError("a junção excedeu a cota de frames WORK")
    reference.compare(oracle, prepared.sql, prepared.parameters, result)
    count = len(result)
    estimate, model = _estimate(prepared, count)
    case = prepared.case
    case_name = json.dumps(asdict(case), sort_keys=True, separators=(",", ":"))
    paths_used = [
        {"relation": desc.schema.relation, "access": desc.access, "organization": desc.organization,
         "ordered": desc.ordered, "field": desc.field, "path_blocks": desc.data_blocks,
         "physical_blocks": prepared.after[desc.schema.relation]["data"]["data_blocks"],
         "effective_access": "scan" if (isinstance(case, SelectionCase) and case.predicate == "between"
                                        and desc.organization == "hash" and desc.access == "primary") else desc.access}
        for desc in descriptors
    ]
    return {
        "case": case_name, "operation": case.algorithm if isinstance(case, JoinCase) else case.predicate,
        "seed": seed, "profile": profile, "policy": buffer.replacer_type.value, "cache": cache,
        "maintenance": prepared.maintenance_cost is not None,
        "initial_resident_pages": resident, "initial_pins": before_pins,
        "flush_protocol": "carga antes da medição; flush após consumir o operador",
        "repetition": repetition, "work_frames": _WORK_FRAMES, "paths": paths_used,
        "rows_returned": count, "cardinality": prepared.cardinality,
        "selectivity": count / prepared.cardinality if prepared.cardinality else None,
        "sql": prepared.sql, "parameters": prepared.parameters,
        "estimated_blocks": estimate, "estimate_model": model,
        "measured_minus_estimated": counters["total_blocks_transferred"] - estimate,
        **counters, "work_metrics": buffer.get_partition_metrics(PageType.WORK).to_dict(),
        "operator_stats": {key: asdict(value) for key, value in observations.items()},
        "load_metrics": prepared.load_cost, "maintenance_metrics": prepared.maintenance_cost,
        "occupancy_before": prepared.before, "occupancy_after": prepared.after, "sqlite_validated": True,
    }


def _measure_many(case, context, seed, repetitions, profile, cache, maintenance):
    if profile not in ("sample", "reference") or cache not in ("cold", "warm"):
        raise ValueError("perfil ou estado inicial de cache inválido")
    if context.buffer.pool_size != 100:
        raise ValueError("o perfil de referência usa 100 frames e 20 frames WORK")
    with closing(sqlite3.connect(":memory:")) as oracle:
        prepared = _prepare(case, context, oracle, seed, profile, maintenance)
        for repetition in repetitions:
            yield _run(prepared, context, oracle, seed, repetition, cache, profile)


def measure(case: Case, context: StorageContext, seed: int, repetition: int) -> dict[str, object]:
    """Medir uma execução no perfil amostral. O contexto usa um diretório vazio."""
    with closing(_measure_many(case, context, seed, (repetition,), "sample", "cold", False)) as runs:
        return next(runs)


def measure_repeated(case: Case, context: StorageContext, seed: int, repetitions: int = 3,
                     *, profile: str = "reference", cache: str = "cold",
                     maintenance: bool = False) -> Iterator[dict[str, object]]:
    """Reutilizar uma carga física e reconstruir o buffer a cada repetição."""
    if repetitions < 3:
        raise ValueError("cada cenário requer ao menos três repetições")
    yield from _measure_many(case, context, seed, range(1, repetitions + 1), profile, cache, maintenance)


def export_csv(measurements: Iterable[dict[str, object]], destination: Path) -> None:
    """Preservar uma linha por repetição e serializar campos compostos como JSON."""
    rows = list(measurements)
    fields = list(dict.fromkeys(field for row in rows for field in row))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="") as output:
        if fields:
            writer = csv.DictWriter(output, fieldnames=fields)
            writer.writeheader()
            for row in rows:
                writer.writerow({key: json.dumps(value, sort_keys=True, ensure_ascii=False)
                                 if isinstance(value, (dict, list, tuple)) else value
                                 for key, value in row.items()})
