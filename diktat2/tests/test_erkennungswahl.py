"""Eine Wahl der Spracherkennung: Anzeige, Ablauf und Migration widersprechen sich nie."""

from tests import stille  # noqa: F401

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from kern import einstellungen, motor, openrouter
from kern import letzter_motor


class WahlTest(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.pfad = Path(ordner.name) / "e.json"

    def schreiben(self, daten):
        self.pfad.write_text(json.dumps(daten), encoding="utf-8")

    def test_standardwahl_bleibt_openrouter(self):
        self.schreiben({"motor": "lokal", "modell": "small", "erkennung": "openrouter"})
        auswahl = einstellungen.laden(self.pfad)
        self.assertEqual(einstellungen.wahl_von(auswahl), "openrouter")
        einstellungen.speichern(auswahl, self.pfad)
        self.assertEqual(einstellungen.wahl_von(einstellungen.laden(self.pfad)), "openrouter")

    def test_migration_nur_alter_motor(self):
        self.schreiben({"motor": "openai"})
        auswahl = einstellungen.laden(self.pfad)
        self.assertEqual((auswahl.erkennung, einstellungen.wahl_von(auswahl)),
                         ("bisher", "openai"))
        # Alter Standard "lokal" ohne "erkennung": wie bisher OpenRouter zuerst.
        self.schreiben({"motor": "lokal"})
        self.assertEqual(einstellungen.wahl_von(einstellungen.laden(self.pfad)), "openrouter")

    def test_ohne_beides_gilt_der_standard(self):
        self.schreiben({"diagnose": True})
        self.assertEqual(einstellungen.laden(self.pfad), einstellungen.STANDARD)
        self.schreiben({"motor": []})
        self.assertEqual(einstellungen.laden(self.pfad), einstellungen.STANDARD)

    def test_erkennung_hat_vorrang_vor_motor_in_der_datei(self):
        self.schreiben({"motor": "openai", "erkennung": "openrouter"})
        self.assertEqual(einstellungen.wahl_von(einstellungen.laden(self.pfad)), "openrouter")

    def test_mit_wahl_setzt_beide_felder_ohne_widerspruch(self):
        basis = einstellungen.STANDARD
        for wahl in einstellungen.WAHL_NAMEN:
            neu = einstellungen.mit_wahl(basis, wahl)
            self.assertEqual(einstellungen.wahl_von(neu), wahl)
            einstellungen.speichern(neu, self.pfad)
            self.assertEqual(einstellungen.wahl_von(einstellungen.laden(self.pfad)), wahl)
        self.assertEqual(einstellungen.mit_wahl(basis, "openrouter").motor, "lokal")

    def test_rueckfalltext(self):
        s = einstellungen.STANDARD
        self.assertIn("Lokal Whisper small",
                      einstellungen.rueckfall_text(einstellungen.mit_wahl(s, "openrouter")))
        self.assertIn("Kein Rückfall",
                      einstellungen.rueckfall_text(einstellungen.mit_wahl(s, "lokal")))
        gemischt = replace(s, erkennung="openrouter", motor="openai")
        self.assertIn("OpenAI, danach", einstellungen.rueckfall_text(gemischt))


class AnzeigeGegenAblaufTest(unittest.TestCase):
    """Die angezeigte Wahl ist die, die motor.erkennen zuerst versucht."""

    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        umgebung = patch.dict("os.environ", {
            "DIKTAT2_MOTOR_DATEI": str(Path(ordner.name) / "m.json")})
        umgebung.start()
        self.addCleanup(umgebung.stop)
        self.wav = Path(ordner.name) / "a.wav"
        import wave
        with wave.open(str(self.wav), "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            w.writeframes(b"\x00\x40" * 16000)

    def lauf(self, auswahl):
        with patch.object(openrouter, "schluessel_lesen", return_value="sk-or-x"), \
                patch.object(motor.openrouter, "transkribieren", return_value="KI"), \
                patch.object(motor, "schluessel_lesen", return_value="sk-x"), \
                patch.object(motor, "openai_erkennen", return_value="OpenAI"):
            motor.erkennen(self.wav, auswahl, lokal=Mock(return_value="Lokal"))
        return letzter_motor.lesen()["anbieter"]

    def test_jede_wahl_fuehrt_zum_gezeigten_motor(self):
        erwartet = {"openrouter": "openrouter", "openai": "openai", "lokal": "whisper-lokal"}
        for wahl, anbieter in erwartet.items():
            auswahl = einstellungen.mit_wahl(einstellungen.STANDARD, wahl)
            with self.subTest(wahl=wahl):
                self.assertEqual(einstellungen.wahl_von(auswahl), wahl)
                self.assertEqual(self.lauf(auswahl), anbieter)

    def test_fenster_hat_ein_feld_und_keine_zweite_statuszeile(self):
        quelle = (Path(__file__).resolve().parents[1] / "einstellungsmenue.py").read_text()
        self.assertNotIn("Gewählter Motor", quelle)
        self.assertNotIn("motorfeld", quelle)
        self.assertEqual(quelle.count('"S&pracherkennung"'), 1)   # Alt-Kürzel P seit 0.5.3
        self.assertIn("Spracherkennung im Einstellungsfenster gewählt", quelle)
        self.assertNotIn("Motor im Einstellungsfenster gewählt", quelle)


if __name__ == "__main__":
    unittest.main()
