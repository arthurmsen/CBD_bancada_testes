"""Conversão entre o registro lógico e o formato binário do plano."""
from collections.abc import Callable, Mapping
from struct import Struct

from src.contracts import Field, Row, Scalar, Schema

_WORD = Struct("<H")
_POINTER = Struct("<HH")
_NUMBERS = {"INT": Struct("<i"), "FLOAT": Struct("<d")}
_MAX_OFFSET = 0xFFFF


def _layout(schema: Schema):
    nullable = sum(field.nullable for field in schema.fields)
    if nullable > 16:
        raise ValueError("o bitmap comporta até 16 campos anuláveis")
    bitmap_size = 1 if nullable <= 8 else 2
    fields = []
    offset = bitmap_size
    null_bit = 0
    for field in schema.fields:
        if field.kind not in {"INT", "FLOAT", "CHAR", "VARCHAR"}:
            raise ValueError(f"tipo inválido: {field.kind}")
        if field.kind == "CHAR" and (field.width is None or field.width <= 0):
            raise ValueError(f"largura de CHAR inválida: {field.name}")
        variable = field.repeated or field.kind == "VARCHAR"
        if variable:
            size = _POINTER.size
        elif field.kind == "CHAR":
            size = field.width
        else:
            size = _NUMBERS[field.kind].size
        fields.append((field, offset, size, variable, null_bit if field.nullable else None))
        offset += size
        null_bit += field.nullable
    if offset > _MAX_OFFSET:
        raise ValueError("cabeçalho do registro grande demais")
    return bitmap_size, offset, fields


def _encode_scalar(field: Field, value: Scalar) -> bytes:
    if field.kind == "INT":
        if type(value) is not int or not -(2**31) <= value < 2**31:
            raise ValueError(f"{field.name} exige um INT de 32 bits")
        return _NUMBERS["INT"].pack(value)
    if field.kind == "FLOAT":
        if type(value) not in (int, float):
            raise ValueError(f"{field.name} exige um número")
        return _NUMBERS["FLOAT"].pack(value)
    if not isinstance(value, str):
        raise ValueError(f"{field.name} exige texto")
    data = value.encode("utf-8")
    if field.kind == "CHAR":
        if len(data) > field.width:
            raise ValueError(f"{field.name} excede a largura de CHAR em bytes")
        data = data.ljust(field.width, b" ")
    return data


def _decode_scalar(field: Field, data: bytes) -> Scalar:
    if field.kind in _NUMBERS:
        number = _NUMBERS[field.kind]
        if len(data) != number.size:
            raise ValueError(f"comprimento inválido para {field.name}")
        return number.unpack(data)[0]
    if field.kind == "CHAR":
        if len(data) != field.width:
            raise ValueError(f"comprimento inválido para {field.name}")
        data = data.rstrip(b" ")
    return data.decode("utf-8")


def _encode_repeated(field: Field, values: tuple[Scalar, ...]) -> bytes:
    if not isinstance(values, tuple) or len(values) > _MAX_OFFSET:
        raise ValueError(f"{field.name} exige uma tupla de até 65535 valores")
    payload = bytearray(_WORD.pack(len(values)))
    for value in values:
        item = _encode_scalar(field, value)
        if len(payload) + _WORD.size + len(item) > _MAX_OFFSET:
            raise ValueError(f"campo multivalorado grande demais: {field.name}")
        payload.extend(_WORD.pack(len(item)))
        payload.extend(item)
    return bytes(payload)


def _decode_repeated(field: Field, data: bytes) -> tuple[Scalar, ...]:
    if len(data) < _WORD.size:
        raise ValueError(f"contagem ausente em {field.name}")
    count = _WORD.unpack_from(data)[0]
    offset = _WORD.size
    values = []
    for _ in range(count):
        if offset + _WORD.size > len(data):
            raise ValueError(f"comprimento ausente em {field.name}")
        size = _WORD.unpack_from(data, offset)[0]
        offset += _WORD.size
        end = offset + size
        if end > len(data):
            raise ValueError(f"valor truncado em {field.name}")
        values.append(_decode_scalar(field, data[offset:end]))
        offset = end
    if offset != len(data):
        raise ValueError(f"bytes excedentes em {field.name}")
    return tuple(values)


def encode(schema: Schema, row: Row) -> bytes:
    """Serializa bitmap, campos fixos, ponteiros e, por fim, os valores variáveis."""
    bitmap_size, header_size, fields = _layout(schema)
    record = bytearray(header_size)
    bitmap = 0
    for field, offset, size, variable, null_bit in fields:
        value = row.get(field.name)
        if value is None:
            if null_bit is None:
                raise ValueError(f"campo obrigatório ausente ou nulo: {field.name}")
            bitmap |= 1 << null_bit
            continue
        item = _encode_repeated(field, value) if field.repeated else _encode_scalar(field, value)
        if variable:
            if len(record) + len(item) > _MAX_OFFSET:
                raise ValueError("registro grande demais para offsets de 16 bits")
            _POINTER.pack_into(record, offset, len(record), len(item))
            record.extend(item)
        else:
            record[offset:offset + size] = item
    record[:bitmap_size] = bitmap.to_bytes(bitmap_size, "little")
    return bytes(record)


def decode(
    schema: Schema,
    data: bytes,
    *,
    derived: Mapping[str, Callable[[Row], Scalar | tuple[Scalar, ...] | None]] | None = None,
) -> Row:
    """Reconstrói a tupla e calcula as projeções derivadas fornecidas pelo chamador."""
    bitmap_size, header_size, fields = _layout(schema)
    if not header_size <= len(data) <= _MAX_OFFSET:
        raise ValueError("comprimento de registro inválido")
    bitmap = int.from_bytes(data[:bitmap_size], "little")
    if bitmap >> sum(field.nullable for field in schema.fields):
        raise ValueError("bitmap de nulos fora do esquema")
    row: Row = {}
    payload_offset = header_size
    for field, offset, size, variable, null_bit in fields:
        if null_bit is not None and bitmap & (1 << null_bit):
            row[field.name] = None
            continue
        if variable:
            start, length = _POINTER.unpack_from(data, offset)
            end = start + length
            if start != payload_offset or end > len(data):
                raise ValueError(f"offset ou comprimento inválido: {field.name}")
            item = data[start:end]
            payload_offset = end
        else:
            item = data[offset:offset + size]
        row[field.name] = _decode_repeated(field, item) if field.repeated else _decode_scalar(field, item)
    if payload_offset != len(data):
        raise ValueError("bytes excedentes no registro")
    if derived is not None:
        for name, compute in derived.items():
            row[name] = compute(row)
    return row
