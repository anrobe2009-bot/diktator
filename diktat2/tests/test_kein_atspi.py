"""Verbotene Desktop-Schnittstellen auch in Kommentaren erkennen."""

from tests import stille  # noqa: F401

from pathlib import Path
import unittest


class VerboteneSchnittstellenTest(unittest.TestCase):
    def test_keine_verbotenen_schnittstellen(self):
        wurzel = Path(__file__).resolve().parents[1]
        fundstellen = []
        for datei in sorted(wurzel.rglob("*.py")):
            if datei.resolve() == Path(__file__).resolve():
                continue
            for nummer, zeile in enumerate(datei.read_text(encoding="utf-8").splitlines(), 1):
                if any(wort in zeile for wort in ("Atspi", "pyatspi", "gi.repository.Atspi")):
                    fundstellen.append(f"{datei.relative_to(wurzel)}:{nummer}")
        self.assertFalse(fundstellen, "Verbotene Schnittstellen: " + ", ".join(fundstellen))
