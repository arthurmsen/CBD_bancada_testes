"""Cobertura do planejamento. Acrescentar aqui a integração com SQLite e CSV."""
import unittest

from src.benchmark.scenarios import join_cases, selection_cases


class ScenarioTests(unittest.TestCase):
    def test_join_matrix(self):
        """Preservar o cruzamento de algoritmos, acessos e tamanhos da avaliação."""
        cases = list(join_cases())
        self.assertEqual(len(cases), 45)
        self.assertEqual(len(set(cases)), 45)

    def test_selection_matrix(self):
        """Reservar 1% e 50% para as faixas e uma consulta pontual por acesso."""
        cases = list(selection_cases())
        for access in ("scan", "primary", "secondary"):
            self.assertEqual([(c.predicate, c.target_fraction) for c in cases if c.access == access],
                             [("equal", None), ("between", 0.01), ("between", 0.50)])
