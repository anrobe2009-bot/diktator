"""Seite „Über“: Text aus den echten Einstellungen, Vorleser, schreibgeschütztes Textfeld."""

from tests import stille  # noqa: F401

import os
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import Mock, patch

from kern import einstellungen, letzter_motor, ueber_text, vorleser

MENUE = Path(__file__).resolve().parents[1] / "einstellungsmenue.py"
VERSION = "9.8.7"
STAND = "01.02.2026"


class TextTest(unittest.TestCase):
    def setUp(self):
        self.text = ueber_text.als_text(VERSION, STAND)

    def test_version_ist_die_erste_zeile(self):
        self.assertEqual(self.text.splitlines()[0], f"Diktator Version {VERSION}, Stand {STAND}")
        self.assertTrue(ueber_text.als_html(VERSION, STAND).startswith("<h1>Diktator Version"))

    def test_pflichtinhalte(self):
        for teil in ("OpenRouter-Schlüssel", "Whisper small", "Rückfall", "ohne Internet",
                     "Datenschutz", "an den gewählten Anbieter geschickt",
                     "bleibt alles auf Ihrem Rechner", "nur lokal", "Strg und Umschalt",
                     "Schlüssel eintragen", "Strg und V", "Aktueller Motor", "Motor ansagen",
                     "Über vorlesen", "Escape", "Nichts wird erfunden"):
            self.assertIn(teil, self.text)

    def test_ueberschriften_und_kurze_saetze(self):
        titel = [t for t, _ in ueber_text.abschnitte(VERSION, STAND)]
        self.assertEqual(titel[1:], ["Empfehlung", "Ohne Schlüssel oder ohne Netz",
                                     "Die Einstellungen", "Datenschutz", "Bedienung"])
        for _, absaetze in ueber_text.abschnitte(VERSION, STAND):
            for absatz in absaetze:
                for satz in re.split(r"(?<=[.!?])\s+", absatz):
                    self.assertLess(len(satz.split()), 45, satz)

    def test_einstellungen_im_text_sind_die_echten(self):
        # Der Reiter „Stil“ ist entfernt (die Stile wirkten nicht); der Text darf ihn nicht nennen.
        self.assertFalse(hasattr(ueber_text, "STIL_BESCHREIBUNG"))
        self.assertNotIn("Reiter Stil", self.text)
        self.assertNotIn("Schreibstil", self.text)
        self.assertEqual(set(ueber_text.TON_BESCHREIBUNG), set(einstellungen.TONSTUFEN))
        for name in einstellungen.TONSTUFEN:
            self.assertIn(ueber_text.TON_BESCHREIBUNG[name], self.text)
        for titel in einstellungen.WAHL_NAMEN.values():
            self.assertIn(titel, self.text)
        for modell in einstellungen.LOKALE_MODELLE:
            self.assertIn(modell, self.text)
        self.assertIn(f"Whisper {einstellungen.STANDARD.modell}", self.text)

    def test_jede_genannte_beschriftung_gibt_es_im_fenster(self):
        quelle = MENUE.read_text(encoding="utf-8").replace("&", "")
        for name in ueber_text.BEDIENELEMENTE:
            self.assertIn(name, quelle, name)
            self.assertIn(name, self.text, name)

    def test_nur_bestehende_tastenkuerzel_genannt(self):
        quelle = MENUE.read_text(encoding="utf-8")
        self.assertIn("Strg+Tab", quelle)             # Reiterwechsel ist im Fenster hinterlegt
        self.assertIn("Esc", quelle)
        self.assertNotRegex(self.text, r"Alt plus [A-Z]\b")   # keine erfundenen Alt-Buchstaben

    def test_vorlesestuecke_beginnen_mit_der_version(self):
        stuecke = ueber_text.vorlese_stuecke(VERSION, STAND)
        self.assertEqual(stuecke[0], f"Diktator Version {VERSION}, Stand {STAND}.")
        self.assertGreater(len(stuecke), 8)


class VorleserTest(unittest.TestCase):
    def prozess(self, fertig=True):
        p = Mock()
        p.poll.return_value = 0 if fertig else None
        return p

    def test_stueckweise_und_ende(self):
        gestartet = []
        popen = Mock(side_effect=lambda befehl, **_: gestartet.append(befehl) or self.prozess())
        leser = vorleser.Vorleser(["eins", "zwei"], suche=lambda n: "/x/" + n, popen=popen)
        self.assertTrue(leser.starten())
        self.assertEqual(gestartet[0], ["spd-say", "-w", "--", "eins"])
        self.assertTrue(leser.schritt())
        self.assertEqual(gestartet[1][-1], "zwei")
        self.assertFalse(leser.schritt())
        self.assertFalse(leser.laeuft)

    def test_warten_solange_ein_stueck_laeuft(self):
        popen = Mock(return_value=self.prozess(fertig=False))
        leser = vorleser.Vorleser(["eins", "zwei"], suche=lambda n: "/x/" + n, popen=popen)
        leser.starten()
        self.assertTrue(leser.schritt())
        self.assertEqual(popen.call_count, 1)

    def test_stoppen_beendet_prozess_und_bricht_sprachausgabe_ab(self):
        lauf = self.prozess(fertig=False)
        popen = Mock(return_value=lauf)
        leser = vorleser.Vorleser(["eins", "zwei"], suche=lambda n: "/x/" + n, popen=popen)
        leser.starten()
        self.assertTrue(leser.stoppen())
        lauf.terminate.assert_called_once()
        self.assertEqual(popen.call_args[0][0], ["spd-say", "-C"])
        self.assertFalse(leser.schritt())
        self.assertFalse(leser.stoppen())

    def test_ohne_werkzeug_still(self):
        leser = vorleser.Vorleser(["eins"], suche=lambda n: None, popen=Mock())
        self.assertFalse(leser.verfuegbar)
        with self.assertLogs(vorleser.logger, "WARNING"):
            self.assertFalse(leser.starten())

    def test_espeak_als_ersatz(self):
        popen = Mock(return_value=self.prozess())
        leser = vorleser.Vorleser(["eins"], suche=lambda n: n if n == "espeak-ng" else None,
                                  popen=popen)
        leser.starten()
        self.assertEqual(popen.call_args[0][0][0], "espeak-ng")


class FensterTest(unittest.TestCase):
    """Das Fenster wird offscreen aufgebaut und vor dem Anzeigen untersucht."""

    def test_textfeld_fokussierbar_schreibgeschuetzt_und_beschriftet(self):
        try:
            from PySide6 import QtCore, QtWidgets
        except ImportError:
            self.skipTest("PySide6 fehlt")
        sys.path.insert(0, str(MENUE.parents[1]))
        self.addCleanup(sys.path.remove, str(MENUE.parents[1]))
        import importlib
        menue = importlib.import_module("diktat2.einstellungsmenue")
        steuern = importlib.import_module("diktat2.steuern")
        gefunden = {}

        def pruefen(dialog):
            for feld in dialog.findChildren(QtWidgets.QTextEdit):
                if feld.accessibleName() == "Über den Diktator":
                    gefunden["titel"] = dialog.windowTitle()
                    gefunden["feld"] = (feld.isReadOnly(), feld.focusPolicy(),
                                        feld.tabChangesFocus(), feld.toPlainText())
            gefunden["ausgang"] = [
                (box.accessibleName(), box.itemText(0), box.itemData(0), box.count())
                for box in dialog.findChildren(QtWidgets.QComboBox)
                if box.accessibleName() == "Tonausgabe"]
            gefunden["knopf"] = [k.text() for k in dialog.findChildren(QtWidgets.QPushButton)
                                 if ("vorlesen" in k.text().replace("&", "")
                                     or "Version" in k.text().replace("&", ""))]
            return 0

        with patch.dict(os.environ, {"DISPLAY": ":99"}), \
                patch.object(letzter_motor, "ansagen"), \
                patch.object(QtWidgets.QDialog, "exec", pruefen):
            self.assertEqual(menue.oeffnen(), 0)
        schreibschutz, fokus, tab, text = gefunden["feld"]
        self.assertTrue(schreibschutz)
        self.assertNotEqual(fokus, QtCore.Qt.FocusPolicy.NoFocus)
        self.assertTrue(tab)
        self.assertTrue(text.startswith(f"Diktator Version {steuern.VERSION}, Stand {steuern.STAND}"))
        self.assertIn(f"Version {steuern.VERSION}", gefunden["titel"])
        self.assertIn("OpenRouter-Schlüssel", text)
        # Tonausgabe: beschriftet, Standard „wie das System“, weitere Ausgänge nach Vorhandensein.
        self.assertEqual(len(gefunden["ausgang"]), 1)
        name, erster, daten, anzahl = gefunden["ausgang"][0]
        self.assertEqual((erster, daten), ("Wie das System (Standard)", ""))
        self.assertGreaterEqual(anzahl, 1)
        # Alt-Kürzel neu verteilt (Reiter Motor, Schlüssel, Füllwörter, Töne, Über): Vers&ion.
        self.assertEqual(gefunden["knopf"], ["Über &vorlesen", "Vers&ion ansagen"])


if __name__ == "__main__":
    unittest.main()
