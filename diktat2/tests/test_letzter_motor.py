"""Anzeige und Ansage des tatsächlich benutzten Motors, ohne Netz und ohne Ton."""

from tests import stille  # noqa: F401

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest
import wave
from unittest.mock import Mock, patch

from kern import einstellungen, letzter_motor, motor, openrouter


class MotorTest(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.ordner = Path(ordner.name)
        self.zustand = self.ordner / "unterordner" / "letzter_motor.json"
        umgebung = patch.dict(os.environ, {"DIKTAT2_MOTOR_DATEI": str(self.zustand)})
        umgebung.start()
        self.addCleanup(umgebung.stop)
        self.wav = self.ordner / "a.wav"
        with wave.open(str(self.wav), "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            w.writeframes(b"\x00\x40" * 16000)
        self.lokal = Mock(return_value="lokaler Text")
        self.schluessel = "sk-or-testgeheim"

    def erkennen(self, auswahl, *, router=None, openai=None, key=None):
        with patch.object(openrouter, "schluessel_lesen",
                          return_value=self.schluessel if key is None else key), \
                patch.object(motor.openrouter, "transkribieren",
                             side_effect=router or (lambda *a: "KI Text")), \
                patch.object(motor, "schluessel_lesen", return_value="sk-openai-geheim"
                             if openai is not None else ""), \
                patch.object(motor, "openai_erkennen",
                             side_effect=openai or (lambda *a: "OpenAI Text")):
            return motor.erkennen(self.wav, auswahl, lokal=self.lokal)

    def test_anzeige_je_motor(self):
        a = letzter_motor.anzeige({"anbieter": "openrouter", "modell": "x", "grund": ""})
        self.assertEqual((a["text"], a["art"], a["form"]), ("KI: OpenRouter", "ki", "◆"))
        a = letzter_motor.anzeige({"anbieter": "openai", "modell": "gpt-transcribe", "grund": ""})
        self.assertEqual(a["text"], "KI: OpenAI gpt-transcribe")
        a = letzter_motor.anzeige({"anbieter": "whisper-lokal", "modell": "small", "grund": ""})
        self.assertEqual((a["text"], a["art"], a["form"], a["hinweis"]),
                         ("Lokal: Whisper small", "lokal", "■", ""))
        self.assertEqual(letzter_motor.anzeige(None)["art"], "leer")

    def test_formen_unterscheiden_sich(self):
        formen = {letzter_motor.anzeige({"anbieter": a, "modell": "m", "grund": g})["form"]
                  for a, g in (("openrouter", ""), ("whisper-lokal", ""),
                               ("whisper-lokal", "x"))}
        self.assertEqual(len(formen), 3)

    def test_rueckfall_anzeige_und_ansage(self):
        zustand = {"anbieter": "whisper-lokal", "modell": "small",
                   "grund": "OpenRouter-Schlüssel fehlt"}
        a = letzter_motor.anzeige(zustand)
        self.assertEqual(a["art"], "rueckfall")
        self.assertEqual(a["hinweis"],
                         "Rückfall auf lokal, weil: OpenRouter-Schlüssel fehlt")
        self.assertIn("Lokal: Whisper small", a["text"])
        self.assertIn("Rückfall auf lokal, weil", letzter_motor.ansage_text(zustand))

    def test_ansagetexte(self):
        self.assertIn("mit KI", letzter_motor.ansage_text(
            {"anbieter": "openrouter", "modell": "m", "grund": ""}))
        self.assertIn("lokal", letzter_motor.ansage_text(
            {"anbieter": "whisper-lokal", "modell": "small", "grund": ""}))
        self.assertIn("noch nicht", letzter_motor.ansage_text(None))

    def test_openrouter_wird_gespeichert_mit_rechten_ohne_schluessel(self):
        self.erkennen(einstellungen.STANDARD)
        daten = json.loads(self.zustand.read_text())
        self.assertEqual((daten["anbieter"], daten["grund"]), ("openrouter", ""))
        self.assertEqual(self.zustand.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(self.schluessel, self.zustand.read_text())
        self.assertEqual(letzter_motor.anzeige(letzter_motor.lesen())["text"],
                         "KI: OpenRouter")

    def test_rueckfall_ohne_schluessel(self):
        self.erkennen(einstellungen.STANDARD, key="")
        # leerer OpenRouter-Schlüssel -> SchluesselFehlt -> lokal
        zustand = letzter_motor.lesen()
        self.assertEqual(zustand["anbieter"], "whisper-lokal")
        self.assertEqual(zustand["grund"], "OpenRouter-Schlüssel fehlt")

    def test_rueckfall_bei_netzfehler_und_http(self):
        def netz(*_):
            raise openrouter.TransportFehler
        self.erkennen(einstellungen.STANDARD, router=netz)
        self.assertEqual(letzter_motor.lesen()["grund"], "Netz nicht erreichbar")

        def http(*_):
            raise openrouter.HTTPFehler(402)
        self.erkennen(einstellungen.STANDARD, router=http)
        self.assertIn("402", letzter_motor.lesen()["grund"])

    def test_openai_und_rueckfall_openai(self):
        auswahl = replace(einstellungen.STANDARD, erkennung="bisher", motor="openai")
        self.erkennen(auswahl, openai=lambda *a: "Text")
        self.assertEqual(letzter_motor.lesen()["anbieter"], "openai")

        def kaputt(*_):
            raise ValueError
        self.erkennen(auswahl, openai=kaputt)
        zustand = letzter_motor.lesen()
        self.assertEqual(zustand["anbieter"], "whisper-lokal")
        self.assertEqual(zustand["grund"], "OpenAI-Erkennung fehlgeschlagen")

    def test_bewusst_lokal_ist_kein_rueckfall(self):
        auswahl = replace(einstellungen.STANDARD, erkennung="bisher", motor="lokal",
                          modell="medium")
        self.erkennen(auswahl)
        zustand = letzter_motor.lesen()
        self.assertEqual((zustand["modell"], zustand["grund"]), ("medium", ""))
        self.assertEqual(letzter_motor.anzeige(zustand)["art"], "lokal")

    def test_protokoll_ohne_schluessel(self):
        with self.assertLogs("diktat2.letzter_motor", "INFO") as log:
            self.erkennen(einstellungen.STANDARD)
        text = "\n".join(log.output)
        self.assertIn("openrouter", text)
        self.assertNotIn(self.schluessel, text)

    def test_unlesbare_datei_ist_leer(self):
        self.zustand.parent.mkdir(parents=True)
        self.zustand.write_text("kaputt")
        with self.assertLogs("diktat2.letzter_motor", "WARNING"):
            self.assertIsNone(letzter_motor.lesen())

    def test_daueransage_standard_aus_und_wird_gespeichert(self):
        self.assertFalse(einstellungen.STANDARD.motor_ansagen)
        pfad = self.ordner / "e.json"
        self.assertFalse(einstellungen.laden(pfad).motor_ansagen)
        einstellungen.speichern(replace(einstellungen.STANDARD, motor_ansagen=True), pfad)
        self.assertTrue(einstellungen.laden(pfad).motor_ansagen)
        pfad.write_text('{"motor_ansagen": "ja"}')
        with self.assertLogs(einstellungen.logger, "WARNING"):
            self.assertFalse(einstellungen.laden(pfad).motor_ansagen)

    def test_befehl_sagt_nur_bei_schalter_an(self):
        from kern import befehl
        for schalter, erwartet in ((False, 0), (True, 1)):
            auswahl = replace(einstellungen.STANDARD, motor_ansagen=schalter)
            with patch.object(befehl.motor, "erkennen", return_value="Text"), \
                    patch.object(befehl.diagnose, "sichern"), \
                    patch.object(befehl.letzter_motor, "ansagen") as sprechen:
                befehl._erkennen(self.wav, None, "", auswahl=auswahl)
            self.assertEqual(sprechen.call_count, erwartet)

    def test_ansagen_ohne_werkzeug_bleibt_still(self):
        self.assertFalse(letzter_motor.ansagen("x", suche=lambda n: None, popen=Mock()))
        popen = Mock()
        self.assertTrue(letzter_motor.ansagen("x", suche=lambda n: "/bin/" + n, popen=popen))
        self.assertEqual(popen.call_args[0][0], ["spd-say", "x"])


if __name__ == "__main__":
    unittest.main()
