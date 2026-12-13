"""Linux-Start für Fremde: Abhängigkeitsprüfung mit Klartext, Erststart-Ansage, keine festen Pfade."""

from tests import stille  # noqa: F401

import importlib.machinery
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

WURZEL = Path(__file__).resolve().parents[1]
TOOLS = WURZEL.parent / "tools"
START = TOOLS / "diktator_start.sh"


def start_laden():
    lader = importlib.machinery.SourceFileLoader("diktator_start_test", str(START))
    spez = importlib.util.spec_from_loader("diktator_start_test", lader)
    modul = importlib.util.module_from_spec(spez)
    lader.exec_module(modul)
    return modul


class AbhaengigkeitenTest(unittest.TestCase):
    def setUp(self):
        self.start = start_laden()

    def test_alles_vorhanden(self):
        self.assertEqual(self.start.fehlende_abhaengigkeiten(
            suche=lambda name: "/bin/" + name, modul=lambda name: object()), [])

    def test_fehlende_programme_und_module_werden_benannt(self):
        vorhanden = {"xdotool", "pw-play", "arecord"}
        fehlt = self.start.fehlende_abhaengigkeiten(
            suche=lambda name: "/bin/" + name if name in vorhanden else None,
            modul=lambda name: None if name == "PySide6" else object())
        namen = [name for name, _paket, _wofuer in fehlt]
        self.assertEqual(namen, ["xclip", "PySide6"])

    def test_ohne_aufnahmewerkzeug(self):
        fehlt = self.start.fehlende_abhaengigkeiten(
            suche=lambda name: None if name.startswith(("pw-record", "parecord", "arecord"))
            else "/bin/" + name, modul=lambda name: object())
        self.assertEqual(len(fehlt), 1)
        self.assertIn("Aufnahme", fehlt[0][2])

    def test_meldung_ist_klartext_hoerbar_und_stumm_im_erfolgsfall(self):
        gesagt = []
        with patch.object(self.start, "rueckmeldung", gesagt.append), \
                patch.object(self.start, "fehlende_abhaengigkeiten",
                             return_value=[("xclip", "xclip", "zum Einfügen von Text")]), \
                patch("sys.stderr"):
            self.assertFalse(self.start.abhaengigkeiten_pruefen())
        self.assertEqual(len(gesagt), 1)
        self.assertIn("Diktator kann nicht starten. Es fehlt: xclip.", gesagt[0])
        gesagt.clear()
        with patch.object(self.start, "rueckmeldung", gesagt.append), \
                patch.object(self.start, "fehlende_abhaengigkeiten", return_value=[]):
            self.assertTrue(self.start.abhaengigkeiten_pruefen())
        self.assertEqual(gesagt, [])


class ErststartTest(unittest.TestCase):
    def test_erst_mit_bedienhinweis_dann_kurz_und_im_test_immer_kurz(self):
        start = start_laden()
        gesagt = []
        with tempfile.TemporaryDirectory() as ordner, \
                patch.dict(os.environ, {"XDG_DATA_HOME": ordner}), \
                patch.object(start, "rueckmeldung", gesagt.append):
            os.environ.pop("DIKTATOR_TEST_LAUFZEITORDNER", None)
            start.bereit_melden()
            start.bereit_melden()
            os.environ["DIKTATOR_TEST_LAUFZEITORDNER"] = "/x"
            try:
                (Path(ordner) / "diktat2" / "erststart.erledigt").unlink()
                start.bereit_melden()
            finally:
                os.environ.pop("DIKTATOR_TEST_LAUFZEITORDNER")
        self.assertEqual(gesagt, ["Diktator ist bereit, mit Strg und Umschalt halten und sprechen",
                                  "Diktator gestartet", "Diktator gestartet"])


class FestePfadeTest(unittest.TestCase):
    def test_starter_und_vorlagen_ohne_feste_nutzerpfade(self):
        dateien = list((WURZEL / "starter").glob("*.desktop")) + list(TOOLS.glob("*.vorlage")) \
            + [TOOLS / "symbol_installieren.sh", START]
        self.assertGreaterEqual(len(dateien), 6)
        for datei in dateien:
            text = datei.read_text(encoding="utf-8")
            self.assertNotIn("/home/", text, datei.name)
            self.assertNotIn("/mnt/", text, datei.name)

    def test_einstellungs_starter_findet_das_projekt_selbst(self):
        text = (WURZEL / "starter" / "Diktator Einstellungen.desktop").read_text(encoding="utf-8")
        self.assertIn("DIKTATOR_HOME", text)
        self.assertIn("readlink", text)
        self.assertNotIn("Path=", text)
        self.assertIn("einstellungen", text)

    def test_symbol_installer_kennt_mehrere_schreibtischnamen(self):
        text = (TOOLS / "symbol_installieren.sh").read_text(encoding="utf-8")
        self.assertIn("xdg-user-dir", text)
        self.assertIn("Schreibtisch", text)
        self.assertIn("Desktop", text)

    def test_startskript_nimmt_die_virtuelle_umgebung_des_projekts(self):
        kopf = START.read_text(encoding="utf-8").split('":"""')[0]
        self.assertIn(".venv/bin/python3", kopf)


if __name__ == "__main__":
    unittest.main()
