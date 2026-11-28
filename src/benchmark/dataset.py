"""Esquema e geração da base universitária da frente 6."""
from collections.abc import Iterator
from random import Random

from src.contracts import Field, Row, Schema


REFERENCE_COUNTS = {
    "Curso": 15, "Disciplina": 75, "Turma": 300, "Aluno": 5_000,
    "Inscricao_Aluno_Turma": 25_000, "Detalhes_do_Aluno": 5_000,
}
SAMPLE_COUNTS = {
    **REFERENCE_COUNTS, "Aluno": 100, "Inscricao_Aluno_Turma": 500,
    "Detalhes_do_Aluno": 100,
}
REFERENCE_SEED = 480
FOREIGN_KEYS = {
    "Disciplina": {"curso_id": ("Curso", "curso_id")},
    "Turma": {"disciplina_id": ("Disciplina", "disciplina_id")},
    "Aluno": {"curso_id": ("Curso", "curso_id")},
    "Inscricao_Aluno_Turma": {"cpf": ("Aluno", "cpf"), "turma_id": ("Turma", "turma_id")},
    "Detalhes_do_Aluno": {"cpf": ("Aluno", "cpf")},
}

_SCHEMAS = (
    Schema("Curso", (Field("curso_id", "INT"), Field("nome_curso", "VARCHAR")), "curso_id"),
    Schema("Disciplina", (Field("disciplina_id", "INT"), Field("curso_id", "INT"),
                          Field("nome_disciplina", "VARCHAR")), "disciplina_id"),
    Schema("Turma", (Field("turma_id", "INT"), Field("disciplina_id", "INT"),
                     Field("periodo", "CHAR", width=6)), "turma_id"),
    Schema("Aluno", (Field("cpf", "CHAR", width=11), Field("curso_id", "INT"),
                     Field("nome_aluno", "VARCHAR"), Field("perfil_academico", "VARCHAR")), "cpf"),
    Schema("Inscricao_Aluno_Turma", (
        Field("inscricao_id", "INT"), Field("cpf", "CHAR", width=11), Field("turma_id", "INT"),
        Field("nota", "INT"), Field("observacao", "VARCHAR"),
    ), "inscricao_id"),
    Schema("Detalhes_do_Aluno", (Field("cpf", "CHAR", width=11),
                                 Field("email", "VARCHAR")), "cpf"),
)


def university_schemas() -> tuple[Schema, ...]:
    """Publicar os esquemas usados tanto na carga física quanto no espelho SQLite."""
    return _SCHEMAS


def generate(schema: Schema, seed: int, counts: dict[str, int]) -> Iterator[Row]:
    """Gerar uma relação reproduzível respeitando os domínios das PKs e FKs."""
    name = schema.relation
    if schema not in _SCHEMAS:
        raise ValueError(f"esquema universitário desconhecido: {name}")
    size = counts[name]
    if any(type(count) is not int or count < 0 for count in counts.values()):
        raise ValueError("as cardinalidades devem ser inteiros não negativos")
    for parent, _ in FOREIGN_KEYS.get(name, {}).values():
        if size and not counts.get(parent, 0):
            raise ValueError(f"{name} requer registros em {parent}")
    if name == "Detalhes_do_Aluno" and size != counts.get("Aluno", 0):
        raise ValueError("Detalhes_do_Aluno deve ter a mesma cardinalidade de Aluno")

    rng = Random(f"{seed}:{name}")
    grades = list(range(100))
    for number in range(1, size + 1):
        if name == "Curso":
            yield {"curso_id": number, "nome_curso": f"Curso {number:02d}"}
        elif name == "Disciplina":
            yield {"disciplina_id": number, "curso_id": rng.randint(1, counts["Curso"]),
                   "nome_disciplina": f"Disciplina {number:03d}"}
        elif name == "Turma":
            yield {"turma_id": number, "disciplina_id": rng.randint(1, counts["Disciplina"]),
                   "periodo": f"{2024 + rng.randrange(3)}.{rng.randint(1, 2)}"}
        elif name == "Aluno":
            yield {"cpf": f"{number:011d}", "curso_id": rng.randint(1, counts["Curso"]),
                   "nome_aluno": f"Estudante {number:05d}",
                   "perfil_academico": "Histórico acadêmico sintético. " * rng.randint(3, 5)}
        elif name == "Inscricao_Aluno_Turma":
            if (number - 1) % len(grades) == 0:
                rng.shuffle(grades)
            yield {"inscricao_id": number, "cpf": f'{rng.randint(1, counts["Aluno"]):011d}',
                   "turma_id": rng.randint(1, counts["Turma"]), "nota": grades[(number - 1) % len(grades)],
                   "observacao": "Inscrição acadêmica sintética. " * rng.randint(4, 6)}
        else:
            yield {"cpf": f"{number:011d}", "email": f"aluno{number}@example.invalid"}
