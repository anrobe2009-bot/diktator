"""Nur eigene Attrappen und PID-Dateien; Aufruf ausschließlich über tests_still.sh."""

from tests import stille  # noqa: F401

import json
import logging
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest


logger = logging.getLogger(__name__)
WERKZEUGE = Path(__file__).resolve().parents[2] / "tools"

# Eigenes Programm statt Mikrofon, Taste, Ton oder echtem Diktator.
ATTRAPPE = '''import logging
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading

logging.basicConfig(level=logging.INFO)
try:
    beendet = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: beendet.set())
    if os.environ.get("ATTRAPPE_TERM_IGNORIEREN"):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    kind = None
    if os.environ.get("ATTRAPPE_ENKEL") and len(sys.argv) == 1:
        kind = subprocess.Popen([sys.executable, __file__, "enkel"])
    ziel = Path(os.environ["ATTRAPPE_EREIGNISSE"], str(os.getpid()))
    zwischen = ziel.with_suffix(".bereit")
    zwischen.write_text(str(os.getpgrp()))
    zwischen.replace(ziel)
    beendet.wait(120)
    if kind:
        kind.wait()
except Exception:
    logging.exception("Attrappe fehlgeschlagen")
    raise
'''


def aktiv(pid):
    try:
        felder = (Path("/proc") / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()
        return felder[0] != "Z"
    except FileNotFoundError:
        return False


class StartStoppTest(unittest.TestCase):
    def setUp(self):
        self.temporaer = tempfile.TemporaryDirectory(prefix="start-stopp-")
        self.addCleanup(self.temporaer.cleanup)
        self.wurzel = Path(self.temporaer.name)
        self.laufzeit = self.wurzel / "laufzeit"
        self.laufzeit.mkdir(mode=0o700)
        self.ereignisse = self.wurzel / "ereignisse"
        self.ereignisse.mkdir()
        self.attrappe = self.wurzel / "attrappe"
        self.attrappe.write_text(f"#!{sys.executable}\n" + ATTRAPPE, encoding="utf-8")
        self.attrappe.chmod(0o700)
        self.umgebung = os.environ.copy()
        self.umgebung.pop("ATTRAPPE_TERM_IGNORIEREN", None)
        self.umgebung.pop("ATTRAPPE_ENKEL", None)
        self.umgebung.update(DIKTATOR_TEST_LAUFZEITORDNER=str(self.laufzeit),
                             DIKTATOR_TEST_BEFEHL=str(self.attrappe),
                             ATTRAPPE_EREIGNISSE=str(self.ereignisse),
                             XDG_RUNTIME_DIR=str(self.wurzel))
        self.addCleanup(self.aufraeumen)

    def lauf(self, skript="diktator_start.sh"):
        try:
            return subprocess.run(["sh", str(WERKZEUGE / skript)], env=self.umgebung,
                                  capture_output=True, text=True, timeout=15, check=False)
        except (OSError, subprocess.TimeoutExpired):
            logger.exception("Start-/Stoppskript fehlgeschlagen")
            raise

    def aufraeumen(self):
        ergebnis = self.lauf("diktator_stop.sh")
        if ergebnis.returncode:
            logger.error("Attrappe konnte nicht aufgeräumt werden: %s", ergebnis.stderr)
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)

    def warte(self, bedingung):
        frist = time.monotonic() + 4
        while time.monotonic() < frist:
            if bedingung():
                return
            time.sleep(0.02)
        self.fail("Attrappe hat den erwarteten Zustand nicht erreicht")

    def gruppe(self):
        return json.loads((self.laufzeit / "kette.pid").read_text())["pid"]

    def aktive_attrappen(self):
        return {int(datei.name): int(datei.read_text())
                for datei in self.ereignisse.iterdir()
                if datei.name.isdecimal() and aktiv(int(datei.name))}

    def starten(self):
        ergebnis = self.lauf()
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertIn("Diktator gestartet", ergebnis.stderr)
        gruppe = self.gruppe()
        self.warte(lambda: gruppe in self.aktive_attrappen().values())
        return gruppe

    def test_zweiter_start_ersetzt_die_erste_kette(self):
        erste = self.starten()
        kinder = set(self.aktive_attrappen())
        zweite = self.starten()
        self.assertNotEqual(erste, zweite)
        self.assertFalse(aktiv(erste))
        self.assertTrue(all(not aktiv(pid) for pid in kinder))
        self.assertEqual(set(self.aktive_attrappen().values()), {zweite})

    def test_stopp_beendet_auch_enkel_und_entfernt_pid_datei(self):
        self.umgebung["ATTRAPPE_ENKEL"] = "1"
        gruppe = self.starten()
        self.warte(lambda: len(self.aktive_attrappen()) == 2)
        kinder = set(self.aktive_attrappen())
        ergebnis = self.lauf("diktator_stop.sh")
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertIn("Diktator beendet", ergebnis.stderr)
        self.assertFalse(aktiv(gruppe))
        self.assertTrue(all(not aktiv(pid) for pid in kinder))
        self.assertFalse((self.laufzeit / "kette.pid").exists())

    def test_stopp_ohne_kette(self):
        ergebnis = self.lauf("diktator_stop.sh")
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertIn("Diktator war nicht gestartet", ergebnis.stderr)

    def test_veraltete_pid_datei_ohne_prozess(self):
        # Eigener, bereits beendeter Prozess statt einer geratenen PID.
        kind = subprocess.Popen([sys.executable, "--version"], stdout=subprocess.DEVNULL)
        kind.wait(timeout=5)
        (self.laufzeit / "kette.pid").write_text(json.dumps(
            {"pid": kind.pid, "startzeit": "0"}), encoding="utf-8")
        ergebnis = self.lauf("diktator_stop.sh")
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertIn("war nicht gestartet", ergebnis.stderr)
        self.assertFalse((self.laufzeit / "kette.pid").exists())

    def test_fremde_prozessgruppe_wird_nicht_beendet(self):
        fremd = subprocess.Popen([sys.executable, str(self.attrappe)],
                                 env=self.umgebung, start_new_session=True)
        try:
            self.warte(lambda: fremd.pid in self.aktive_attrappen())
            felder = (Path("/proc") / str(fremd.pid) / "stat").read_text().rsplit(")", 1)[1].split()
            (self.laufzeit / "kette.pid").write_text(json.dumps(
                {"pid": fremd.pid, "startzeit": felder[19]}), encoding="utf-8")
            ergebnis = self.lauf("diktator_stop.sh")
            self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
            self.assertIn("war nicht gestartet", ergebnis.stderr)
            self.assertIsNone(fremd.poll())
            gruppe = self.starten()
            self.assertIsNone(fremd.poll())
            self.assertEqual(set(self.aktive_attrappen().values()), {fremd.pid, gruppe})
        finally:
            # Nur die selbst erzeugte fremde Attrappe, nie einen Prozess nach Namen.
            fremd.terminate()
            fremd.wait(timeout=5)

    def test_zwei_gleichzeitige_starts_ergeben_eine_kette(self):
        aufrufe = [subprocess.Popen(["sh", str(WERKZEUGE / "diktator_start.sh")],
                                    env=self.umgebung, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True) for _ in range(2)]
        try:
            for aufruf in aufrufe:
                _ausgabe, fehler = aufruf.communicate(timeout=15)
                self.assertEqual(aufruf.returncode, 0, fehler)
            gruppe = self.gruppe()
            self.warte(lambda: gruppe in self.aktive_attrappen().values())
            self.assertEqual(set(self.aktive_attrappen().values()), {gruppe})
        finally:
            for aufruf in aufrufe:
                if aufruf.poll() is None:
                    aufruf.terminate()
                    aufruf.wait(timeout=5)

    def test_term_ignoriert_nach_fuenf_sekunden_kill(self):
        self.umgebung["ATTRAPPE_TERM_IGNORIEREN"] = "1"
        gruppe = self.starten()
        kinder = set(self.aktive_attrappen())
        beginn = time.monotonic()
        ergebnis = self.lauf("diktator_stop.sh")
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertGreaterEqual(time.monotonic() - beginn, 5)
        self.assertFalse(aktiv(gruppe))
        self.assertTrue(all(not aktiv(pid) for pid in kinder))
        self.assertFalse((self.laufzeit / "kette.pid").exists())

    def test_ausfall_fuehrt_zum_neustart_und_stopp_entfernt_pid_datei(self):
        self.umgebung["DIKTATOR_NEUSTART_PAUSE"] = "0"
        gruppe = self.starten()
        for pid in self.aktive_attrappen():
            os.kill(pid, signal.SIGTERM)
        self.warte(lambda: set(self.aktive_attrappen().values()) == {gruppe})
        self.assertTrue(aktiv(gruppe))
        self.assertEqual(self.lauf("diktator_stop.sh").returncode, 0)
        self.warte(lambda: not aktiv(gruppe))
        self.assertFalse((self.laufzeit / "kette.pid").exists())

    def test_unvollstaendige_testumgebung_startet_nichts(self):
        del self.umgebung["DIKTATOR_TEST_BEFEHL"]
        try:
            ergebnis = self.lauf()
            self.assertNotEqual(ergebnis.returncode, 0)
            self.assertFalse((self.laufzeit / "kette.pid").exists())
            self.assertEqual(self.aktive_attrappen(), {})
        finally:
            self.umgebung["DIKTATOR_TEST_BEFEHL"] = str(self.attrappe)
