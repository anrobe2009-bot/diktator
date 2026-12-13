"""Echte Windows-Tests: laufen NUR unter Windows (GitHub Actions, windows-latest oder von Hand).

Unter Linux werden sie übersprungen. Sie berühren die echte Zwischenablage, den Mutex, die
Registrierung (HKCU Run, wird aufgeräumt) und den Tastaturhaken, senden aber keine Tasten und
spielen keine Töne. Mit pytest: `pytest -m windows_echt`.
"""

from tests import stille  # noqa: F401

import sys
import tempfile
import unittest
import uuid
from pathlib import Path

try:
    import pytest
    windows_echt = pytest.mark.windows_echt
except ImportError:           # der Testlauf per unittest braucht pytest nicht
    def windows_echt(klasse):
        return klasse

nur_windows = unittest.skipUnless(sys.platform == "win32", "nur unter Windows")


@windows_echt
@nur_windows
class WindowsEchtTest(unittest.TestCase):
    def test_plattform_und_pfade(self):
        import plattform
        from plattform import pfade
        self.assertEqual(plattform.name(), "windows")
        self.assertIn("Diktator", str(pfade.konfig_ordner()))
        self.assertTrue(pfade.konfig_ordner().is_absolute())

    def test_dpapi_rundreise_mit_echtem_windows(self):
        from plattform import dpapi
        with tempfile.TemporaryDirectory() as ordner:
            dpapi.speichern("sk-or-echtgeheim", "echt.key", ordner)
            roh = (Path(ordner) / "echt.key.dpapi").read_bytes()
            self.assertNotIn(b"echtgeheim", roh)
            self.assertEqual(dpapi.lesen("echt.key", ordner), "sk-or-echtgeheim")

    def test_mutex_verhindert_doppelstart(self):
        from plattform.einzelstart import Einzelstart
        name = f"Local\\Diktator-Test-{uuid.uuid4().hex}"
        erster, zweiter = Einzelstart(name), Einzelstart(name)
        self.assertTrue(erster.belegen())
        self.assertFalse(zweiter.belegen())
        erster.freigeben()
        dritter = Einzelstart(name)
        self.assertTrue(dritter.belegen())
        dritter.freigeben()

    def test_zwischenablage_text_rundreise_ohne_tasten(self):
        from einfuegen import windows
        api = windows.Win32()
        sicherung = windows.sichern(api)
        self.assertIsNotNone(sicherung)
        try:
            self.assertTrue(windows.text_setzen(api, "Prüfung äöü 123"))
            gelesen = windows.sichern(api)
            self.assertIn((windows.CF_UNICODETEXT, "Prüfung äöü 123".encode("utf-16-le") + b"\0\0"),
                          gelesen)
        finally:
            windows.wiederherstellen(api, sicherung)

    def test_vordergrundprozess_ist_text(self):
        from steuern import fenster_windows
        self.assertIsInstance(fenster_windows.vordergrund_prozessname(), str)

    def test_tastaturhaken_setzen_und_schliessen(self):
        from taste.quelle_windows import WindowsQuelle
        quelle = WindowsQuelle()
        try:
            self.assertIsNone(quelle.ereignis(0.1))
            self.assertIsInstance(quelle.tastaturzustand(), set)
        finally:
            quelle.schliessen()

    def test_autostart_run_schluessel_rundreise(self):
        from plattform import autostart
        try:
            self.assertTrue(autostart.setzen(True, befehl="notepad.exe"))
            self.assertTrue(autostart.ist_an())
        finally:
            autostart.setzen(False)
        self.assertFalse(autostart.ist_an())

    def test_nvda_nicht_vorhanden_ist_kein_fehler(self):
        from plattform import ansage
        client = ansage.NvdaClient(kandidaten=[Path("C:/gibt/es/nicht.dll")])
        self.assertFalse(client.laeuft())

    def test_winsound_und_sounddevice_ladbar(self):
        import winsound  # noqa: F401
        from kern import aufnahme_windows
        self.assertIsInstance(aufnahme_windows.eingabegeraete(), list)

    def test_ohne_mikrofon_klare_meldung(self):
        from kern import aufnahme_windows
        if aufnahme_windows.eingabegeraete():
            self.skipTest("Ein Mikrofon ist vorhanden.")
        with tempfile.TemporaryDirectory() as ordner:
            with self.assertRaises(aufnahme_windows.MikrofonFehler):
                aufnahme_windows.SounddeviceAufnahme(Path(ordner) / "a.wav")

    def test_einstiegspunkt_zeigt_hilfe(self):
        import subprocess
        projekt = Path(__file__).resolve().parents[1]
        ergebnis = subprocess.run([sys.executable, "-m", "diktat2", "--help"], cwd=projekt.parent,
                                  capture_output=True, text=True, timeout=60)
        self.assertEqual(ergebnis.returncode, 0)
        self.assertIn("starten", ergebnis.stdout)


if __name__ == "__main__":
    unittest.main()
