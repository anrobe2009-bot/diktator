"""OpenRouter-Erkennung mit synthetischem WAV und Netzwerkattrappen."""

from tests import stille  # noqa: F401

from dataclasses import replace
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
import wave

from kern import befehl, einstellungen, erkennen, motor, openrouter


class OpenRouterTest(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.ordner = Path(ordner.name)
        self.datei = self.ordner / "aufnahme.wav"
        with wave.open(str(self.datei), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            wav.writeframes(b"\x00\x40" * 16000)
        self.lokal = Mock(return_value="Test der bisherigen Erkennung")
        self.schluessel = "sk-or-testgeheim"

    def start(self, antwort, *, schluessel=None, auswahl=einstellungen.STANDARD):
        with patch.object(openrouter, "schluessel_lesen",
                          return_value=self.schluessel if schluessel is None else schluessel), \
                patch.object(openrouter.subprocess, "run", side_effect=antwort) as aufruf, \
                self.assertLogs(motor.logger, "INFO") as log:
            text = motor.erkennen(self.datei, auswahl, lokal=self.lokal,
                                  anfang_verwerfen=0.25)
        zeilen = log.output
        self.assertNotIn(self.schluessel, "\n".join(zeilen))
        self.assertNotIn(text, "\n".join(zeilen))
        messungen = [zeile for zeile in zeilen if "erkennung_ms=" in zeile]
        self.assertEqual(len(messungen), 1)
        self.assertRegex(messungen[0], r"erkennung_ms=\d+ anbieter=")
        return text, aufruf, zeilen

    def erfolg(self, argumente, **optionen):
        self.assertEqual(argumente[-1], openrouter.URL)
        self.assertIn("model=microsoft/mai-transcribe-2", argumente)
        self.assertIn("language=de", argumente)
        self.assertIn("response_format=json", argumente)
        self.assertIn("8", argumente)
        self.assertEqual(optionen["timeout"], 8)
        self.assertNotIn(self.schluessel, " ".join(argumente))
        self.assertIn(self.schluessel.encode(), optionen["input"])
        audio = os.read(optionen["pass_fds"][0], 50000)
        with wave.open(io.BytesIO(audio), "rb") as wav:
            self.assertEqual((wav.getframerate(), wav.getnchannels(), wav.getsampwidth()),
                             (16000, 1, 2))
            self.assertEqual(wav.getnframes(), 12000)
        return subprocess.CompletedProcess(argumente, 0, b'{"text":" Test aus dem Netz "}\n200')

    def test_openrouter_ok(self):
        text, aufruf, log = self.start(self.erfolg)
        self.assertEqual(text, "Test aus dem Netz")
        self.assertIn("anbieter=openrouter", log[-1])
        aufruf.assert_called_once()
        self.lokal.assert_not_called()

    def test_stille_nach_startton_wird_nicht_hochgeladen(self):
        with wave.open(str(self.datei), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            wav.writeframes(b"\x00\x40" * 4000 + b"\x00\x00" * 16000)
        with patch.object(openrouter, "schluessel_lesen", return_value=self.schluessel), \
                patch.object(openrouter, "transkribieren", return_value="Phantomtext") as senden:
            with self.assertRaises(erkennen.LeereAufnahme):
                motor.erkennen(self.datei, einstellungen.STANDARD, lokal=self.lokal,
                              anfang_verwerfen=0.25)
        senden.assert_not_called()

    def pruefe_rueckfall(self, antwort, ursache, *, schluessel=None):
        text, aufruf, log = self.start(antwort, schluessel=schluessel)
        self.lokal.assert_called_once_with()
        self.assertEqual(text, self.lokal.return_value)
        warnungen = [zeile for zeile in log if "WARNING" in zeile]
        self.assertEqual(len(warnungen), 1)
        self.assertIn(ursache, warnungen[0])
        self.assertNotIn("Geheimer Antwortinhalt", warnungen[0])
        self.assertIn("anbieter=whisper-lokal", log[-1])
        return aufruf

    def test_http_503_und_naechstes_diktat_wieder_online(self):
        self.pruefe_rueckfall(
            [subprocess.CompletedProcess([], 0, b"Geheimer Antwortinhalt\n503")],
            "HTTPFehler, HTTP 503").assert_called_once()
        text, aufruf, _ = self.start(self.erfolg)
        self.assertEqual(text, "Test aus dem Netz")
        aufruf.assert_called_once()
        self.lokal.assert_called_once()

    def test_zeitueberschreitung(self):
        self.pruefe_rueckfall(subprocess.TimeoutExpired("curl", 8),
                             "TimeoutExpired").assert_called_once()

    def test_leere_antwort(self):
        for inhalt in (b"", b'{"text":"  "}', b"{}"):
            with self.subTest(inhalt=inhalt):
                self.lokal.reset_mock()
                self.pruefe_rueckfall(
                    [subprocess.CompletedProcess([], 0, inhalt + b"\n200")],
                    "LeereAntwort").assert_called_once()

    def test_schluessel_fehlt(self):
        self.pruefe_rueckfall([], "OpenRouter-Schlüssel fehlt",
                             schluessel="").assert_not_called()

    def test_einstellung_bisherige_erkennung_bleibt_gespeichert(self):
        pfad = self.ordner / "einstellungen.json"
        pfad.write_text('{"motor":"lokal"}', encoding="utf-8")
        self.assertEqual(einstellungen.laden(pfad).erkennung, "openrouter")
        einstellungen.speichern(replace(einstellungen.laden(pfad), erkennung="bisher"), pfad)
        with patch.object(openrouter, "schluessel_lesen") as lesen:
            text = motor.erkennen(self.datei, einstellungen.laden(pfad), lokal=self.lokal)
        self.assertEqual(text, self.lokal.return_value)
        self.lokal.assert_called_once()
        lesen.assert_not_called()

    def test_rueckfall_respektiert_openai_und_protokolliert_anbieter(self):
        auswahl = replace(einstellungen.STANDARD, motor="openai")
        with patch.object(motor, "schluessel_lesen", return_value="openai-attrappe"), \
                patch.object(motor, "openai_erkennen", return_value="Erkannt") as openai:
            text, _, log = self.start([], schluessel="", auswahl=auswahl)
        openai.assert_called_once_with(self.datei, auswahl.openai_modell,
                                       "openai-attrappe", 0.25)
        self.assertEqual(text, "Erkannt")
        self.assertIn("anbieter=openai", log[-1])
        self.lokal.assert_not_called()

    def test_kern_verwendet_openrouter_als_standard(self):
        with patch.object(befehl.erkennen, "EINSTELLUNGEN_DATEI", self.ordner / "fehlt"), \
                patch.object(openrouter, "schluessel_lesen", return_value=self.schluessel), \
                patch.object(openrouter, "transkribieren", return_value="Netz") as transkribieren, \
                patch.object(befehl.erkennen, "erkennen") as lokal, \
                patch.object(befehl.diagnose, "sichern"):
            self.assertEqual(befehl._erkennen(self.datei, None, None), "Netz")
        transkribieren.assert_called_once()
        lokal.assert_not_called()

    def test_schluesselablagen_und_status(self):
        with patch.object(Path, "home", return_value=self.ordner), \
                patch.object(openrouter.schluesselablage, "PROJEKT", self.ordner / "projekt"):
            self.assertEqual(openrouter.schluesselstatus(), "Schlüssel nicht vorhanden")
            cwb = self.ordner / ".config" / "CWB" / "openrouter.key"
            cwb.parent.mkdir(parents=True)
            cwb.write_text("cwb-attrappe\n", encoding="utf-8")
            self.assertEqual(openrouter.schluessel_lesen(), "cwb-attrappe")
            diktator = cwb.parent.parent / "diktator" / "openrouter.key"
            self.assertFalse(diktator.exists())
            diktator.parent.mkdir(mode=0o700)
            diktator.write_text("diktator-attrappe\n", encoding="utf-8")
            diktator.chmod(0o600)
            self.assertEqual(openrouter.schluessel_lesen(), "diktator-attrappe")
            self.assertEqual(openrouter.schluesselstatus(), "Schlüssel vorhanden")
            self.assertEqual(cwb.read_text(encoding="utf-8"), "cwb-attrappe\n")
