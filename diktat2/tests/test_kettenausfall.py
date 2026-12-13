"""Kettenausfall: hörbare Meldung und Neustartgrenze, nur mit Attrappen."""

from tests import stille  # noqa: F401

import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


logger = logging.getLogger(__name__)
SKRIPT = Path(__file__).resolve().parents[2] / "tools" / "diktator_start.sh"

# Kindprozess, der sofort endet; jeder Start wird mitgezählt.
KIND = f"#!{sys.executable}\nimport os\nopen(os.environ['ZAEHLER'], 'a').write('x')\n"
# Attrappe für spd-say: schreibt den Satz in eine Datei, spricht nichts.
SPRECHER = f"#!{sys.executable}\nimport os, sys\nopen(os.environ['SPRACHE'], 'a').write(sys.argv[-1] + '\\n')\n"


class KettenausfallTest(unittest.TestCase):
    def setUp(self):
        self.temporaer = tempfile.TemporaryDirectory(prefix="kettenausfall-")
        self.addCleanup(self.temporaer.cleanup)
        wurzel = Path(self.temporaer.name)
        self.laufzeit = wurzel / "laufzeit"
        self.laufzeit.mkdir(mode=0o700)
        self.zaehler = wurzel / "zaehler"
        self.sprache = wurzel / "sprache"
        kind = wurzel / "kind"
        kind.write_text(KIND, encoding="utf-8")
        kind.chmod(0o700)
        pfad = wurzel / "pfad"
        pfad.mkdir()
        sprecher = pfad / "spd-say"
        sprecher.write_text(SPRECHER, encoding="utf-8")
        sprecher.chmod(0o700)
        self.umgebung = os.environ.copy()
        self.umgebung.update(DIKTATOR_TEST_LAUFZEITORDNER=str(self.laufzeit),
                             DIKTATOR_TEST_BEFEHL=str(kind), DIKTATOR_TEST_PFAD=str(pfad),
                             DIKTATOR_NEUSTART_PAUSE="0", ZAEHLER=str(self.zaehler),
                             SPRACHE=str(self.sprache), XDG_RUNTIME_DIR=str(wurzel))
        self.addCleanup(self.aufraeumen)

    def aufraeumen(self):
        subprocess.run(["sh", str(SKRIPT.with_name("diktator_stop.sh"))],
                       env=self.umgebung, capture_output=True, timeout=15, check=False)

    def starten(self):
        try:
            ergebnis = subprocess.run(["sh", str(SKRIPT)], env=self.umgebung,
                                      capture_output=True, text=True, timeout=15, check=False)
        except (OSError, subprocess.TimeoutExpired):
            logger.exception("Startskript fehlgeschlagen")
            raise
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)

    def gesprochen(self):
        try:
            return self.sprache.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []

    def test_fuenf_neustarts_dann_gestoppt(self):
        self.starten()
        frist = time.monotonic() + 10
        while "Diktator gestoppt" not in self.gesprochen() and time.monotonic() < frist:
            time.sleep(0.05)
        sätze = self.gesprochen()
        self.assertEqual(sätze.count("Diktator gestoppt"), 1)
        self.assertEqual(sätze.count("Diktator ist ausgefallen, startet neu"), 5)
        self.assertEqual(len(self.zaehler.read_text()), 6)
        frist = time.monotonic() + 5
        while (self.laufzeit / "kette.pid").exists() and time.monotonic() < frist:
            time.sleep(0.05)
        self.assertFalse((self.laufzeit / "kette.pid").exists())
        log = (self.laufzeit / "kette.log").read_text(encoding="utf-8")
        self.assertEqual(log.count("Ausfall eines Kindprozesses"), 6)
        self.assertEqual(log.count("Neustart der Kette"), 5)

    def test_ohne_spd_say_keine_meldung_aber_neustart(self):
        self.umgebung["DIKTATOR_TEST_PFAD"] = ""
        self.starten()
        frist = time.monotonic() + 10
        while time.monotonic() < frist:
            if self.zaehler.exists() and len(self.zaehler.read_text()) >= 6:
                break
            time.sleep(0.05)
        self.assertEqual(len(self.zaehler.read_text()), 6)
        self.assertEqual(self.gesprochen(), [])


if __name__ == "__main__":
    unittest.main()
