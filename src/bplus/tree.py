"""Árvore B+ primária com tuplas e secundária com listas de RIDs."""
from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from itertools import accumulate, groupby
from math import isnan
from pathlib import Path
from struct import Struct

from src.contracts import AccessPath, IndexSpec, Located, Mutation, RelationFile, RID, Row, Scalar
from src.records import codec, page
from src.storage.constants import FILE_TYPE_BTREE, NO_BLOCK

from . import postings
from .pages import (
    BRANCH, FANOUT, KIND, LEAF_BYTES, MIN_CHILDREN, PRIMARY_LEAF, REFERENCE,
    SECONDARY_LEAF, Child, Edit, Entry, Pages, branch_image, children, fence, leaf_image, leaf_slots,
)

_NUMERIC = {"INT": Struct("<i"), "FLOAT": Struct("<d")}
_NULL_FENCE = b"\xfe" + bytes(13)


def _order(key: Scalar | None):
    return key is not None, key


def _space(entries: list[Entry]) -> int:
    return sum(item.space for item in entries)


def _underfull(entries: list[Entry]) -> bool:
    if not entries:
        return True
    size = entries[0].space
    if all(entry.space == size for entry in entries):
        return len(entries) < (LEAF_BYTES // size + 1) // 2
    return _space(entries) * 2 < LEAF_BYTES


def _greedy_groups(entries: list[Entry]) -> list[list[Entry]]:
    groups = []
    start = used = 0
    for index, entry in enumerate(entries):
        if used + entry.space > LEAF_BYTES:
            groups.append(entries[start:index])
            start, used = index, 0
        used += entry.space
    if entries:
        groups.append(entries[start:])
    return groups


def _partition(entries: list[Entry]) -> list[list[Entry]]:
    """Busca um corte contíguo que maximize a ocupação da menor folha."""
    total = _space(entries)
    if total <= LEAF_BYTES:
        return [entries]
    best_cut = best_space = 0
    for cut, left in enumerate(accumulate(entry.space for entry in entries[:-1]), start=1):
        right = total - left
        if max(left, right) <= LEAF_BYTES and min(left, right) > best_space:
            best_cut, best_space = cut, min(left, right)
    if best_cut:
        return [entries[:best_cut], entries[best_cut:]]
    # Um registro grande no meio pode exigir três folhas sem dividir a tupla.
    return _greedy_groups(entries)


class _Tree:
    def __init__(self, table: RelationFile, spec: IndexSpec):
        self.table, self.spec = table, spec
        self.field = next((field for field in table.schema.fields if field.name == spec.field), None)
        if self.field is None:
            raise KeyError(spec.field)
        if self.field.repeated:
            raise ValueError("a B+ exige um campo escalar")
        self.number = _NUMERIC.get(self.field.kind)
        self.pages = Pages(table.context, spec.file_id)
        self.kind = SECONDARY_LEAF if spec.secondary else PRIMARY_LEAF
        header = self.pages.header
        if header.file_type != FILE_TYPE_BTREE:
            raise ValueError("arquivo incompatível com árvore B+")
        directory = table.context.files.base_directory
        same_file = (directory / Path(spec.file_id)).resolve() == (directory / Path(table.file_id)).resolve()
        if same_file == spec.secondary:
            raise ValueError("a primária usa o arquivo da relação e a secundária usa arquivo próprio")
        bounds = (header.root_block_id, header.first_data_blk, header.last_data_blk)
        if header.root_block_id == NO_BLOCK:
            if bounds != (NO_BLOCK, NO_BLOCK, NO_BLOCK) or header.record_count:
                raise ValueError("descritor de árvore B+ vazia inválido")
        elif not all(0 < block < header.total_blocks for block in bounds):
            raise ValueError("descritor B+ aponta para fora do arquivo")

    def normalize(self, key):
        if key is None:
            return None
        if self.field.kind == "INT":
            if type(key) is not int:
                raise ValueError("o índice exige uma chave INT")
        elif self.field.kind == "FLOAT":
            if type(key) not in (int, float) or isnan(key):
                raise ValueError("o índice exige uma chave FLOAT ordenável")
            key = float(key)
        else:
            if not isinstance(key, str):
                raise ValueError("o índice exige uma chave de texto")
            if self.field.kind == "CHAR":
                key = key.rstrip(" ")
        return key

    def _encode_key(self, key: Scalar) -> bytes:
        if self.field.kind == "INT" and not -(2**31) <= key < 2**31:
            raise ValueError("chave fora do domínio INT de 32 bits")
        return self.number.pack(key) if self.number is not None else key.encode("utf-8")

    def _decode_key(self, key: bytes) -> Scalar:
        if self.number is not None:
            if len(key) != self.number.size:
                raise ValueError("chave numérica B+ com comprimento inválido")
            return self.normalize(self.number.unpack(key)[0])
        return key.decode("utf-8")

    def read_key(self, data: bytes) -> Scalar | None:
        if self.spec.secondary:
            return self._decode_key(postings.key_bytes(data))
        return self.normalize(codec.decode(self.table.schema, data)[self.spec.field])

    def _fence_key(self, minimum: bytes):
        tag = minimum[0]
        if tag == 0xFE:
            return _order(None)
        if tag == 0xFF:
            block = REFERENCE.unpack_from(minimum, 1)[0]
            with self.pages.pin(block) as guard:
                leaf_slots(guard.data, self.kind)
                raw = page.read(guard.data, 0)
            return _order(self.read_key(raw))
        if tag > 13:
            raise ValueError("separador B+ inválido")
        return _order(self._decode_key(minimum[1:1 + tag]))

    def _child_key(self, child: Child):
        return self._fence_key(child.minimum)

    def descend(self, key: Scalar | None, *, left: bool):
        """A primeira candidata de uma igualdade pode preceder um separador igual."""
        block = self.pages.header.root_block_id
        trail = []
        seen = set()
        seek = bisect_left if left else bisect_right
        internal = block != self.pages.header.first_data_blk
        while block != NO_BLOCK:
            if block in seen:
                raise ValueError("ciclo entre nós B+")
            seen.add(block)
            with self.pages.pin(block, internal=internal) as guard:
                if KIND.unpack_from(guard.data)[0] != BRANCH:
                    leaf_slots(guard.data, self.kind)
                    return block, trail
                items = children(guard.data)
                if all(item.minimum[0] != 0xFF for item in items[1:]):
                    index = seek(items, _order(key), lo=1, key=self._child_key) - 1
                else:
                    index = None
            # Uma chave longa exige outra leitura. Liberar o pai permite usar um único frame.
            if index is None:
                index = seek(items, _order(key), lo=1, key=self._child_key) - 1
            trail.append((block, index))
            child = items[index]
            block, internal = child.block, child.leaves > 1
        return block, trail

    def _next_trail(self, trail):
        """Obtém o caminho da próxima folha para uma remoção entre duplicatas."""
        while trail:
            parent, index = trail.pop()
            items = children(self.pages.read(parent, internal=True))
            if index + 1 < len(items):
                trail.append((parent, index + 1))
                child = items[index + 1]
                while child.leaves > 1:
                    trail.append((child.block, 0))
                    child = children(self.pages.read(child.block, internal=True))[0]
                return child.block
        return NO_BLOCK

    def _leaf(self, block: int):
        data = self.pages.read(block)
        count, previous, following = leaf_slots(data, self.kind)
        entries = []
        for slot in range(count):
            raw = page.read(data, slot)
            entries.append(Entry(self.read_key(raw), raw, RID(block, slot)))
        return entries, previous, following

    def _leaf_ref(self, block: int, entries: list[Entry]) -> Child:
        key = entries[0].key
        minimum = _NULL_FENCE if key is None else fence(self._encode_key(key), block)
        return Child(block, 1, minimum)

    def _write_leaves(self, edit, old_blocks, previous, following, groups):
        blocks = list(old_blocks[:len(groups)])
        while len(blocks) < len(groups):
            blocks.append(edit.allocate())
        for block in old_blocks[len(groups):]:
            edit.retire(block)
        if not blocks:
            edit.first = edit.last = NO_BLOCK
            return [], Mutation(RID(NO_BLOCK, 0))

        if previous == NO_BLOCK:
            edit.first = blocks[0]
        elif not old_blocks or old_blocks[0] != blocks[0]:
            self._link(edit, previous, following=blocks[0])
        if following == NO_BLOCK:
            edit.last = blocks[-1]
        elif not old_blocks or old_blocks[-1] != blocks[-1]:
            self._link(edit, following, previous=blocks[-1])

        refs, moves = [], []
        inserted = RID(NO_BLOCK, 0)
        for index, (block, entries) in enumerate(zip(blocks, groups, strict=True)):
            left = blocks[index - 1] if index else previous
            right = blocks[index + 1] if index + 1 < len(blocks) else following
            edit.images[block] = leaf_image(self.kind, entries, left, right)
            refs.append(self._leaf_ref(block, entries))
            if not self.spec.secondary:
                for slot, entry in enumerate(entries):
                    rid = RID(block, slot)
                    if entry.origin is None:
                        inserted = rid
                    elif entry.origin != rid:
                        moves.append((entry.origin, rid))
        return refs, Mutation(inserted, tuple(moves))

    def _link(self, edit, block, *, previous=None, following=None):
        data = edit.read(block)
        kind, count, start, free, next_leaf, prev_leaf = page.header(data)
        if kind != self.kind:
            raise ValueError("enlace aponta para página de tipo incompatível")
        page.HEADER.pack_into(data, 0, kind, count, start, free,
                              next_leaf if following is None else following,
                              prev_leaf if previous is None else previous)
        edit.images[block] = data

    def _leaf_rebalance(self, entries, block, trail, previous, following):
        """Compara a redistribuição e a fusão nos intervalos de irmãos do mesmo pai."""
        if not trail or not _underfull(entries):
            return [block], previous, following, _partition(entries) if entries else []
        parent, index = trail[-1]
        siblings = children(self.pages.read(parent, internal=True))
        first, last = max(index - 1, 0), min(index + 1, len(siblings) - 1)
        neighborhood = []
        for position in range(first, last + 1):
            neighbor = siblings[position].block
            leaf = (entries, previous, following) if position == index else self._leaf(neighbor)
            neighborhood.append((neighbor, *leaf))

        target = index - first
        best = None
        for start in range(target + 1):
            for end in range(target + 1, len(neighborhood) + 1):
                affected = neighborhood[start:end]
                combined = [entry for _, leaf, _, _ in affected for entry in leaf]
                if not combined:
                    continue
                groups = _partition(combined)
                if len(groups) > len(affected):
                    continue
                untouched = [leaf for _, leaf, _, _ in neighborhood[:start] + neighborhood[end:]]
                result = groups + untouched
                score = (-sum(_underfull(group) for group in result), -len(result),
                         min(map(_space, result)), -len(affected))
                if best is None or score > best[0]:
                    best = score, start, affected, groups

        _, start, affected, groups = best
        trail[-1] = parent, first + start
        return [item[0] for item in affected], affected[0][2], affected[-1][3], groups
    @staticmethod
    def _branch_ref(edit: Edit, block: int, items: list[Child]) -> Child:
        edit.images[block] = branch_image(items)
        return Child(block, sum(item.leaves for item in items), items[0].minimum)

    def _propagate(self, edit: Edit, trail, remove: int, refs: list[Child]) -> None:
        while trail:
            block, start = trail.pop()
            original = children(edit.read(block, internal=True))
            items = original.copy()
            items[start:start + remove] = refs
            if items == original:
                return
            if not trail and len(items) == 1:
                edit.retire(block)
                edit.root = items[0].block
                return
            blocks = [block]
            if trail and len(items) < MIN_CHILDREN:
                grandparent, index = trail[-1]
                siblings = children(edit.read(grandparent, internal=True))
                neighbor = index - 1 if index else index + 1
                other = siblings[neighbor].block
                adjacent = children(edit.read(other, internal=True))
                if neighbor < index:
                    blocks, items = [other, block], adjacent + items
                else:
                    blocks, items = [block, other], items + adjacent
                trail[-1] = grandparent, min(neighbor, index)
            remove = len(blocks)
            if len(items) <= FANOUT:
                refs = [self._branch_ref(edit, blocks[0], items)]
                for retired in blocks[1:]:
                    edit.retire(retired)
            else:
                middle = len(items) // 2
                right = blocks[1] if len(blocks) == 2 else edit.allocate()
                refs = [self._branch_ref(edit, blocks[0], items[:middle]),
                        self._branch_ref(edit, right, items[middle:])]
        if len(refs) > 1:
            edit.root = self._branch_ref(edit, edit.allocate(), refs).block
        else:
            edit.root = refs[0].block if refs else NO_BLOCK

    def _apply_leaf(self, edit: Edit, block, trail, entries, previous, following):
        if block == NO_BLOCK:
            blocks, groups = [], [entries]
        else:
            blocks, previous, following, groups = self._leaf_rebalance(
                entries, block, trail, previous, following,
            )
        refs, mutation = self._write_leaves(edit, blocks, previous, following, groups)
        self._propagate(edit, trail, len(blocks), refs)
        return mutation

    def _primary_entry(self, key, row: Row) -> Entry:
        if self.normalize(row[self.spec.field]) != key:
            raise ValueError("a chave informada difere do campo da tupla")
        if key is None and self.spec.unique:
            raise ValueError("chave nula em primária UNIQUE")
        raw = codec.encode(self.table.schema, row)
        if len(raw) > page.MAX_RECORD_SIZE:
            raise ValueError("registro grande demais para a folha B+")
        return Entry(key, raw)

    @staticmethod
    def _validate_rid(rid):
        if not isinstance(rid, RID) or not 0 < rid.block_id < NO_BLOCK or not 0 <= rid.slot_num < 65536:
            raise ValueError("RID fora do domínio físico")

    def insert(self, key, value):
        key = self.normalize(key)
        if self.spec.secondary:
            if key is None:
                raise ValueError("chave nula em índice secundário")
            self._validate_rid(value)
        elif not isinstance(value, dict):
            raise TypeError("a primária B+ exige uma tupla")
        block, trail = self.descend(key, left=False)
        entries, previous, following = self._leaf(block) if block != NO_BLOCK else ([], NO_BLOCK, NO_BLOCK)
        at = bisect_right(entries, _order(key), key=lambda item: _order(item.key))
        exists = at > 0 and entries[at - 1].key == key
        if exists and self.spec.unique:
            raise ValueError(f"chave duplicada: {key!r}")
        with Edit(self.pages) as edit:
            if self.spec.secondary:
                posting = (postings.Posting.decode(entries[at - 1].data) if exists
                           else postings.Posting(self._encode_key(key), ()))
                updated = postings.add(edit, posting, value).encode()
                if exists:
                    entries[at - 1] = Entry(key, updated)
                else:
                    entries.insert(at, Entry(key, updated))
            else:
                entries.insert(at, self._primary_entry(key, value))
            mutation = self._apply_leaf(edit, block, trail, entries, previous, following)
            edit.count += 1
            edit.commit()
        return Mutation(value) if self.spec.secondary else mutation

    def delete(self, key, rid):
        key = self.normalize(key)
        self._validate_rid(rid)
        block, trail = self.descend(key, left=not self.spec.secondary)
        while block != NO_BLOCK:
            entries, previous, following = self._leaf(block)
            at = bisect_left(entries, _order(key), key=lambda item: _order(item.key))
            if self.spec.secondary:
                if at < len(entries) and entries[at].key == key:
                    break
                raise KeyError((key, rid))
            if block == rid.block_id:
                at = rid.slot_num
                if at < len(entries) and entries[at].key == key:
                    break
                raise KeyError((key, rid))
            if not entries or _order(entries[-1].key) > _order(key):
                raise KeyError((key, rid))
            block = self._next_trail(trail)
        else:
            raise KeyError((key, rid))

        with Edit(self.pages) as edit:
            if self.spec.secondary:
                posting = postings.Posting.decode(entries[at].data)
                updated = postings.remove(edit, posting, rid)
                if updated is None:
                    entries.pop(at)
                else:
                    entries[at] = Entry(key, updated.encode())
            else:
                entries.pop(at)
            change = self._apply_leaf(edit, block, trail, entries, previous, following)
            edit.count -= 1
            edit.commit()
        return Mutation(rid, change.moved)

    def _bulk_entries(self, edit, rows):
        ordered = sorted(rows, key=lambda located: _order(self.normalize(located.row[self.spec.field])))
        for key, group in groupby(ordered, key=lambda loc: self.normalize(loc.row[self.spec.field])):
            if self.spec.secondary:
                if key is None:
                    continue
                rids = tuple(sorted(item.rid for item in group))
                for rid in rids:
                    self._validate_rid(rid)
                if len(set(rids)) != len(rids) or (self.spec.unique and len(rids) > 1):
                    raise ValueError(f"entrada duplicada na carga da chave {key!r}")
                posting = postings.build(edit, self._encode_key(key), rids)
                yield Entry(key, posting.encode()), len(rids)
            else:
                for index, item in enumerate(group):
                    if index and self.spec.unique:
                        raise ValueError(f"chave duplicada: {key!r}")
                    yield self._primary_entry(key, item.row), 1

    def bulk_load(self, rows):
        if self.pages.header.root_block_id != NO_BLOCK:
            raise ValueError("a carga em massa exige uma árvore vazia")
        with Edit(self.pages) as edit:
            entries = []
            for entry, count in self._bulk_entries(edit, rows):
                entries.append(entry)
                edit.count += count
            if not entries:
                return
            groups = _greedy_groups(entries)
            for index in range(len(groups) - 1, 0, -1):
                if _underfull(groups[index]):
                    groups[index - 1:index + 1] = _partition(groups[index - 1] + groups[index])
            refs, _ = self._write_leaves(edit, [], NO_BLOCK, NO_BLOCK, groups)
            while len(refs) > 1:
                pages = (len(refs) + FANOUT - 1) // FANOUT
                width, extra = divmod(len(refs), pages)
                level = []
                start = 0
                for index in range(pages):
                    end = start + width + (index < extra)
                    level.append(self._branch_ref(edit, edit.allocate(), refs[start:end]))
                    start = end
                refs = level
            edit.root = refs[0].block
            edit.commit()


def open_path(table: RelationFile, spec: IndexSpec) -> AccessPath:
    """Abre um caminho ordenado e reiniciável para a primária ou a secundária."""
    from .cursor import BPlusPath

    return BPlusPath(_Tree(table, spec))


def bulk_load(table: RelationFile, spec: IndexSpec, rows: Iterable[Located]) -> None:
    """Constrói folhas e níveis internos de baixo para cima em uma árvore vazia."""
    _Tree(table, spec).bulk_load(rows)


def insert(table: RelationFile, spec: IndexSpec, key: Scalar | None, value: Row | RID) -> Mutation:
    """Insere uma tupla ou referência e devolve as realocações da primária."""
    return _Tree(table, spec).insert(key, value)


def delete(table: RelationFile, spec: IndexSpec, key: Scalar | None, rid: RID) -> Mutation:
    """Remove uma ocorrência pelo RID e devolve as realocações da primária."""
    return _Tree(table, spec).delete(key, rid)


def fetch(table: RelationFile, rid: RID) -> Row:
    """Resolve um RID da organização B+ primária."""
    pages = Pages(table.context, table.file_id)
    if pages.header.file_type != FILE_TYPE_BTREE:
        raise ValueError("arquivo incompatível com a B+ primária")
    with pages.pin(rid.block_id) as guard:
        leaf_slots(guard.data, PRIMARY_LEAF)
        return codec.decode(table.schema, page.read(guard.data, rid.slot_num))


def stats(table: RelationFile, spec: IndexSpec):
    """Mede altura, ocupação por nível e espaço auxiliar da árvore."""
    from .statistics import measure

    return measure(_Tree(table, spec))
