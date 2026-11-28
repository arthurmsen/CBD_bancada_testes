"""Contratos de seleção. Acrescentar aqui as verificações do nested-loop em 18/19 páginas."""
from contextlib import contextmanager
import unittest

from src.contracts import Located, RID
from src.operators.selection import equal


class SelectionTests(unittest.TestCase):
    def test_closing_selection_releases_cursor(self):
        """Garantir o fechamento do cursor quando o consumidor interrompe uma seleção."""
        class ExamplePath:
            closed = False

            @contextmanager
            def equal(self, key):
                """Simular um cursor da frente de armazenamento com uma linha conhecida."""
                try:
                    yield iter([Located(RID(1, 0), {"dre": key})])
                finally:
                    self.closed = True

        path = ExamplePath()
        result = equal(path, 123)
        self.assertEqual(next(result), {"dre": 123})
        result.close()
        self.assertTrue(path.closed)
