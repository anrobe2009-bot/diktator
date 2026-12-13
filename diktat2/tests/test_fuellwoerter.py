"""Füllwortfilter und seine Verwendung in allen Erkennungswegen."""

from tests import stille  # noqa: F401

from dataclasses import replace
from pathlib import Path
import unittest
from unittest.mock import patch

from kern import einstellungen, fuellwoerter, motor


class FuellwoerterTest(unittest.TestCase):
    def test_standardliste_und_gross_kleinschreibung(self):
        for wort in fuellwoerter.STANDARD_WOERTER:
            for schreibweise in (wort, wort.upper()):
                with self.subTest(wort=schreibweise):
                    self.assertEqual(fuellwoerter.entfernen(f"Das ist {schreibweise} gut."),
                                     "Das ist gut.")

    def test_wortgrenzen_bleiben_unberuehrt(self):
        text = "Ähre ähnlich Hammer ähren Ähnlichkeit Hammerfest"
        self.assertEqual(fuellwoerter.entfernen(text), text)

    def test_kommas_und_gedankenstriche_werden_aufgeraeumt(self):
        faelle = {
            "Hm, ja.": "Ja.",
            "Ich, äh, komme, öh, morgen.": "Ich komme morgen.",
            "Ich - äh - komme.": "Ich komme.",
            "Das ist, äh, , gut.": "Das ist gut.",
            "Das ist äh, .": "Das ist.",
        }
        for text, erwartet in faelle.items():
            with self.subTest(text=text):
                self.assertEqual(fuellwoerter.entfernen(text), erwartet)

    def test_satzanfang_wird_nur_nach_entfernung_grossgeschrieben(self):
        self.assertEqual(fuellwoerter.entfernen("äh, das ist gut. öhm morgen weiter."),
                         "Das ist gut. Morgen weiter.")
        self.assertEqual(fuellwoerter.entfernen("ja, äh, nein."), "ja nein.")

    def test_nur_fuellwoerter_ergibt_leer(self):
        for text in ("äh", "Äh, öhm... hm!", "mhm - mmh, hmm?"):
            with self.subTest(text=text):
                self.assertEqual(fuellwoerter.entfernen(text), "")

    def test_eigene_woerter_und_wortgrenzen(self):
        self.assertEqual(fuellwoerter.entfernen(
            "tja, das ist na gut. Name und Natur bleiben.", "tja, na"),
            "Das ist gut. Name und Natur bleiben.")

    def test_ohne_treffer_bleibt_text_bytegleich(self):
        text = "  Ähre,  Hammer und ähnlich bleiben.  "
        self.assertEqual(fuellwoerter.entfernen(text), text)

    def test_schalter_aus_laesst_text_unveraendert(self):
        text = "  Äh,  das bleibt so.  "
        auswahl = replace(einstellungen.STANDARD, erkennung="bisher",
                          fuellwoerter_entfernen=False, fuellwoerter_zusaetzlich="das")
        self.assertEqual(motor.erkennen(Path("unbenutzt.wav"), auswahl, lokal=lambda: text), text)

    def test_alle_erkennungswege_und_rueckfall(self):
        lokal_auswahl = replace(einstellungen.STANDARD, erkennung="bisher")
        self.assertEqual(motor.erkennen(Path("unbenutzt.wav"), lokal_auswahl,
                                       lokal=lambda: "Äh, lokal."), "Lokal.")

        online_auswahl = replace(lokal_auswahl, motor="openai")
        with patch.object(motor, "schluessel_lesen", return_value="attrappe"), \
                patch.object(motor, "openai_erkennen", return_value="Öh, online."):
            self.assertEqual(motor.erkennen(Path("unbenutzt.wav"), online_auswahl,
                                           lokal=lambda: self.fail("kein Rückfall")), "Online.")

        with patch.object(motor.openrouter, "schluessel_lesen", return_value="attrappe"), \
                patch.object(motor.whisper, "aufnahme_lesen"), \
                patch.object(motor, "_wav_daten", return_value=b"wav"), \
                patch.object(motor.openrouter, "transkribieren", return_value="Hm, Netz."):
            self.assertEqual(motor.erkennen(Path("unbenutzt.wav"), einstellungen.STANDARD,
                                           lokal=lambda: self.fail("kein Rückfall")), "Netz.")

        with patch.object(motor.openrouter, "schluessel_lesen", return_value="attrappe"), \
                patch.object(motor.whisper, "aufnahme_lesen"), \
                patch.object(motor, "_wav_daten", return_value=b"wav"), \
                patch.object(motor.openrouter, "transkribieren", side_effect=RuntimeError):
            self.assertEqual(motor.erkennen(Path("unbenutzt.wav"), einstellungen.STANDARD,
                                           lokal=lambda: "Mhm, Rückfall."), "Rückfall.")

    def test_log_enthaelt_nur_anzahl_und_keinen_diktattext(self):
        text = "Vertraulicher Diktattext äh mit Geheimnis."
        with self.assertLogs(fuellwoerter.logger, "INFO") as protokoll:
            self.assertEqual(fuellwoerter.entfernen(text),
                             "Vertraulicher Diktattext mit Geheimnis.")
        self.assertEqual(len(protokoll.output), 1)
        self.assertIn("Füllwörter entfernt: 1", protokoll.output[0])
        self.assertNotIn("Vertraulicher", protokoll.output[0])
        self.assertNotIn("Geheimnis", protokoll.output[0])


if __name__ == "__main__":
    unittest.main()
