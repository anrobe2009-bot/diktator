from tests import stille  # noqa: F401

import signal
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from kern import aufnahme
from tests.attrappen import Fabrik, wav_schreiben


class AufnahmeTest(unittest.TestCase):
    def setUp(self):
        temporaer = tempfile.TemporaryDirectory(prefix="aufnahme-test-")
        self.addCleanup(temporaer.cleanup)
        self.ordner = Path(temporaer.name)
        self.ziel = self.ordner / "a.wav"

    def test_wav_im_richtigen_format(self):
        fabrik = Fabrik()
        ergebnis = aufnahme.aufnehmen(self.ziel, lambda: True, prozess_fabrik=fabrik,
                                      werkzeug="pw-record")
        with wave.open(str(ergebnis), "rb") as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), w.getsampwidth()),
                             (16000, 1, 2))
        befehl = fabrik.prozesse[0].befehl
        self.assertEqual(befehl[0], "pw-record")
        for teil in ("--rate", "16000", "--channels", "1", "s16"):
            self.assertIn(teil, befehl)
        self.assertEqual(fabrik.prozesse[0].signale, [signal.SIGINT])

    def test_alle_werkzeuge_verlangen_16khz_mono(self):
        for name, bauen in aufnahme.WERKZEUGE.items():
            befehl = " ".join(bauen(self.ziel))
            self.assertIn("16000", befehl, name)
            self.assertTrue(befehl.endswith(str(self.ziel)), name)
            self.assertRegex(befehl, r"(--channels[ =]1|-c 1)", name)

    def test_werkzeug_in_reihenfolge(self):
        with patch("kern.aufnahme.shutil.which",
                   side_effect=lambda name: "/x" if name == "parecord" else None):
            self.assertEqual(aufnahme.werkzeug_finden(), "parecord")

    def test_kein_werkzeug(self):
        with patch("kern.aufnahme.shutil.which", return_value=None):
            with self.assertRaises(aufnahme.KeinMikrofon):
                aufnahme.aufnehmen(self.ziel, lambda: True, prozess_fabrik=Fabrik())

    def test_kein_mikrofon_werkzeug_endet_sofort(self):
        with self.assertRaises(aufnahme.KeinMikrofon):
            aufnahme.aufnehmen(self.ziel, lambda: False, prozess_fabrik=Fabrik(
                stirbt=True, proben=None), werkzeug="pw-record")

    def test_kein_mikrofon_keine_datei(self):
        with self.assertRaises(aufnahme.KeinMikrofon):
            aufnahme.aufnehmen(self.ziel, lambda: True, prozess_fabrik=Fabrik(proben=None),
                               werkzeug="pw-record")

    def test_werkzeug_nicht_startbar(self):
        def fabrik(_befehl):
            raise FileNotFoundError("pw-record")
        with self.assertRaises(aufnahme.KeinMikrofon):
            aufnahme.aufnehmen(self.ziel, lambda: True, prozess_fabrik=fabrik,
                               werkzeug="pw-record")

    def test_falsches_format_und_leer(self):
        for einstellungen, fehler in (({"rate": 44100}, aufnahme.FalschesFormat),
                                      ({"kanaele": 2}, aufnahme.FalschesFormat),
                                      ({"proben": []}, aufnahme.LeereAufnahme)):
            self.ziel.unlink(missing_ok=True)
            with self.assertRaises(fehler):
                aufnahme.aufnehmen(self.ziel, lambda: True, prozess_fabrik=Fabrik(
                    **einstellungen), werkzeug="pw-record")

    def test_haengendes_werkzeug_wird_hart_beendet(self):
        fabrik = Fabrik(haengt=True)
        with patch.object(aufnahme, "ENDE_WARTEN", 0.01):
            aufnahme.aufnehmen(self.ziel, lambda: True, prozess_fabrik=fabrik,
                               werkzeug="pw-record")
        self.assertTrue(fabrik.prozesse[0].getoetet)

    def test_hoechstdauer_beendet(self):
        fabrik = Fabrik()
        aufnahme.aufnehmen(self.ziel, lambda: False, hoechstens=0.05,
                           prozess_fabrik=fabrik, werkzeug="arecord")
        self.assertEqual(fabrik.prozesse[0].signale, [signal.SIGINT])

    def test_ende_auch_bei_fehler_im_ablauf(self):
        fabrik = Fabrik()

        def ende():
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            aufnahme.aufnehmen(self.ziel, ende, prozess_fabrik=fabrik, werkzeug="pw-record")
        self.assertEqual(fabrik.prozesse[0].returncode, 0)


class ArbeitsordnerTest(unittest.TestCase):
    def setUp(self):
        temporaer = tempfile.TemporaryDirectory(prefix="ordner-test-")
        self.addCleanup(temporaer.cleanup)
        self.basis = Path(temporaer.name)
        patcher = patch("tempfile.tempdir", str(self.basis))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_eigene_dateien_und_ordner_weg(self):
        with aufnahme.Arbeitsordner() as ordner:
            wav_schreiben(ordner.datei("a.wav"), [1, 2, 3])
            ordner.datei("stopp").touch()
            ordner.datei("nie_angelegt")
            pfad = ordner.pfad
            self.assertEqual(pfad.parent, self.basis)
        self.assertFalse(pfad.exists())
        self.assertEqual(list(self.basis.iterdir()), [])

    def test_fremde_datei_bleibt(self):
        with self.assertLogs("diktat2.aufnahme", "WARNING"):
            with aufnahme.Arbeitsordner() as ordner:
                ordner.datei("a.wav").touch()
                fremd = ordner.pfad / "fremd.txt"
                fremd.write_text("nicht von uns", encoding="utf-8")
        self.assertTrue(fremd.exists())
        self.assertFalse((fremd.parent / "a.wav").exists())

    def test_aufraeumen_auch_bei_fehler(self):
        with self.assertRaises(RuntimeError):
            with aufnahme.Arbeitsordner() as ordner:
                ordner.datei("a.wav").touch()
                raise RuntimeError
        self.assertEqual(list(self.basis.iterdir()), [])
