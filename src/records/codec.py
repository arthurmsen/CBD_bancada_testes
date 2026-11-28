"""Conversão entre o registro lógico e o formato binário do plano."""
from src.contracts import Row, Schema


def encode(schema: Schema, row: Row) -> bytes:
    """Serializar campos, bitmap de nulos e diretório de valores variáveis."""
    raise NotImplementedError("Frente 1: codificação do registro")


def decode(schema: Schema, data: bytes) -> Row:
    """Validar limites e reconstruir os valores de uma tupla para os operadores."""
    raise NotImplementedError("Frente 1: decodificação do registro")
