"""Integração da carga, operações relacionais, medição e exportação."""
from collections.abc import Iterable
from pathlib import Path

from src.benchmark.scenarios import JoinCase, SelectionCase
from src.contracts import StorageContext


def measure(case: JoinCase | SelectionCase, context: StorageContext, seed: int,
            repetition: int) -> dict[str, object]:
    """Resolver caminhos físicos e medir uma execução validada, isolando carga e consulta."""
    raise NotImplementedError("Frente 6: execução, custo estimado e contadores")


def export_csv(measurements: Iterable[dict[str, object]], destination: Path) -> None:
    """Exportar as medições por repetição para a análise de custos do relatório."""
    raise NotImplementedError("Frente 6: resultados tabulares")
