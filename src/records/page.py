"""Operações sobre os bytes de uma página já fixada pelo chamador."""
from struct import Struct

HEADER = Struct("<HHHHII")
SLOT = Struct("<HH")
TOMBSTONE_OFFSET = 0xFFFF


def insert(page: bytearray, record: bytes) -> int:
    """Reservar espaço contíguo e devolver o número do slot."""
    raise NotImplementedError("Frente 1: inserção no slot")


def read(page: bytearray, slot: int) -> bytes:
    """Localizar os bytes de um slot vivo e verificar offset e comprimento."""
    raise NotImplementedError("Frente 1: leitura do slot")


def delete(page: bytearray, slot: int) -> None:
    """Marcar o slot como removido preservando os identificadores vizinhos."""
    raise NotImplementedError("Frente 1: tombstone")


def compact(page: bytearray) -> None:
    """Reunir o espaço livre sem renumerar os slots vivos."""
    raise NotImplementedError("Frente 1: compactação")
