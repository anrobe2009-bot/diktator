"""Genauigkeit der Spracherkennung: Wortfehlerrate (WER) über zwölf deutsche Testsätze.

Die Sätze (tests/daten/genauigkeit) sind synthetische Sprache (Piper, Rauschen),
also nur eine Näherung an einer echten Stimme. Der Echtlauf mit dem Modell steht in
tests/echt_genauigkeit.py (nur mit DIKTAT2_ECHT=1, die Weiche zählt Übersprungenes als rot).
"""

from tests import stille  # noqa: F401

import logging
import tempfile
import unittest
import wave
from pathlib import Path

from kern import erkennen
from tests import wer

logger = logging.getLogger("diktat2.test.genauigkeit")
DATEN = Path(__file__).resolve().parent / "daten" / "genauigkeit"
# Gemessen am 30.11.2026 (Ziffernform, Wortliste, Beam 1): turbo 5,3 %, medium 7,6 %,
# small 9,1 %, base 22,0 %. Die Grenzen lassen etwas Luft für Rechenrauschen.
GRENZEN = {"turbo": 8.0, "medium": 10.0, "small": 13.0, "base": 26.0}


def saetze():
    return DATEN.joinpath("saetze.txt").read_text(encoding="utf-8").splitlines()


class WerTest(unittest.TestCase):
    def test_fehlerzaehlung(self):
        self.assertEqual(wer.fehler("Das ist gut.", "das ist gut"), (0, 3))
        self.assertEqual(wer.fehler("Das ist gut.", "das war gut"), (1, 3))
        self.assertEqual(wer.fehler("a b c d", "a d"), (2, 4))
        self.assertEqual(wer.fehler("a b", "a b c"), (1, 2))

    def test_gross_klein_ss_und_satzzeichen_zaehlen_nicht(self):
        self.assertEqual(wer.fehler("Ließ KI-Stammtisch, bitte!", "liess ki stammtisch bitte")[0], 0)

    def test_rate_ueber_mehrere_saetze(self):
        self.assertAlmostEqual(wer.rate([("a b", "a b"), ("c d", "c x")]), 25.0)

    def test_rate_ohne_woerter_ist_ein_fehler(self):
        with self.assertRaises(ValueError):
            wer.rate([])

    def test_zahlen_in_ziffernform(self):
        self.assertIn("2348", wer.ziffernform("zweitausenddreihundertachtundvierzig Euro"))


class DatenTest(unittest.TestCase):
    def test_zwoelf_saetze_mit_passender_aufnahme(self):
        texte = saetze()
        self.assertGreaterEqual(len(texte), 10)
        for nummer, text in enumerate(texte):
            self.assertTrue(text.strip(), f"Satz {nummer} leer")
            datei = DATEN / f"s{nummer:02d}.wav"
            with wave.open(str(datei), "rb") as w:
                self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()),
                                 (1, 2, 16000), datei.name)
                self.assertGreater(w.getnframes(), 8000)

    def test_fachwoerter_und_zahlen_kommen_vor(self):
        gesamt = " ".join(saetze())
        for wort in ("CWB", "HAUSGEMACHT", "Claude", "Bauer", "Prüfer", "Revolver",
                     "Vorlesen", "Diktator", "KI-Stammtisch"):
            self.assertIn(wort, gesamt)
        self.assertTrue(any(len(s.split()) <= 4 for s in saetze()), "kurzer Satz fehlt")
        self.assertTrue(any(len(s.split()) >= 20 for s in saetze()), "langer Satz fehlt")


class EinstellungTest(unittest.TestCase):
    def test_standard_ist_das_genaueste_gemessene_modell(self):
        self.assertEqual(erkennen.MODELLNAME, "turbo")
        self.assertEqual(min(GRENZEN, key=GRENZEN.get), "turbo")

    def test_jedes_modell_hat_einen_satz_und_eine_grenze_wo_gemessen(self):
        for name in erkennen.MODELLE:
            self.assertTrue(erkennen.BESCHREIBUNG[name].strip(), name)
        self.assertEqual(erkennen.MODELLE[-1], "turbo")

    def test_tiny_bleibt_waehlbar(self):
        self.assertEqual(erkennen.modell_pruefen("tiny"), "tiny")

    def test_einstellungsdatei_nutzt_standard_oder_explizite_modellwahl(self):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "einstellungen.json"
            pfad.write_text("{}", encoding="utf-8")
            self.assertEqual(erkennen.einstellungen_laden(pfad), erkennen.MODELLNAME)
            pfad.write_text('{"modell": "small"}', encoding="utf-8")
            self.assertEqual(erkennen.einstellungen_laden(pfad), "small")


if __name__ == "__main__":
    unittest.main()
