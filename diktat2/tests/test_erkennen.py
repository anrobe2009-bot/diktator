from tests import stille  # noqa: F401

import contextlib
import io
import os
import shutil
import struct
import logging
import math
import sys
import tempfile
import unittest
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kern import erkennen
from ton import klang


def wav_schreiben(pfad, proben, rate=16000, kanaele=1):
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(kanaele)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(proben)}h", *proben))


class Attrappe:
    def __init__(self, text="hallo welt"):
        self.text = text
        self.aufrufe = 0

    def transcribe(self, daten, **kwargs):
        self.aufrufe += 1
        self.kwargs = kwargs
        return iter([SimpleNamespace(text=f" {self.text} ")]), None


class FehlerfaelleTest(unittest.TestCase):
    def setUp(self):
        self.ordner = Path(tempfile.mkdtemp(prefix="erkennen-"))
        self.addCleanup(shutil.rmtree, self.ordner, ignore_errors=True)

    def test_datei_fehlt(self):
        with self.assertRaises(erkennen.DateiFehlt):
            erkennen.erkennen(self.ordner / "gibtsnicht.wav", modell=Attrappe())

    def test_kein_wav(self):
        datei = self.ordner / "x.wav"
        datei.write_bytes(b"das ist kein wav")
        with self.assertRaises(erkennen.FalschesFormat):
            erkennen.erkennen(datei, modell=Attrappe())

    def test_falsche_abtastrate_und_kanaele(self):
        for rate, kanaele in ((44100, 1), (16000, 2)):
            datei = self.ordner / f"{rate}_{kanaele}.wav"
            wav_schreiben(datei, [1000] * 3200, rate=rate, kanaele=kanaele)
            with self.assertRaises(erkennen.FalschesFormat):
                erkennen.erkennen(datei, modell=Attrappe())

    def test_leer_und_stille(self):
        for name, proben in (("leer", []), ("stille", [0] * 16000)):
            datei = self.ordner / f"{name}.wav"
            wav_schreiben(datei, proben)
            attrappe = Attrappe()
            with self.assertRaises(erkennen.LeereAufnahme):
                erkennen.erkennen(datei, modell=attrappe)
            self.assertEqual(attrappe.aufrufe, 0)

    def test_kurzes_signal_und_einzelimpuls_gehen_nicht_an_whisper(self):
        for proben in ([8000, -8000] * 1000, [0] * 8000 + [20000] + [0] * 7999):
            datei = self.ordner / "kurz.wav"
            wav_schreiben(datei, proben)
            modell = Attrappe("Beep")
            with self.assertRaises(erkennen.LeereAufnahme):
                erkennen.erkennen(datei, modell=modell)
            self.assertEqual(modell.aufrufe, 0)

    def test_eigener_startton_plus_stille_wird_entfernt(self):
        # Gleicher Klang wie die Wiedergabe, 48 kHz -> 16 kHz ohne Audioausgang.
        for dateiklang in (True, False):
            with self.subTest(dateiklang=dateiklang), contextlib.ExitStack() as stapel:
                if not dateiklang:
                    stapel.enter_context(patch.object(klang, "datei_werte", return_value=None))
                ton = klang.werte_start()[::3]
                sperre = klang.start_sperrdauer()
            # Aufnahme setzt gleichzeitig mit oder nach dem kurzen Startklang ein.
            for versatz in (-0.028, 0.0):
                verschoben = ([0] * round(versatz * 16000) + ton if versatz >= 0
                             else ton[round(-versatz * 16000):])
                datei = self.ordner / "start.wav"
                wav_schreiben(datei, verschoben + [0] * 16000)
                modell = Attrappe("Beep")
                with self.assertLogs(erkennen.logger, level="INFO") as protokoll:
                    with self.assertRaises(erkennen.LeereAufnahme):
                        erkennen.erkennen(datei, modell=modell, anfang_verwerfen=sperre)
                self.assertEqual(modell.aufrufe, 0)
                self.assertTrue(any("Restspitze 0.0000" in z for z in protokoll.output))

    def test_nutzsignal_nach_sperre_bleibt_unveraendert(self):
        sperre = klang.start_sperrdauer()
        ton = klang.werte_start()[::3][:round(sperre * 16000)]
        ton += [0] * (round(sperre * 16000) - len(ton))
        nutzsignal = [round(8000 * math.sin(2 * math.pi * 220 * i / 16000))
                      for i in range(16000)]
        datei = self.ordner / "nutzsignal.wav"
        wav_schreiben(datei, ton + nutzsignal)
        daten = erkennen.aufnahme_lesen(datei, anfang_verwerfen=sperre)
        self.assertEqual(len(daten), len(nutzsignal))
        self.assertEqual(list(daten * 32768), nutzsignal)

    def test_sprachbeginn_direkt_nach_ton_bleibt_auch_bei_geaenderter_tonlaenge(self):
        nutzsignal = [round(8000 * math.sin(2 * math.pi * 220 * i / 16000))
                      for i in range(16000)]
        for dauer in (0.040, 0.080, 0.120):
            for stille_proben in (0, 160):
                with self.subTest(dauer=dauer, stille=stille_proben):
                    with patch.object(klang, "START_DAUER", dauer):
                        ton = klang.werte_start()[::3]
                        sperre = klang.start_sperrdauer()
                    rest = [0] * stille_proben + nutzsignal
                    datei = self.ordner / "sofort-sprechen.wav"
                    wav_schreiben(datei, ton + rest)
                    modell = Attrappe()
                    ursprung = modell.transcribe
                    gesehen = []

                    def erkennen_mit(daten, **optionen):
                        gesehen.extend(daten * 32768)
                        return ursprung(daten, **optionen)

                    modell.transcribe = erkennen_mit
                    # Es geht um den Schnitt am Sprachbeginn; die Pegelanhebung
                    # (eigener Test in test_pegel.py) würde die Proben verändern.
                    with patch.object(erkennen, "pegel_normalisieren",
                                      lambda daten: (daten, 0.0)):
                        erkennen.erkennen(datei, modell=modell, anfang_verwerfen=sperre)
                    self.assertEqual(gesehen, rest)

    def test_vergleichsoptionen_aendern_keine_standardwerte(self):
        datei = self.ordner / "vergleich.wav"
        wav_schreiben(datei, [8000, -8000] * 8000)
        for vad in (False, True):
            for wortliste in (True, False):
                modell = Attrappe()
                erkennen.erkennen(datei, modell=modell, vad_filter=vad,
                                   mit_wortliste=wortliste)
                self.assertEqual(modell.kwargs["vad_filter"], vad)
                self.assertEqual(modell.kwargs["initial_prompt"] is not None, wortliste)
        modell = Attrappe()
        erkennen.erkennen(datei, modell=modell)
        self.assertFalse(modell.kwargs["vad_filter"])
        self.assertIsNotNone(modell.kwargs["initial_prompt"])

    def test_attrappe_liefert_text(self):
        datei = self.ordner / "ton.wav"
        wav_schreiben(datei, [8000, -8000] * 8000)
        attrappe = Attrappe()
        self.assertEqual(erkennen.erkennen(datei, modell=attrappe), "hallo welt")
        self.assertEqual(attrappe.kwargs["language"], "de")

    def test_keine_sprache_erkannt(self):
        datei = self.ordner / "ton.wav"
        wav_schreiben(datei, [8000, -8000] * 8000)
        with self.assertRaises(erkennen.LeereAufnahme):
            erkennen.erkennen(datei, modell=Attrappe(text=""))

    def test_kommandozeile_meldet_fehler_ruhig(self):
        fehlerausgabe = io.StringIO()
        with contextlib.redirect_stderr(fehlerausgabe):
            code = erkennen.haupt([str(self.ordner / "nein.wav")])
        self.assertEqual(code, 1)
        self.assertIn("gibt es nicht", fehlerausgabe.getvalue())
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(erkennen.haupt([]), 2)

    def test_modell_fehlt_wird_ruhig_gemeldet(self):
        datei = self.ordner / "ton.wav"
        wav_schreiben(datei, [8000, -8000] * 8000)
        with patch.object(erkennen, "_modelle", {}), \
                patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(
                    WhisperModel=Mock(side_effect=OSError("fehlt")))}):
            with self.assertRaises(erkennen.ModellFehlt):
                erkennen.erkennen(datei)


class ModellwahlTest(unittest.TestCase):
    """Keine Downloads, kein Modellzwischenspeicher und keine Tonausgabe."""

    def setUp(self):
        self.temporaer = tempfile.TemporaryDirectory(prefix="modellwahl-")
        self.addCleanup(self.temporaer.cleanup)
        self.ordner = Path(self.temporaer.name)
        self.wav = self.ordner / "satz.wav"
        wav_schreiben(self.wav, [8000, -8000] * 8000)
        self.attrappe = Attrappe("Guten Morgen, das ist ein Test.")
        self.fabrik = Mock(return_value=self.attrappe)
        self.patcher = patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(
            WhisperModel=self.fabrik)})
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.puffer = patch.object(erkennen, "_modelle", {})
        self.puffer.start()
        self.addCleanup(self.puffer.stop)

    def test_synthetische_aufnahme_wird_erkannt(self):
        text = erkennen.erkennen(self.wav).lower()
        self.assertIn("guten morgen", text)
        self.assertIn("test", text)
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            self.assertEqual(erkennen.haupt([str(self.wav)]), 0)
        self.assertIn("guten morgen", ausgabe.getvalue().lower())
        protokoll = Path(os.environ["DIKTAT2_LOG_DATEI"]).read_text(encoding="utf-8")
        self.assertIn("Ladezeit", protokoll)
        self.assertIn("Erkannt in", protokoll)

    def test_modellwahl_und_einmal_laden(self):
        modelle = {name: Attrappe(name) for name in erkennen.MODELLE}
        self.fabrik.side_effect = lambda name, **kwargs: modelle[name]
        for name in ("small", "medium", "small", "medium"):
            self.assertEqual(erkennen.erkennen(self.wav, modellname=name), name)
        self.assertEqual(self.fabrik.call_count, 2)
        self.assertEqual([aufruf.args[0] for aufruf in self.fabrik.call_args_list],
                         ["small", "medium"])
        for aufruf in self.fabrik.call_args_list:
            self.assertTrue(aufruf.kwargs["local_files_only"])
            self.assertEqual(aufruf.kwargs["device"], "cpu")

    def test_einstellung_und_parameter_vorrang(self):
        datei = self.ordner / "einstellungen.json"
        datei.write_text('{"modell": "medium"}', encoding="utf-8")
        erkennen.erkennen(self.wav, einstellungen=datei)
        self.assertEqual(self.fabrik.call_args.args[0], "medium")
        erkennen.erkennen(self.wav, einstellungen=datei, modellname="small")
        self.assertEqual(self.fabrik.call_args.args[0], "small")

    def test_wortliste_geladen_und_als_hinweis(self):
        woerter = erkennen.woerter_laden()
        self.assertEqual(len(woerter), 13)
        self.assertIn("OpenRouter", woerter)
        self.assertIn("Screenreader", woerter)
        erkennen.erkennen(self.wav)
        self.assertEqual(self.attrappe.kwargs["initial_prompt"], ", ".join(woerter))

    def test_wortliste_bereinigt(self):
        datei = self.ordner / "woerter.txt"
        datei.write_text("\ufeff CWB \n\ncwb\n Claude   Code \nClaude Code\n"
                         "12345\n!!!\n# Kommentar\nhttps://muell.de\n"
                         "Brückenauftrag\nkaputt\x00wort\n", encoding="utf-8")
        self.assertEqual(erkennen.woerter_laden(datei),
                         ["CWB", "Claude Code", "Brückenauftrag"])
        erkennen.erkennen(self.wav, wortliste=datei)
        self.assertEqual(self.attrappe.kwargs["initial_prompt"],
                         "CWB, Claude Code, Brückenauftrag")

    def test_unbekanntes_modell_ruhig(self):
        ausgabe = io.StringIO()
        with contextlib.redirect_stderr(ausgabe):
            self.assertEqual(erkennen.haupt([str(self.wav), "--modell", "gross"]), 1)
        self.assertIn("tiny, base, small, medium oder turbo", ausgabe.getvalue())
        self.assertNotIn("Traceback", ausgabe.getvalue())
        self.fabrik.assert_not_called()

    def test_fehlende_wortliste_ruhig(self):
        datei = self.ordner / "fehlt.txt"
        ausgabe = io.StringIO()
        with contextlib.redirect_stderr(ausgabe):
            self.assertEqual(erkennen.haupt([str(self.wav), "--wortliste", str(datei)]), 1)
        self.assertIn("Wortliste fehlt", ausgabe.getvalue())
        self.assertNotIn("Traceback", ausgabe.getvalue())
        self.assertFalse(datei.exists())
        self.fabrik.assert_not_called()

    def test_defekte_einstellungen(self):
        datei = self.ordner / "einstellungen.json"
        for inhalt, fehler in (("{", erkennen.EinstellungsFehler),
                              ("[]", erkennen.EinstellungsFehler),
                              ('{"modell": "gross"}', erkennen.UnbekanntesModell)):
            datei.write_text(inhalt, encoding="utf-8")
            with self.assertRaises(fehler):
                erkennen.erkennen(self.wav, einstellungen=datei)
        self.fabrik.assert_not_called()

    def test_zeiten_bei_jedem_aufruf(self):
        with self.assertLogs("diktat2.erkennen", level=logging.INFO) as protokoll:
            erkennen.erkennen(self.wav)
            erkennen.erkennen(self.wav)
        self.assertEqual(sum("Ladezeit" in zeile for zeile in protokoll.output), 2)
        self.assertEqual(sum("Erkannt in" in zeile for zeile in protokoll.output), 2)
        self.fabrik.assert_called_once()

    def test_erkennungsfehler_auch_im_generator_ruhig(self):
        def abschnitte():
            raise RuntimeError("Vertraulicher Fehlerinhalt")
            yield
        self.attrappe.transcribe = Mock(return_value=(abschnitte(), None))
        ausgabe = io.StringIO()
        with self.assertLogs("diktat2.erkennen", level=logging.INFO) as protokoll, \
                contextlib.redirect_stderr(ausgabe):
            self.assertEqual(erkennen.haupt([str(self.wav)]), 1)
        self.assertIn("Erkennung ist fehlgeschlagen", ausgabe.getvalue())
        self.assertNotIn("Vertraulicher", ausgabe.getvalue() + "\n".join(protokoll.output))
        self.assertTrue(any("Erkannt in" in zeile for zeile in protokoll.output))

    def test_paralleles_laden_nur_einmal_je_modell(self):
        modelle = {name: Attrappe(name) for name in erkennen.MODELLE}
        self.fabrik.side_effect = lambda name, **kwargs: modelle[name]
        namen = ["small", "medium"] * 8
        with ThreadPoolExecutor(max_workers=8) as arbeiter:
            ergebnisse = list(arbeiter.map(erkennen.modell_laden, namen))
        for name, ergebnis in zip(namen, ergebnisse):
            self.assertIs(ergebnis, modelle[name])
        self.assertEqual(self.fabrik.call_count, 2)

    def test_ladefehler_ruhig_und_danach_erneut_ladbar(self):
        self.fabrik.side_effect = [OSError("Vertraulicher Fehlerinhalt"), self.attrappe]
        ausgabe = io.StringIO()
        with self.assertLogs("diktat2.erkennen", level=logging.INFO) as protokoll, \
                contextlib.redirect_stderr(ausgabe):
            self.assertEqual(erkennen.haupt([str(self.wav)]), 1)
        self.assertIn("lokal nicht ladbar", ausgabe.getvalue())
        self.assertNotIn("Vertraulicher", ausgabe.getvalue() + "\n".join(protokoll.output))
        self.assertEqual(erkennen._modelle, {})
        self.assertIn("Guten Morgen", erkennen.erkennen(self.wav))
        self.assertEqual(self.fabrik.call_count, 2)

    def test_wortliste_leer_oder_unlesbar(self):
        datei = self.ordner / "woerter.txt"
        datei.write_text("\n!!!\n123\n" + "a" * 101, encoding="utf-8")
        erkennen.erkennen(self.wav, wortliste=datei)
        self.assertIsNone(self.attrappe.kwargs["initial_prompt"])
        datei.write_bytes(b"\xff")
        with self.assertRaises(erkennen.WortlistenFehler):
            erkennen.erkennen(self.wav, wortliste=datei)

    def test_fehlende_einstellungen_ruhig(self):
        ausgabe = io.StringIO()
        with contextlib.redirect_stderr(ausgabe):
            self.assertEqual(erkennen.haupt([str(self.wav), "--einstellungen",
                                            str(self.ordner / "fehlt.json")]), 1)
        self.assertIn("Einstellungen sind nicht lesbar", ausgabe.getvalue())
        self.assertNotIn("Traceback", ausgabe.getvalue())
        self.fabrik.assert_not_called()

    def test_kommandozeile_waehlt_medium(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(erkennen.haupt([str(self.wav), "--modell", "medium"]), 0)
        self.assertEqual(self.fabrik.call_args.args[0], "medium")
