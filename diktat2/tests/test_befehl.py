from tests import stille  # noqa: F401

import contextlib
from dataclasses import replace
import io
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kern import befehl, erkennen
from tests.attrappen import TON, Fabrik, Modell, wav_schreiben
from ton import klang

GEHEIM = "Geheimer Diktattext über Brückenauftrag"


class BefehlTest(unittest.TestCase):
    def setUp(self):
        temporaer = tempfile.TemporaryDirectory(prefix="befehl-test-")
        self.addCleanup(temporaer.cleanup)
        self.ordner = Path(temporaer.name)
        self.tempbasis = self.ordner / "tmp"
        self.tempbasis.mkdir()
        patcher = patch("tempfile.tempdir", str(self.tempbasis))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.modell = Modell(GEHEIM)
        laden = befehl.einstellungen.laden
        patcher = patch.object(befehl.einstellungen, "laden",
                               side_effect=lambda pfad: replace(laden(pfad), erkennung="bisher"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def aufruf(self, argumente, **attrappen):
        aus, fehler = io.StringIO(), io.StringIO()
        attrappen.setdefault("werkzeug", "pw-record")
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(fehler):
            code = befehl.haupt(argumente, **attrappen)
        self.assertNotIn("Traceback", fehler.getvalue())
        return code, aus.getvalue(), fehler.getvalue()

    def protokoll(self):
        return Path(os.environ["DIKTAT2_LOG_DATEI"]).read_text(encoding="utf-8")

    def assertTempLeer(self):
        self.assertEqual(list(self.tempbasis.iterdir()), [])

    def test_falsche_argumente(self):
        for argumente in ([], ["unbekannt"], ["aufnehmen"], ["aufnehmen", "--sekunden", "0"],
                          ["aufnehmen", "--sekunden", "x"], ["erkennen"],
                          ["diktieren", "--hoechstens", "-1"]):
            code, aus, _ = self.aufruf(argumente, prozess_fabrik=Fabrik())
            self.assertEqual(code, befehl.FALSCHER_AUFRUF, argumente)
            self.assertEqual(aus, "")

    def test_aufnehmen_feste_zeit(self):
        ziel = self.ordner / "neu.wav"
        fabrik = Fabrik()
        code, aus, _ = self.aufruf(["aufnehmen", "--sekunden", "0.05", "--ziel", str(ziel)],
                                   prozess_fabrik=fabrik)
        self.assertEqual(code, 0)
        self.assertEqual(aus.strip(), str(ziel.resolve()))
        self.assertTrue(ziel.is_file())
        self.assertTempLeer()

    def test_aufnehmen_ueberschreibt_nichts(self):
        ziel = self.ordner / "da.wav"
        ziel.write_bytes(b"alt")
        code, aus, fehler = self.aufruf(["aufnehmen", "--sekunden", "1", "--ziel", str(ziel)],
                                        prozess_fabrik=Fabrik())
        self.assertEqual(code, befehl.FEHLER)
        self.assertIn("gibt es schon", fehler)
        self.assertEqual(ziel.read_bytes(), b"alt")

    def test_erkennen_datei(self):
        wav = self.ordner / "t.wav"
        wav_schreiben(wav, TON)
        code, aus, fehler = self.aufruf(["erkennen", str(wav)], modell=self.modell)
        self.assertEqual((code, aus, fehler), (0, GEHEIM + "\n", ""))
        self.assertTrue(wav.exists())
        code, _, fehler = self.aufruf(["erkennen", str(self.ordner / "fehlt.wav")],
                                      modell=self.modell)
        self.assertEqual(code, befehl.FEHLER)
        self.assertIn("gibt es nicht", fehler)

    def test_diktieren_nur_text_auf_stdout(self):
        fabrik = Fabrik(stopp_anlegen=True)
        code, aus, fehler = self.aufruf(["diktieren"], modell=self.modell,
                                        prozess_fabrik=fabrik)
        self.assertEqual(code, 0)
        self.assertEqual(aus, GEHEIM + "\n")
        self.assertIn("Zum Beenden", fehler)
        self.assertEqual(self.modell.kwargs["language"], "de")
        self.assertTempLeer()

    def test_nur_fuellwoerter_ohne_ausgabe_und_fehler(self):
        with patch.object(befehl, "_erkennen", return_value=""):
            code, aus, fehler = self.aufruf(
                ["diktieren"], modell=self.modell,
                prozess_fabrik=Fabrik(stopp_anlegen=True))
        self.assertEqual((code, aus), (befehl.KEIN_TEXT_NACH_FILTER, ""))
        self.assertNotIn("Fehler", fehler)
        self.assertTempLeer()

    def test_diktieren_wartet_auf_stoppdatei(self):
        stopp = self.ordner / "stopp-extern"
        fabrik = Fabrik()
        zeitgeber = threading.Timer(0.3, stopp.touch)
        beginn = time.monotonic()
        zeitgeber.start()
        self.addCleanup(zeitgeber.cancel)
        code, aus, _ = self.aufruf(["diktieren", "--stopp-datei", str(stopp)],
                                   modell=self.modell, prozess_fabrik=fabrik)
        self.assertEqual((code, aus), (0, GEHEIM + "\n"))
        self.assertGreaterEqual(time.monotonic() - beginn, 0.3)
        self.assertEqual(len(fabrik.prozesse[0].signale), 1)
        self.assertTrue(stopp.exists(), "fremde Stopp-Datei bleibt")
        self.assertTempLeer()

    def test_vorhandene_stoppdatei_abgelehnt(self):
        stopp = self.ordner / "stopp"
        stopp.touch()
        code, _, fehler = self.aufruf(["diktieren", "--stopp-datei", str(stopp)],
                                      modell=self.modell, prozess_fabrik=Fabrik())
        self.assertEqual(code, befehl.FEHLER)
        self.assertIn("Stopp-Datei gibt es schon", fehler)

    def test_wortliste_wird_uebergeben(self):
        self.aufruf(["diktieren"], modell=self.modell,
                    prozess_fabrik=Fabrik(stopp_anlegen=True))
        self.assertEqual(self.modell.kwargs["initial_prompt"],
                         ", ".join(erkennen.woerter_laden()))
        liste = self.ordner / "w.txt"
        liste.write_text("Zorin\nCWB\n", encoding="utf-8")
        self.aufruf(["diktieren", "--wortliste", str(liste)], modell=self.modell,
                    prozess_fabrik=Fabrik(stopp_anlegen=True))
        self.assertEqual(self.modell.kwargs["initial_prompt"], "Zorin, CWB")

    def test_kein_mikrofon(self):
        code, aus, fehler = self.aufruf(["diktieren"], modell=self.modell,
                                        prozess_fabrik=Fabrik(stirbt=True, proben=None))
        self.assertEqual((code, aus), (befehl.KEIN_MIKROFON, ""))
        self.assertIn("Kein Mikrofon", fehler)
        self.assertEqual(self.modell.aufrufe, 0)
        self.assertTempLeer()
        with patch("kern.aufnahme.shutil.which", return_value=None):
            code, _, fehler = self.aufruf(["aufnehmen", "--sekunden", "1", "--ziel",
                                           str(self.ordner / "x.wav")], werkzeug=None)
        self.assertEqual(code, befehl.KEIN_MIKROFON)
        self.assertIn("Aufnahmewerkzeug", fehler)

    def test_leere_aufnahme(self):
        for proben in ([], [0] * 16000):
            code, aus, fehler = self.aufruf(
                ["diktieren"], modell=self.modell,
                prozess_fabrik=Fabrik(stopp_anlegen=True, proben=proben))
            self.assertEqual((code, aus), (befehl.LEERE_AUFNAHME, ""), proben[:1])
            self.assertIn("leer", fehler)
        self.assertTempLeer()

    def test_startton_plus_stille_beendet_ohne_text_und_mit_stoppsignal(self):
        proben = klang.werte_start()[::3] + [0] * 16000
        fabrik = Fabrik(stopp_anlegen=True, proben=proben)
        code, aus, _ = self.aufruf(
            ["diktieren", "--anfang-verwerfen", str(klang.start_sperrdauer())],
            modell=self.modell, prozess_fabrik=fabrik)
        self.assertEqual((code, aus), (befehl.LEERE_AUFNAHME, ""))
        self.assertEqual(self.modell.aufrufe, 0)
        self.assertEqual(len(fabrik.prozesse[0].signale), 1)
        self.assertTempLeer()

    def test_kernstartzeit_wird_nicht_nochmals_von_sprache_abgeschnitten(self):
        for vergangen in (0.0, 0.030, 0.200):
            with self.subTest(vergangen=vergangen):
                sperre = klang.start_sperrdauer()
                restton = klang.werte_start()[::3][round(vergangen * 16000):]
                proben = restton + TON
                fabrik = Fabrik(stopp_anlegen=True, proben=proben)
                original = erkennen.aufnahme_lesen
                gesehen = []

                def lesen(pfad, **optionen):
                    daten = original(pfad, **optionen)
                    gesehen.extend(daten * 32768)
                    return daten

                with patch.object(befehl.aufnahme.time, "monotonic", return_value=100.0 + vergangen):
                    with patch.object(erkennen, "aufnahme_lesen", side_effect=lesen):
                        code, _, _ = self.aufruf(
                            ["diktieren", "--anfang-verwerfen", str(sperre),
                             "--startton-zeit", "100.0"],
                            modell=self.modell, prozess_fabrik=fabrik)
                self.assertEqual(code, 0)
                self.assertEqual(gesehen, TON)

    def test_startton_zeitpunkt_ungueltig(self):
        for wert in ("nan", "inf", "-1", "falsch"):
            code, _, _ = self.aufruf(["diktieren", "--startton-zeit", wert],
                                     modell=self.modell, prozess_fabrik=Fabrik())
            self.assertEqual(code, befehl.FALSCHER_AUFRUF)

    def test_modell_fehlt(self):
        with patch.object(erkennen, "_modelle", {}), \
                patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(
                    WhisperModel=Mock(side_effect=OSError("fehlt")))}):
            code, aus, fehler = self.aufruf(["diktieren"],
                                            prozess_fabrik=Fabrik(stopp_anlegen=True))
        self.assertEqual((code, aus), (befehl.MODELL_FEHLT, ""))
        self.assertIn("nicht ladbar", fehler)
        self.assertTempLeer()

    def test_nur_small_und_einmal_geladen(self):
        fabrik = Mock(return_value=self.modell)
        with patch.object(erkennen, "_modelle", {}), \
                patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(
                    WhisperModel=fabrik)}):
            for _ in range(2):
                code, _, _ = self.aufruf(["diktieren"],
                                         prozess_fabrik=Fabrik(stopp_anlegen=True))
                self.assertEqual(code, 0)
        fabrik.assert_called_once()
        name = erkennen.einstellungen_laden()  # der Live-Pfad folgt einstellungen.json
        self.assertEqual(fabrik.call_args.args[0], erkennen.MODELL_QUELLEN.get(name, name))
        self.assertEqual(fabrik.call_args.kwargs["compute_type"], "int8")

    def test_protokoll_ohne_klartext(self):
        self.aufruf(["diktieren"], modell=self.modell,
                    prozess_fabrik=Fabrik(stopp_anlegen=True))
        protokoll = self.protokoll()
        self.assertIn(f"Text erkannt: {len(GEHEIM)} Zeichen", protokoll)
        self.assertIn("Aufnahme beendet", protokoll)
        self.assertIn("Erkannt in", protokoll)
        for teil in ("Geheimer", "Diktattext"):
            self.assertNotIn(teil, protokoll)

    def test_abbruch_ruhig(self):
        def fabrik(_befehl):
            raise KeyboardInterrupt
        code, aus, fehler = self.aufruf(["diktieren"], modell=self.modell,
                                        prozess_fabrik=fabrik)
        self.assertEqual((code, aus), (befehl.ABGEBROCHEN, ""))
        self.assertTempLeer()

    def test_unerwarteter_fehler_ruhig(self):
        def fabrik(_befehl):
            raise RuntimeError("intern")
        code, _, fehler = self.aufruf(["diktieren"], modell=self.modell,
                                      prozess_fabrik=fabrik)
        self.assertEqual(code, befehl.FEHLER)
        self.assertIn("Einzelheiten im Protokoll", fehler)


class EinstiegTest(unittest.TestCase):
    def test_python_m_diktat2(self):
        projekt = Path(__file__).resolve().parents[1]
        ergebnis = subprocess.run([sys.executable, "-m", "diktat2"], cwd=projekt.parent,
                                  capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(ergebnis.returncode, befehl.FALSCHER_AUFRUF)
        self.assertEqual(ergebnis.stdout, "")
        self.assertIn("aufnehmen", ergebnis.stderr)
        self.assertNotIn("Traceback", ergebnis.stderr)
