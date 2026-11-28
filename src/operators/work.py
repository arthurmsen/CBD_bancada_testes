"""Páginas temporárias, orçamento WORK e métricas de junções externas."""
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from src.buffer import PinGuardHandle
from src.buffer.constants import PageType
from src.contracts import AccessPath, Row, Schema, StorageContext
from src.records import codec, page
from src.storage.constants import FILE_TYPE_WORK

WORK_PAGE_TYPE = 4


@dataclass
class TemporaryIO:
    """Transferências físicas e blocos de dados alocados em uma fase."""
    blocks: int = 0
    reads: int = 0
    writes: int = 0


@dataclass
class ExternalJoinStats:
    """Medições para a bancada, preenchidas até o fechamento do iterador."""
    algorithm: str = ""
    input_blocks: tuple[int, int] = (0, 0)
    work_frames: int = 0
    peak_work_frames: int = 0
    initial_runs: tuple[int, int] = (0, 0)
    merge_passes: tuple[int, int] = (0, 0)
    ordered_inputs: tuple[bool, bool] = (False, False)
    partitions: int = 0
    empty_pairs: int = 0
    build_sides: dict[str, int] = field(default_factory=dict)
    build_batches: int = 0
    overflow_pairs: int = 0
    probe_blocks: int = 0
    phases: dict[str, TemporaryIO] = field(default_factory=dict)

    @property
    def temporary_blocks(self) -> int:
        return sum(phase.blocks for phase in self.phases.values())

    @property
    def temporary_reads(self) -> int:
        return sum(phase.reads for phase in self.phases.values())

    @property
    def temporary_writes(self) -> int:
        return sum(phase.writes for phase in self.phases.values())


@dataclass(frozen=True)
class Workspace:
    context: StorageContext
    frames: int = 20

    @property
    def capacity(self) -> int:
        return min(self.frames, self.context.buffer.work_capacity, 20)

    @contextmanager
    def temporary(self, schema: Schema) -> Iterator["TemporaryRelation"]:
        """Cria um temporário e libera páginas, alça e arquivo ao sair."""
        relation = TemporaryRelation(self, schema)
        try:
            yield relation
        finally:
            relation.close()

    @contextmanager
    def operation(
        self,
        algorithm: str,
        master: AccessPath,
        detail: AccessPath,
        stats: ExternalJoinStats | None,
        *,
        minimum_frames: int,
    ) -> Iterator["_Operation"]:
        if self.capacity < minimum_frames:
            raise ValueError(f"{algorithm} requer pelo menos {minimum_frames} frames WORK")
        operation = _Operation(self, algorithm, master, detail, stats)
        try:
            yield operation
        finally:
            with ExitStack() as cleanup:
                for relation in tuple(operation.relations):
                    cleanup.callback(relation.close)


class _Operation:
    def __init__(self, work: Workspace, algorithm: str, master: AccessPath,
                 detail: AccessPath, stats: ExternalJoinStats | None):
        self.work = work
        self.stats = stats if stats is not None else ExternalJoinStats()
        self.stats.__dict__.update(ExternalJoinStats(
            algorithm=algorithm,
            input_blocks=(master.descriptor.data_blocks, detail.descriptor.data_blocks),
            work_frames=work.capacity,
        ).__dict__)
        self.phase = "join"
        self.relations: set[TemporaryRelation] = set()
        self.open_relations: set[TemporaryRelation] = set()

    @property
    def io(self) -> TemporaryIO:
        return self.stats.phases.setdefault(self.phase, TemporaryIO())

    def set_phase(self, phase: str) -> None:
        if phase != self.phase:
            for relation in self.open_relations:
                relation.report_io()
            self.phase = phase

    def temporary(self, schema: Schema) -> "TemporaryRelation":
        relation = TemporaryRelation(self.work, schema, self)
        self.relations.add(relation)
        return relation

    def observe_work(self) -> None:
        pinned = self.work.context.buffer.get_partition_metrics(PageType.WORK).pinned_count_current
        self.stats.peak_work_frames = max(self.stats.peak_work_frames, pinned)

    @contextmanager
    def reserve_page(self) -> Iterator[bytearray]:
        with self.work.context.buffer.reserve_work_page() as data:
            self.observe_work()
            yield data


@dataclass(frozen=True)
class RecordSlot:
    data: bytearray
    slot: int

    def read(self) -> bytes:
        return page.read(self.data, self.slot)


class TemporaryRelation:
    """Relação append-only com páginas de slots e descritor do FileManager."""

    def __init__(self, work: Workspace, schema: Schema, operation: _Operation | None = None):
        self.schema = schema
        self.files = work.context.files
        self.buffer = work.context.buffer
        self.path: Path = self.files.base_directory / f"join-{uuid4().hex}.work"
        self.blocks = 0
        self._operation = operation
        self._created = False
        self._opened = False
        self._sealed = False
        self._closed = False
        self._reported = (0, 0)

    def _open(self) -> None:
        if self._closed:
            raise ValueError("temporário fechado")
        if not self._created:
            self._created = True
            self.files.create_file(self.path, FILE_TYPE_WORK)
            if self._operation is not None:
                self._operation.io.writes += 1  # criação do bloco 0
        if not self._opened:
            self.files.open_file(self.path)
            self._opened = True
            self._reported = (0, 0)
            if self._operation is not None:
                self._operation.open_relations.add(self)

    def report_io(self) -> None:
        if self._operation is None or not self._opened:
            return
        counters = self.files.get_file_counters(self.path)
        reads, writes = counters.total_reads, counters.total_writes
        delta_reads = reads - self._reported[0]
        delta_writes = writes - self._reported[1]
        if delta_reads or delta_writes:
            io = self._operation.io
            io.reads += delta_reads
            io.writes += delta_writes
        self._reported = reads, writes

    @contextmanager
    def _pin(self, block: int, *, toss: bool = False) -> Iterator[PinGuardHandle]:
        with self.buffer.pin_guard(self.path, block, PageType.WORK, toss_immediate=toss) as guard:
            if self._operation is not None:
                self._operation.observe_work()
            yield guard

    @contextmanager
    def writer(self) -> Iterator[Callable[[bytes], None]]:
        """Mantém até um bloco de saída fixado durante a escrita sequencial."""
        if self._sealed or self._closed:
            raise ValueError("temporário indisponível para escrita")
        with ExitStack() as pinned:
            current = None

            def append(record: bytes) -> None:
                nonlocal current
                if not 0 < len(record) <= page.MAX_RECORD_SIZE:
                    raise ValueError("registro incompatível com a página WORK")
                if current is None and self.blocks:
                    current = pinned.enter_context(self._pin(self.blocks))
                if current is None or page.available(current.data) < len(record):
                    pinned.close()
                    current = None
                    self._open()
                    block = self.files.allocate_block(self.path)
                    try:
                        current = pinned.enter_context(self._pin(block))
                    except BaseException:
                        self.files.free_block(self.path, block)
                        raise
                    page.initialize(current.data, WORK_PAGE_TYPE)
                    self.blocks = block
                    if self._operation is not None:
                        self._operation.io.blocks += 1
                page.insert(current.data, record)
                current.set_dirty()

            yield append

    def append(self, row: Row) -> None:
        with self.writer() as append:
            append(codec.encode(self.schema, row))

    def _pages(self) -> Iterator[tuple[bytearray, int]]:
        if self._closed:
            raise ValueError("temporário fechado")
        for block in range(1, self.blocks + 1):
            with self.read_page(block) as block_data:
                yield block_data

    @contextmanager
    def read_page(self, block: int) -> Iterator[tuple[bytearray, int]]:
        if not 1 <= block <= self.blocks:
            raise IndexError(f"bloco fora do temporário: {block}")
        self._open()
        with self._pin(block, toss=True) as guard:
            kind, slots, *_ = page.header(guard.data)
            if kind != WORK_PAGE_TYPE:
                raise ValueError("tipo de página incompatível com WORK")
            yield guard.data, slots

    @contextmanager
    def scan(self) -> Iterator[Iterator[Sequence[Row]]]:
        """Entrega um lote por página e fecha a varredura mesmo se for interrompida."""
        def decoded(pages: Iterable[tuple[bytearray, int]]) -> Iterator[Sequence[Row]]:
            for data, slots in pages:
                yield tuple(codec.decode(self.schema, page.read(data, slot)) for slot in range(slots))

        with closing(self._pages()) as pages, closing(decoded(pages)) as rows:
            yield rows

    def records(self) -> Iterator[RecordSlot]:
        """Percorre slots sem decodificar uma página inteira de uma vez."""
        with closing(self._pages()) as pages:
            for data, slots in pages:
                for slot in range(slots):
                    yield RecordSlot(data, slot)

    def _close_handle(self) -> None:
        if self._opened:
            self.report_io()
            self.files.close_file(self.path)
            self._opened = False
            if self._operation is not None:
                self._operation.open_relations.discard(self)

    def seal(self) -> None:
        """Materializa os blocos sujos e fecha a alça até a próxima leitura."""
        for block in range(1, self.blocks + 1):
            self.buffer.force_page(self.path, block)
        self._close_handle()
        self._sealed = True

    def close(self) -> None:
        if self._closed:
            return
        if self._created:
            self.buffer.discard_work_file(self.path)
            self._close_handle()
            self.path.unlink(missing_ok=True)
        self._closed = True
        if self._operation is not None:
            self._operation.relations.discard(self)


@dataclass(frozen=True)
class JoinColumns:
    common: tuple[str, ...]
    detail_only: tuple[str, ...]

    @classmethod
    def from_paths(cls, master: AccessPath, detail: AccessPath, key: str) -> "JoinColumns":
        master_fields = {field.name: field for field in master.descriptor.schema.fields}
        detail_fields = {field.name: field for field in detail.descriptor.schema.fields}
        master_names = master_fields.keys()
        detail_names = detail_fields.keys()
        if key not in master_names or key not in detail_names:
            raise ValueError(f"chave ausente em um dos esquemas: {key}")
        if master_fields[key].repeated or detail_fields[key].repeated:
            raise ValueError(f"a chave da junção deve ser escalar: {key}")
        common = (key, *(name for name in master_names if name != key and name in detail_names))
        return cls(common, tuple(name for name in detail_names if name not in common))

    def matches(self, master: Row, detail: Row) -> bool:
        return all(master[name] is not None and master[name] == detail[name] for name in self.common)

    def combine(self, master: Row, detail: Row) -> Row:
        return {**master, **{name: detail[name] for name in self.detail_only}}


def path_rows(path: AccessPath) -> Iterator[Row]:
    with path.scan() as blocks:
        for rows in blocks:
            for located in rows:
                yield located.row
