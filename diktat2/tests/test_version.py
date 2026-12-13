"""Version an einer Stelle, sichtbar in Titel, Über-Seite und Protokoll, Änderungsliste aktuell."""

from tests import stille  # noqa: F401

import io
from pathlib import Path
import re
import unittest

import steuern
from steuern import lauf

WURZEL = Path(__file__).resolve().parents[1]


class VersionTest(unittest.TestCase):
    def test_format_und_stand(self):
        self.assertRegex(steuern.VERSION, r"^\d+\.\d+\.\d+$")
        self.assertRegex(steuern.STAND, r"^\d{2}\.\d{2}\.\d{4}$")
        self.assertEqual(steuern.VERSION_TEXT,
                         f"Diktator Version {steuern.VERSION}, Stand {steuern.STAND}")

    def test_version_ist_nur_an_einer_stelle_festgelegt(self):
        muster = re.compile(r'^\s*VERSION\s*=\s*"\d+\.\d+\.\d+"', re.M)
        treffer = [str(p.relative_to(WURZEL)) for p in WURZEL.rglob("*.py")
                   if not any(t in p.parts for t in ("tests", ".sicherung", ".test-temp",
                                                      "__pycache__"))
                   and muster.search(p.read_text(encoding="utf-8"))]
        self.assertEqual(treffer, ["steuern/__init__.py"])

    def test_alle_stellen_lesen_die_zentrale_version(self):
        for datei in ("einstellungsmenue.py", "steuern/lauf.py"):
            quelle = (WURZEL / datei).read_text(encoding="utf-8")
            self.assertIn("VERSION", quelle, datei)
            self.assertNotRegex(quelle, r'"\d+\.\d+\.\d+"', datei)
        menue = (WURZEL / "einstellungsmenue.py").read_text(encoding="utf-8")
        self.assertIn("Einstellungen, Version {VERSION}", menue)
        self.assertIn("Version ansagen", menue.replace("&", ""))   # Vers&ion: eindeutiges Alt-Kürzel

    def test_start_schreibt_version_ins_protokoll_und_auf_die_fehlerausgabe(self):
        fehler = io.StringIO()
        with self.assertLogs(lauf.logger, "INFO") as protokoll:
            lauf.haupt(io.StringIO(""), io.StringIO(), fehler, signale=False)
        self.assertIn(f"Diktator {steuern.VERSION}", fehler.getvalue())
        self.assertIn(steuern.VERSION_TEXT, "\n".join(protokoll.output))

    def test_changelog_nennt_die_aktuelle_version_zuerst(self):
        zeilen = [z for z in (WURZEL / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
                  if z.startswith("- ")]
        self.assertGreaterEqual(len(zeilen), 1)
        treffer = re.match(r"- (\d{2}\.\d{2}\.\d{4}), (\d+\.\d+\.\d+): \S", zeilen[0])
        self.assertIsNotNone(treffer, zeilen[0])
        self.assertEqual(treffer.group(2), steuern.VERSION)
        self.assertEqual(treffer.group(1), steuern.STAND)


if __name__ == "__main__":
    unittest.main()
