from tests import stille  # noqa: F401

import contextlib
import io
import logging
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from taste import lauf, quelle, zustand
from taste.quelle import AttrappenQuelle, FesteUhr, QuelleFehler
from taste.zustand import ANDERE, STRG, UMSCHALT

T = 28  # irgendeine dritte Taste


def abspielen(skript):
    """Skript (zeit, art, gedrueckt[, kennung]) durch die Maschine laufen lassen."""
    uhr = FesteUhr()
    ausgabe = []
    lauf.laufen(AttrappenQuelle(uhr, skript), zustand.Tastenmaschine(uhr), uhr, ausgabe.append)
    return ausgabe


def druck(zeit, *arten):
    return [(zeit, art, True) for art in arten]


def los(zeit, *arten):
    return [(zeit, art, False) for art in arten]


class ZustandTest(unittest.TestCase):
    def test_halten_und_loslassen(self):
        skript = druck(0.0, STRG, UMSCHALT) + los(1.0, STRG, UMSCHALT)
        self.assertEqual(abspielen(skript), ["START", "STOPP"])

    def test_loslassen_einer_taste_gibt_stopp(self):
        skript = druck(0.0, STRG, UMSCHALT) + los(1.0, UMSCHALT) + los(1.5, STRG)
        self.assertEqual(abspielen(skript), ["START", "STOPP"])

    def test_erst_umschalt_dann_strg(self):
        skript = druck(0.0, UMSCHALT) + druck(0.2, STRG) + los(1.0, UMSCHALT, STRG)
        self.assertEqual(abspielen(skript), ["START", "STOPP"])

    def test_nach_loslassen_neuer_zyklus(self):
        skript = (druck(0.0, STRG, UMSCHALT) + los(1.0, STRG)
                  + druck(2.0, STRG) + los(3.0, STRG, UMSCHALT))
        self.assertEqual(abspielen(skript), ["START", "STOPP", "START", "STOPP"])

    def test_start_erst_nach_haltezeit(self):
        uhr = FesteUhr()
        maschine = zustand.Tastenmaschine(uhr)
        self.assertIsNone(maschine.naechste_frist())
        maschine.taste(STRG, True)
        maschine.taste(UMSCHALT, True)
        self.assertAlmostEqual(maschine.naechste_frist(), zustand.HALTEN_AB)
        uhr.jetzt = zustand.HALTEN_AB - 0.01
        self.assertEqual(maschine.pruefen(), [])
        uhr.jetzt = zustand.HALTEN_AB
        self.assertEqual(maschine.pruefen(), ["START"])
        self.assertIsNone(maschine.naechste_frist())

    def test_zu_kurzes_tippen(self):
        skript = druck(0.0, STRG, UMSCHALT) + los(0.15, STRG, UMSCHALT)
        self.assertEqual(abspielen(skript), [])

    def test_doppeltipp(self):
        skript = (druck(0.0, STRG, UMSCHALT) + los(0.1, STRG, UMSCHALT)
                  + druck(0.3, STRG, UMSCHALT) + los(0.4, STRG, UMSCHALT))
        self.assertEqual(abspielen(skript), ["UMSCHALTEN"])

    def test_zweites_tippen_zu_spaet(self):
        skript = (druck(0.0, STRG, UMSCHALT) + los(0.1, STRG, UMSCHALT)
                  + druck(0.6, STRG, UMSCHALT) + los(0.7, STRG, UMSCHALT))
        self.assertEqual(abspielen(skript), [])

    def test_dritter_tipp_ist_kein_zweiter_doppeltipp(self):
        skript = []
        for beginn in (0.0, 0.3, 0.6):
            skript += druck(beginn, STRG, UMSCHALT) + los(beginn + 0.1, STRG, UMSCHALT)
        self.assertEqual(abspielen(skript), ["UMSCHALTEN"])

    def test_tippen_dann_halten_gibt_start(self):
        skript = (druck(0.0, STRG, UMSCHALT) + los(0.1, STRG, UMSCHALT)
                  + druck(0.3, STRG, UMSCHALT) + los(1.0, STRG, UMSCHALT))
        self.assertEqual(abspielen(skript), ["START", "STOPP"])

    def test_dritte_taste_vor_start_ignoriert(self):
        skript = (druck(0.0, STRG, UMSCHALT) + [(0.1, ANDERE, True, T)]
                  + [(1.0, ANDERE, False, T)] + los(1.5, STRG, UMSCHALT))
        self.assertEqual(abspielen(skript), [])

    def test_dritte_taste_schon_gehalten(self):
        skript = ([(0.0, ANDERE, True, T)] + druck(0.1, STRG, UMSCHALT)
                  + los(2.0, STRG, UMSCHALT) + [(2.5, ANDERE, False, T)])
        self.assertEqual(abspielen(skript), [])

    def test_dritte_taste_nach_start_gibt_stopp_ohne_neuen_start(self):
        skript = (druck(0.0, STRG, UMSCHALT) + [(0.5, ANDERE, True, T)]
                  + [(0.6, ANDERE, False, T)] + los(2.0, STRG, UMSCHALT))
        self.assertEqual(abspielen(skript), ["START", "STOPP"])

    def test_dritte_taste_beim_tippen_verwirft_das_tippen(self):
        skript = (druck(0.0, STRG, UMSCHALT) + los(0.1, STRG, UMSCHALT)
                  + druck(0.2, STRG, UMSCHALT) + [(0.25, ANDERE, True, T)]
                  + [(0.3, ANDERE, False, T)] + los(0.35, STRG, UMSCHALT))
        self.assertEqual(abspielen(skript), [])

    def test_tastenwiederholung_gibt_ein_start(self):
        skript = druck(0.0, STRG, UMSCHALT)
        for zeit in (0.3, 0.4, 0.5, 0.6):
            skript += druck(zeit, STRG, UMSCHALT)
        skript += los(1.0, STRG, UMSCHALT)
        self.assertEqual(abspielen(skript), ["START", "STOPP"])

    def test_linke_und_rechte_taste(self):
        skript = ([(0.0, STRG, True, 37), (0.0, STRG, True, 105), (0.0, UMSCHALT, True, 50)]
                  + [(1.0, STRG, False, 37), (1.1, STRG, False, 105), (1.2, UMSCHALT, False, 50)])
        # Strg bleibt mit der rechten Taste gehalten, bis auch sie losgelassen ist.
        self.assertEqual(abspielen(skript), ["START", "STOPP"])
        skript = ([(0.0, STRG, True, 37), (0.0, STRG, True, 105), (0.0, UMSCHALT, True, 50)]
                  + [(1.0, STRG, False, 37), (1.5, UMSCHALT, False, 50)])
        self.assertEqual(abspielen(skript), ["START", "STOPP"])


class QuelleTest(unittest.TestCase):
    def test_attrappe_stellt_uhr_und_endet(self):
        uhr = FesteUhr()
        attrappe = AttrappenQuelle(uhr, [(1.0, STRG, True)])
        self.assertIsNone(attrappe.ereignis(0.4))
        self.assertAlmostEqual(uhr.jetzt, 0.4)
        self.assertEqual(attrappe.ereignis(None), (STRG, True, None))
        self.assertAlmostEqual(uhr.jetzt, 1.0)
        with self.assertRaises(quelle.QuelleEnde):
            attrappe.ereignis(None)

    def test_rohereignis_lesen(self):
        def roh(taste, flags):
            return struct.pack("=HIIHHI", 3, 12345, taste, 4, 0, flags) + b"\0" * 4
        self.assertEqual(quelle.roh_lesen(roh(37, 0)), (37, False))
        self.assertEqual(quelle.roh_lesen(roh(50, quelle.XI_TASTE_WIEDERHOLT)), (50, True))
        with self.assertRaises(ValueError):
            quelle.roh_lesen(b"\0" * 5)

    def test_ohne_display_ruhiger_fehler(self):
        with patch.dict(os.environ):
            os.environ.pop("DISPLAY", None)
            with self.assertRaises(QuelleFehler) as fehler:
                quelle.XInputQuelle()
        self.assertIn("DISPLAY", str(fehler.exception))


class LaufTest(unittest.TestCase):
    def tearDown(self):
        logger = logging.getLogger("diktat2")
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()

    def test_haupt_mit_attrappe_schreibt_nur_ereigniszeilen(self):
        uhr = FesteUhr()
        skript = druck(0.0, STRG, UMSCHALT) + los(1.0, STRG, UMSCHALT)
        zeilen = io.StringIO()
        with contextlib.redirect_stdout(zeilen):
            code = lauf.haupt(lambda: AttrappenQuelle(uhr, skript), uhr)
        self.assertEqual(code, 0)
        self.assertEqual(zeilen.getvalue(), "START\nSTOPP\n")

    def test_ohne_display_meldung_und_exitcode(self):
        fehlerausgabe, ausgabe = io.StringIO(), io.StringIO()
        with patch.dict(os.environ), contextlib.redirect_stderr(fehlerausgabe), \
                contextlib.redirect_stdout(ausgabe):
            os.environ.pop("DISPLAY", None)
            code = lauf.haupt()
        self.assertNotEqual(code, 0)
        self.assertEqual(ausgabe.getvalue(), "")
        self.assertTrue(fehlerausgabe.getvalue().startswith("Fehler:"))
        self.assertNotIn("Traceback", fehlerausgabe.getvalue())

    def test_quelle_faellt_aus(self):
        class Kaputt:
            geschlossen = False

            def ereignis(self, frist=None):
                raise QuelleFehler("Die Verbindung ist weg.")

            def schliessen(self):
                Kaputt.geschlossen = True

        fehlerausgabe = io.StringIO()
        with contextlib.redirect_stderr(fehlerausgabe):
            code = lauf.haupt(Kaputt)
        self.assertNotEqual(code, 0)
        self.assertTrue(Kaputt.geschlossen)
        self.assertEqual(fehlerausgabe.getvalue(), "Fehler: Die Verbindung ist weg.\n")

    def test_protokoll_nur_zustaende_mit_zeit(self):
        uhr = FesteUhr()
        skript = (druck(0.0, STRG, UMSCHALT) + los(1.0, STRG, UMSCHALT)
                  + druck(2.0, STRG, UMSCHALT) + los(2.1, STRG, UMSCHALT)
                  + druck(2.3, STRG, UMSCHALT) + los(2.4, STRG, UMSCHALT))
        with tempfile.TemporaryDirectory(prefix="taste-") as ordner:
            datei = Path(ordner) / "eigen.log"
            with patch.dict(os.environ, {"DIKTAT2_LOG_DATEI": str(datei)}), \
                    contextlib.redirect_stdout(io.StringIO()):
                lauf.haupt(lambda: AttrappenQuelle(uhr, skript), uhr)
            inhalt = datei.read_text(encoding="utf-8")
            self.tearDown()
        zeilen = [z for z in inhalt.splitlines() if "diktat2.taste.lauf" in z]
        self.assertEqual(len(zeilen), 3)
        for zeile, zustand_ in zip(zeilen, ("START", "STOPP", "UMSCHALTEN")):
            self.assertRegex(zeile, rf"diktat2\.taste\.lauf: {zustand_} t=\d+\.\d{{3}}$")
        self.assertNotIn("strg", inhalt.lower())

    def test_aufruf_ueber_modul_ohne_display(self):
        wurzel = Path(__file__).resolve().parents[2]
        umgebung = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        with tempfile.TemporaryDirectory(prefix="taste-") as ordner:
            umgebung["DIKTAT2_LOG_DATEI"] = str(Path(ordner) / "diktat2.log")
            umgebung["PYTHONDONTWRITEBYTECODE"] = "1"
            ergebnis = subprocess.run(
                [sys.executable, "-m", "diktat2.taste"], cwd=wurzel, env=umgebung,
                capture_output=True, text=True, timeout=30, check=False)
        self.assertNotEqual(ergebnis.returncode, 0)
        self.assertEqual(ergebnis.stdout, "")
        self.assertIn("Fehler:", ergebnis.stderr)
        self.assertNotIn("Traceback", ergebnis.stderr)


if __name__ == "__main__":
    unittest.main()
