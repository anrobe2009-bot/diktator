"""Schutztests für die Bedienung des Einstellungsfensters nur mit der Tastatur (NVDA, Orca).

Das Fenster wird offscreen aufgebaut. Geprüft wird, was sich im Code belegen lässt: Tab-Reihenfolge,
Namen, Kürzel, Statusfeld, Rückfrage beim Schließen, Auswahlfelder mit Probeton, Kontrast.
Was nur ein echter Screenreader belegt, steht in PRUEFLISTE_NVDA_ORCA.md.
"""

from tests import stille  # noqa: F401

import contextlib
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from kern import einstellungen, hilfe, letzter_motor, schluesselpruefung

WURZEL = Path(__file__).resolve().parents[1]
MENUE = WURZEL / "einstellungsmenue.py"
QSS = WURZEL / "einstellungen.qss"
VORNE = ["Aktueller Motor"]      # zweiter Halt nach der Reiterleiste (Einstieg)
ENDE = ["Status", "Speichern", "Diktator beenden", "Schließen"]


def alt_buchstabe(text):
    treffer = re.search(r"&(.)", text)
    return treffer.group(1).lower() if treffer else None


class FensterBasis(unittest.TestCase):
    def setUp(self):
        try:
            from PySide6 import QtWidgets  # noqa: F401
        except ImportError:
            self.skipTest("PySide6 fehlt")
        sys.path.insert(0, str(WURZEL.parent))
        self.addCleanup(sys.path.remove, str(WURZEL.parent))
        import importlib
        self.menue = importlib.import_module("diktat2.einstellungsmenue")
        ordner = tempfile.TemporaryDirectory(prefix="barrierefrei-")
        self.addCleanup(ordner.cleanup)
        self.ordner = Path(ordner.name)
        self.datei = self.ordner / "einstellungen.json"

    def fenster(self, pruefen, **ersatz):
        """Baut das Fenster, ruft `pruefen(dialog)` statt exec auf. Nichts geht ins echte Projekt."""
        from PySide6 import QtWidgets
        ergebnis = {}

        def statt_exec(dialog):
            dialog.show()
            QtWidgets.QApplication.processEvents()
            ergebnis["wert"] = pruefen(dialog)
            dialog.hide()
            return 0

        with contextlib.ExitStack() as stapel:
            stapel.enter_context(patch.dict(os.environ, {"DISPLAY": ":99"}))
            stapel.enter_context(patch.object(QtWidgets.QDialog, "exec", statt_exec))
            stapel.enter_context(patch.object(einstellungen, "DATEI", self.datei))
            stapel.enter_context(patch.object(letzter_motor, "ansagen"))
            for name, wert in ersatz.items():
                stapel.enter_context(patch.object(self.menue, name, wert))
            self.assertEqual(self.menue.oeffnen(), 0)
        return ergebnis.get("wert")


class TabReihenfolgeTest(FensterBasis):
    def durchlauf(self, dialog, seite):
        from PySide6 import QtWidgets
        tabs = dialog.bedienelemente["tabs"]
        tabs.setCurrentIndex(seite)
        QtWidgets.QApplication.processEvents()
        start = dialog.bedienelemente["einstieg"]
        start.setFocus()
        namen = []
        for _ in range(60):
            dialog.focusNextChild()
            w = dialog.focusWidget()
            if w is start:
                return namen
            namen.append(w.accessibleName())
        self.fail(f"Fokusfalle: kein Rückweg zur Reiterleiste: {namen}")

    def test_jede_seite_in_logischer_reihenfolge_ohne_falle(self):
        erwartet = {
            0: ["Spracherkennung", "Lokales Modell", "Motor bei jedem Diktat ansagen",
                "Motor ansagen", "Speichern und Diktator starten"],
            1: ["Schlüssel eintragen", "Schlüssel prüfen und ablegen", "Funktion testen",
                "Schlüssel löschen"],
            2: ["Füllwörter entfernen", "Zusätzliche Füllwörter"],
            3: ["Tonlautstärke", "Tonausgabe"],
            4: ["Diktiertaste", "Taste jetzt aufnehmen"],
            5: ["Über den Diktator", "Über vorlesen", "Version ansagen"],
        }

        def pruefen(dialog):
            for seite, namen in erwartet.items():
                self.assertEqual(self.durchlauf(dialog, seite), VORNE + namen + ENDE, seite)
            return 0

        self.fenster(pruefen)

    def test_openai_modell_ist_erreichbar_wenn_es_waehlbar_ist(self):
        def pruefen(dialog):
            box = dialog.bedienelemente["erkennung"]
            box.setCurrentIndex(box.findData("openai"))
            namen = self.durchlauf(dialog, 0)
            self.assertIn("OpenAI-Modell", namen)
            self.assertLess(namen.index("Lokales Modell"), namen.index("OpenAI-Modell"))
            return 0

        self.fenster(pruefen)

    def test_umschalt_tab_geht_rueckwaerts_und_alles_fokussierbare_ist_im_ring(self):
        from PySide6 import QtCore, QtWidgets

        def pruefen(dialog):
            for seite in range(dialog.bedienelemente["tabs"].count()):
                vorwaerts = self.durchlauf(dialog, seite)
                start = dialog.bedienelemente["einstieg"]
                start.setFocus()
                rueckwaerts = []
                for _ in range(60):
                    dialog.focusPreviousChild()
                    w = dialog.focusWidget()
                    if w is start:
                        break
                    rueckwaerts.append(w.accessibleName())
                self.assertEqual(rueckwaerts[::-1], vorwaerts)
                # Jedes sichtbare, aktive, fokussierbare Element des Reiters ist im Ring.
                seitenwidget = dialog.bedienelemente["tabs"].currentWidget()
                for w in seitenwidget.findChildren(QtWidgets.QWidget):
                    if (w.isVisibleTo(dialog) and w.isEnabled()
                            and w.focusPolicy() != QtCore.Qt.FocusPolicy.NoFocus
                            and not w.focusProxy()):
                        self.assertIn(w.accessibleName(), vorwaerts, type(w).__name__)
            return 0

        self.fenster(pruefen)

    def test_einstieg_ist_die_reiterleiste_mit_namen(self):
        def pruefen(dialog):
            self.assertIs(dialog.focusWidget(), dialog.bedienelemente["einstieg"])
            tabs = dialog.bedienelemente["tabs"]
            self.assertEqual(tabs.tabBar().accessibleName(), "Einstellungskategorien")
            self.assertIn("Einstellungen", dialog.windowTitle())
            self.assertEqual([tabs.tabText(i).replace("&", "") for i in range(tabs.count())],
                             ["Motor", "Schlüssel", "Füllwörter", "Töne", "Taste (x)", "Über"])
            return 0

        self.fenster(pruefen)


class NamenTest(FensterBasis):
    def test_jedes_fokussierbare_element_hat_name_und_beschreibung(self):
        from PySide6 import QtCore, QtGui, QtWidgets

        def pruefen(dialog):
            geprueft = 0
            for w in dialog.findChildren(QtWidgets.QWidget):
                if w.focusPolicy() == QtCore.Qt.FocusPolicy.NoFocus or w.focusProxy():
                    continue
                if w.parent() is not None and w.parentWidget().inherits("QComboBoxPrivateContainer"):
                    continue     # Auswahlliste des Kombinationsfeldes, von Qt verwaltet
                art = type(w).__name__
                self.assertTrue(w.accessibleName().strip(), f"{art} ohne Namen: {w.objectName()}")
                if art not in ("QTabBar", "QToolButton"):   # Rollpfeile der Reiterleiste verwaltet Qt
                    self.assertTrue(w.accessibleDescription().strip(),
                                    f"{art} {w.accessibleName()} ohne Beschreibung")
                geprueft += 1
            self.assertGreaterEqual(geprueft, 20)
            # Seiten und Reiter tragen ebenfalls einen Namen.
            tabs = dialog.bedienelemente["tabs"]
            for i in range(tabs.count()):
                self.assertTrue(tabs.tabBar().accessibleTabName(i), i)
                self.assertTrue(tabs.widget(i).accessibleName())
            return 0

        self.fenster(pruefen)

    def test_screenreader_sieht_name_und_rolle(self):
        from PySide6 import QtGui, QtWidgets

        def pruefen(dialog):
            def schnittstelle(widget):
                return QtGui.QAccessible.queryAccessibleInterface(widget)

            rollen = QtGui.QAccessible.Role
            status = schnittstelle(dialog.bedienelemente["status"])
            self.assertEqual(status.text(QtGui.QAccessible.Text.Name), "Status")
            self.assertEqual(status.role(), rollen.EditableText)
            self.assertTrue(status.state().readOnly)
            self.assertTrue(status.state().focusable)
            box = schnittstelle(dialog.bedienelemente["ton"])
            self.assertEqual(box.role(), rollen.ComboBox)
            # Qt meldet für Kombinationsfelder als Schnittstellen-Name den aktuellen Wert; die
            # Eigenschaft accessibleName ist gesetzt. Wie NVDA/Orca das lesen: Prüfliste.
            self.assertEqual(dialog.bedienelemente["ton"].accessibleName(), "Tonlautstärke")
            self.assertIn("Eingabe", box.text(QtGui.QAccessible.Text.Description))
            motor = schnittstelle(dialog.bedienelemente["motor"])
            self.assertEqual(motor.text(QtGui.QAccessible.Text.Name), "Aktueller Motor")
            self.assertEqual(motor.role(), rollen.EditableText)
            self.assertTrue(motor.state().readOnly)
            self.assertTrue(motor.state().focusable)
            return 0

        self.fenster(pruefen)

    def test_beschriftungen_haben_buddy_und_zeigen_auf_das_richtige_feld(self):
        from PySide6 import QtWidgets

        def pruefen(dialog):
            mit_buddy = 0
            for beschriftung in dialog.findChildren(QtWidgets.QLabel):
                if alt_buchstabe(beschriftung.text()):
                    self.assertIsNotNone(beschriftung.buddy(), beschriftung.text())
                if beschriftung.buddy() is not None:
                    self.assertEqual(beschriftung.text().replace("&", ""),
                                     beschriftung.buddy().accessibleName())
                    mit_buddy += 1
            self.assertGreaterEqual(mit_buddy, 7)
            return 0

        self.fenster(pruefen)

    def test_reiter_stil_und_zweites_schluesselfeld_sind_weg(self):
        from PySide6 import QtWidgets

        def pruefen(dialog):
            tabs = dialog.bedienelemente["tabs"]
            self.assertNotIn("Stil", [tabs.tabText(i).replace("&", "") for i in range(tabs.count())])
            namen = [w.accessibleName() for w in dialog.findChildren(QtWidgets.QWidget)]
            self.assertNotIn("Schreibstil", namen)
            self.assertNotIn("OpenAI-API-Schlüssel", namen)
            schluesselfelder = [w for w in dialog.findChildren(QtWidgets.QLineEdit)
                                if "Schlüssel" in w.accessibleName()]
            self.assertEqual([w.accessibleName() for w in schluesselfelder], ["Schlüssel eintragen"])
            return 0

        self.fenster(pruefen)


class KuerzelTest(FensterBasis):
    def sammeln(self, dialog):
        from PySide6 import QtWidgets
        gefunden = []
        for w in (dialog.findChildren(QtWidgets.QLabel)
                  + dialog.findChildren(QtWidgets.QAbstractButton)):
            text = w.text()
            buchstabe = alt_buchstabe(text)
            if buchstabe:
                gefunden.append((buchstabe, text))
        tabs = dialog.bedienelemente["tabs"]
        for i in range(tabs.count()):
            gefunden.append((alt_buchstabe(tabs.tabText(i)), "Reiter " + tabs.tabText(i)))
        return gefunden

    def test_kein_alt_kuerzel_kommt_doppelt_vor(self):
        def pruefen(dialog):
            gefunden = self.sammeln(dialog)
            self.assertGreaterEqual(len(gefunden), 20)
            buchstaben = [b for b, _ in gefunden]
            doppelt = sorted({b for b in buchstaben if buchstaben.count(b) > 1})
            self.assertEqual(doppelt, [], gefunden)
            texte = dict((t.replace("&", ""), b) for b, t in gefunden)
            self.assertEqual(texte["Diktator beenden"], "k")        # bleibt Alt+K
            return 0

        self.fenster(pruefen)

    def test_jeder_reiter_und_jedes_element_hat_ein_kuerzel_ausser_infotexten(self):
        from PySide6 import QtWidgets

        def pruefen(dialog):
            knoepfe = dialog.findChildren(QtWidgets.QPushButton)
            self.assertGreaterEqual(len(knoepfe), 11)
            for w in knoepfe:
                self.assertTrue(alt_buchstabe(w.text()), w.text())
            kaestchen = dialog.findChildren(QtWidgets.QCheckBox)
            self.assertEqual(len(kaestchen), 2)
            for box in kaestchen:          # Klick auf den Text schaltet um: Text im Kästchen selbst
                self.assertTrue(alt_buchstabe(box.text()), box.accessibleName())
            return 0

        self.fenster(pruefen)


class StatusTest(FensterBasis):
    def test_statusfeld_ist_fokussierbar_schreibgeschuetzt_und_im_tabring(self):
        from PySide6 import QtCore, QtWidgets

        def pruefen(dialog):
            status = dialog.bedienelemente["status"]
            self.assertIsInstance(status, QtWidgets.QPlainTextEdit)
            self.assertTrue(status.isReadOnly())
            self.assertNotEqual(status.focusPolicy(), QtCore.Qt.FocusPolicy.NoFocus)
            self.assertTrue(status.tabChangesFocus())
            self.assertIn("Status", self.durchlauf_namen(dialog))
            self.assertTrue(status.toPlainText().strip())     # nie leer: „Bereit …“
            return 0

        self.fenster(pruefen)

    def durchlauf_namen(self, dialog):
        start = dialog.bedienelemente["einstieg"]
        start.setFocus()
        namen = []
        for _ in range(60):
            dialog.focusNextChild()
            if dialog.focusWidget() is start:
                break
            namen.append(dialog.focusWidget().accessibleName())
        return namen

    def test_f1_zeigt_die_hilfe_im_statusfeld_und_setzt_den_fokus_dorthin(self):
        def pruefen(dialog):
            dialog.bedienelemente["einstieg"].setFocus()
            self.assertEqual(dialog.bedienelemente["hilfe"].key().toString(), "F1")
            dialog.bedienelemente["hilfe"].activated.emit()
            status = dialog.bedienelemente["status"]
            self.assertEqual(status.toPlainText(), hilfe.HILFE_TEXT)
            self.assertIs(dialog.focusWidget(), status)
            for wort in ("Tab", "Umschalt", "Escape", "F1"):
                self.assertIn(wort, hilfe.HILFE_TEXT)
            return 0

        self.fenster(pruefen)

    def test_hilfe_wird_nur_beim_ersten_oeffnen_angesagt(self):
        marker = self.ordner / "marker"
        ansage = Mock()
        gesehen = []

        def pruefen(dialog):
            gesehen.append(dialog.bedienelemente["status"].toPlainText())
            return 0

        with patch.dict(os.environ, {"DIKTAT2_HILFE_DATEI": str(marker)}), \
                patch.object(letzter_motor, "ansagen", ansage):
            from PySide6 import QtWidgets
            for _ in range(2):
                with contextlib.ExitStack() as stapel:
                    stapel.enter_context(patch.dict(os.environ, {"DISPLAY": ":99"}))
                    stapel.enter_context(patch.object(einstellungen, "DATEI", self.datei))
                    stapel.enter_context(patch.object(
                        QtWidgets.QDialog, "exec", lambda d: pruefen(d)))
                    self.menue.oeffnen()
        self.assertEqual(gesehen[0], hilfe.HILFE_TEXT)
        self.assertNotEqual(gesehen[1], hilfe.HILFE_TEXT)
        ansage.assert_called_once_with(hilfe.HILFE_TEXT)
        self.assertTrue(marker.exists())

    def test_schluesselpruefung_legt_das_ergebnis_ins_statusfeld_mit_fokus(self):
        from PySide6 import QtCore, QtTest, QtWidgets
        ergebnis = schluesselpruefung.Ergebnis(
            schluesselpruefung.FUNKTIONIERT, "Schlüssel gültig und funktioniert.")

        def pruefen(dialog):
            eintrag = next(w for w in dialog.findChildren(QtWidgets.QLineEdit)
                           if w.accessibleName() == "Schlüssel eintragen")
            dialog.bedienelemente["tabs"].setCurrentIndex(1)       # Reiter Schlüssel
            eintrag.setFocus()
            eintrag.setText("attrappe")
            QtTest.QTest.keyClick(eintrag, QtCore.Qt.Key.Key_Return)
            status = dialog.bedienelemente["status"]
            frist = time.monotonic() + 5
            while time.monotonic() < frist and "gültig" not in status.toPlainText():
                QtWidgets.QApplication.processEvents()
                time.sleep(0.01)
            self.assertIn("Schlüssel gültig und funktioniert.", status.toPlainText())
            self.assertIs(dialog.focusWidget(), status)
            self.assertEqual(eintrag.text(), "")
            return 0

        with patch.object(schluesselpruefung, "eintragen", return_value=[ergebnis]):
            self.fenster(pruefen, ton_spielen=Mock())


class SchliessenTest(FensterBasis):
    def fragen(self, antwort, aenderung=True):
        """Öffnet das Fenster, ändert etwas, drückt Esc; `antwort` ist der gedrückte Knopf."""
        from PySide6 import QtCore, QtTest, QtWidgets
        spur = {"fragen": [], "offen": None}

        def frage_zeigen(frage):
            knoepfe = {b.text().replace("&", ""): b for b in frage.buttons()}
            spur["fragen"].append({
                "titel": frage.windowTitle(), "text": frage.text(),
                "knoepfe": [b.text() for b in frage.buttons()],
                "standard": frage.defaultButton().text(),
                "escape": frage.escapeButton().text(),
                "fokus": knoepfe["Abbrechen"].hasFocus() or frage.defaultButton() is knoepfe["Abbrechen"],
            })
            knoepfe[antwort].click()
            return 0

        def pruefen(dialog):
            if aenderung:
                box = dialog.bedienelemente["lokal"]
                box.setCurrentIndex(1 - box.currentIndex())
            dialog.bedienelemente["einstieg"].setFocus()
            with patch.object(QtWidgets.QMessageBox, "exec", frage_zeigen):
                QtTest.QTest.keyClick(dialog, QtCore.Qt.Key.Key_Escape)
                QtWidgets.QApplication.processEvents()
            spur["offen"] = dialog.isVisible()
            spur["status"] = dialog.bedienelemente["status"].toPlainText()
            return 0

        self.fenster(pruefen)
        return spur

    def test_esc_ohne_aenderung_schliesst_ohne_frage(self):
        spur = self.fragen("Abbrechen", aenderung=False)
        self.assertEqual(spur["fragen"], [])
        self.assertFalse(spur["offen"])

    def test_esc_mit_aenderung_fragt_und_fokus_liegt_auf_abbrechen(self):
        spur = self.fragen("Abbrechen")
        self.assertEqual(len(spur["fragen"]), 1)
        frage = spur["fragen"][0]
        self.assertEqual(frage["text"], "Änderungen speichern?")
        self.assertEqual(sorted(frage["knoepfe"]), ["&Abbrechen", "&Speichern", "&Verwerfen"])
        self.assertEqual(frage["standard"], "&Abbrechen")
        self.assertEqual(frage["escape"], "&Abbrechen")
        self.assertTrue(frage["fokus"])
        buchstaben = [alt_buchstabe(t) for t in frage["knoepfe"]]
        self.assertEqual(len(set(buchstaben)), 3)
        self.assertTrue(spur["offen"])                 # Abbrechen: Fenster bleibt offen
        self.assertIn("Abgebrochen", spur["status"])
        self.assertFalse(self.datei.exists())          # nichts gespeichert

    def test_verwerfen_schliesst_ohne_zu_speichern(self):
        spur = self.fragen("Verwerfen")
        self.assertFalse(spur["offen"])
        self.assertFalse(self.datei.exists())

    def test_speichern_schreibt_und_schliesst(self):
        spur = self.fragen("Speichern")
        self.assertFalse(spur["offen"])
        self.assertTrue(self.datei.exists())
        self.assertEqual(einstellungen.laden(self.datei).modell, "medium")

    def test_fensterkreuz_und_schliessen_fragen_ebenfalls(self):
        from PySide6 import QtWidgets
        zaehler = []

        def pruefen(dialog):
            box = dialog.bedienelemente["lokal"]
            box.setCurrentIndex(1 - box.currentIndex())

            def abbrechen(frage):
                zaehler.append(frage.text())
                [b for b in frage.buttons() if "Abbrechen" in b.text()][0].click()
                return 0

            with patch.object(QtWidgets.QMessageBox, "exec", abbrechen):
                dialog.close()
                dialog.bedienelemente["schliessen"].click()
            self.assertTrue(dialog.isVisible())
            return 0

        self.fenster(pruefen)
        self.assertEqual(zaehler, ["Änderungen speichern?"] * 2)

    def test_nach_speichern_gibt_es_keine_rueckfrage_mehr(self):
        from PySide6 import QtCore, QtTest, QtWidgets

        def pruefen(dialog):
            box = dialog.bedienelemente["lokal"]
            box.setCurrentIndex(1 - box.currentIndex())
            dialog.bedienelemente["speichern"].click()
            self.assertIs(dialog.focusWidget(), dialog.bedienelemente["status"])
            self.assertIn("gespeichert", dialog.bedienelemente["status"].toPlainText())
            with patch.object(QtWidgets.QMessageBox, "exec", side_effect=AssertionError("Frage")):
                QtTest.QTest.keyClick(dialog, QtCore.Qt.Key.Key_Escape)
            self.assertFalse(dialog.isVisible())
            return 0

        self.fenster(pruefen)


class AuswahlfelderTest(FensterBasis):
    def test_pfeiltasten_speichern_nicht_eingabe_uebernimmt_mit_probeton(self):
        from PySide6 import QtCore, QtTest
        from ton import klang
        aufrufe = []
        gespielt = threading.Event()

        def abspielen(werte, ziel=None):
            aufrufe.append((werte, ziel))
            gespielt.set()
            return True

        def pruefen(dialog):
            box = dialog.bedienelemente["ton"]
            box.setFocus()
            self.assertEqual(box.currentData(), "laut")
            QtTest.QTest.keyClick(box, QtCore.Qt.Key.Key_Up)
            self.assertEqual(box.currentData(), "mittel")
            QtTest.QTest.keyClick(box, QtCore.Qt.Key.Key_Up)
            self.assertEqual(box.currentData(), "leise")
            self.assertFalse(self.datei.exists(), "Pfeiltasten dürfen nichts speichern")
            self.assertEqual(aufrufe, [])
            QtTest.QTest.keyClick(box, QtCore.Qt.Key.Key_Return)
            self.assertTrue(gespielt.wait(5), "Probeton fehlt")
            self.assertEqual(einstellungen.laden(self.datei).lautstaerke,
                             einstellungen.TONSTUFEN["leise"])
            self.assertIn("übernommen", dialog.bedienelemente["status"].toPlainText())
            return 0

        self.fenster(pruefen, _abspielen=abspielen)
        # Nur der bestehende Startton, nur in der gewählten Lautstärke, auf dem Standardausgang.
        self.assertEqual(aufrufe, [(klang.werte_start(einstellungen.TONSTUFEN["leise"]), "")])

    def test_tonausgabe_uebernimmt_erst_mit_eingabe(self):
        from PySide6 import QtCore, QtTest
        gespielt = threading.Event()
        aufrufe = []

        def abspielen(werte, ziel=None):
            aufrufe.append(ziel)
            gespielt.set()
            return True

        def pruefen(dialog):
            box = dialog.bedienelemente["ausgang"]
            box.addItem("Testgerät", "testgeraet")
            box.setFocus()
            box.setCurrentIndex(box.count() - 1)
            self.assertFalse(self.datei.exists())
            QtTest.QTest.keyClick(box, QtCore.Qt.Key.Key_Enter)
            self.assertTrue(gespielt.wait(5))
            self.assertEqual(einstellungen.laden(self.datei).ton_ausgang, "testgeraet")
            return 0

        self.fenster(pruefen, _abspielen=abspielen)
        self.assertEqual(aufrufe, ["testgeraet"])

    def test_beschreibung_nennt_die_bedienung(self):
        def pruefen(dialog):
            for name in ("ton", "ausgang"):
                text = dialog.bedienelemente[name].accessibleDescription()
                self.assertIn("Pfeiltasten", text)
                self.assertIn("Eingabe", text)
                self.assertIn("Speichern", text)
            return 0

        self.fenster(pruefen)

    def test_speichern_uebernimmt_auch_ohne_eingabe(self):
        def pruefen(dialog):
            box = dialog.bedienelemente["ton"]
            box.setCurrentIndex(0)
            dialog.bedienelemente["speichern"].click()
            return 0

        self.fenster(pruefen)
        self.assertEqual(einstellungen.laden(self.datei).lautstaerke,
                         einstellungen.TONSTUFEN["leise"])


class AufbauTest(FensterBasis):
    """Übersichtlicher Aufbau: ein Thema je Reiter, Motorzeile oben, kein Bildlauf, skalierbar."""

    GROSS = (0, 0, 3000, 2000)       # so großer Schirm, dass die Standardgröße nie gekappt wird

    def standard(self, dialog):
        from PySide6 import QtCore, QtWidgets
        dialog.resize(dialog.standardgroesse(QtCore.QRect(*self.GROSS)))
        QtWidgets.QApplication.processEvents()

    def seiten(self, dialog):
        from PySide6 import QtWidgets
        tabs = dialog.bedienelemente["tabs"]
        for i in range(tabs.count()):
            tabs.setCurrentIndex(i)
            QtWidgets.QApplication.processEvents()
            yield tabs.tabText(i).replace("&", ""), tabs.widget(i)

    def test_ein_thema_je_reiter_mit_ueberschrift_und_wenigen_elementen(self):
        from PySide6 import QtCore, QtWidgets

        def pruefen(dialog):
            namen = []
            for name, seite in self.seiten(dialog):
                namen.append(name)
                kopf = seite.widget().findChildren(QtWidgets.QLabel, "seitenkopf")
                self.assertEqual(len(kopf), 1, name)
                self.assertTrue(kopf[0].text().strip())
                elemente = [w for w in seite.widget().findChildren(QtWidgets.QWidget)
                            if w.focusPolicy() != QtCore.Qt.FocusPolicy.NoFocus
                            and not w.focusProxy()
                            and not (w.parentWidget() is not None
                                     and w.parentWidget().inherits("QComboBoxPrivateContainer"))]
                self.assertLessEqual(len(elemente), 6, name)      # wenige Elemente je Reiter
                self.assertLessEqual(len(name), 12, name)         # kurze Namen
            self.assertEqual(namen, ["Motor", "Schlüssel", "Füllwörter", "Töne", "Taste (x)", "Über"])
            return 0

        self.fenster(pruefen)

    def test_bei_standardgroesse_kein_bildlauf_auf_keinem_reiter(self):
        def pruefen(dialog):
            self.standard(dialog)
            for name, seite in self.seiten(dialog):
                self.assertFalse(seite.verticalScrollBar().isVisible(), name)
                self.assertFalse(seite.horizontalScrollBar().isVisible(), name)
                self.assertLessEqual(seite.widget().sizeHint().height(),
                                     seite.viewport().height(), name)
                self.assertLessEqual(seite.widget().sizeHint().width(),
                                     seite.viewport().width(), name)
            return 0

        self.fenster(pruefen)

    def test_vollbild_nutzt_den_platz_und_skaliert_schrift_ohne_bildlauf(self):
        from PySide6 import QtCore, QtWidgets

        def pruefen(dialog):
            self.assertTrue(dialog.windowFlags() & QtCore.Qt.WindowType.WindowMaximizeButtonHint)
            self.assertTrue(dialog.isSizeGripEnabled())
            self.standard(dialog)
            referenz = dialog.size()
            box = dialog.bedienelemente["lokal"]
            klein = box.font().pointSizeF()
            breite_klein = box.width()
            self.assertEqual(dialog.skalierung(), 1.0)
            dialog.resize(1920, 1040)
            QtWidgets.QApplication.processEvents()
            self.assertGreater(dialog.skalierung(), 1.0)
            self.assertLessEqual(dialog.skalierung(), 1.5)
            self.assertGreater(box.font().pointSizeF(), klein)        # Schrift wächst mit
            self.assertGreater(box.width(), breite_klein)             # Inhalt nutzt die Breite
            for name, seite in self.seiten(dialog):
                self.assertFalse(seite.verticalScrollBar().isVisible(), name)
                self.assertFalse(seite.horizontalScrollBar().isVisible(), name)
            dialog.resize(referenz)
            QtWidgets.QApplication.processEvents()
            self.assertEqual(dialog.skalierung(), 1.0)                # zurück: wieder Standard
            self.assertEqual(box.font().pointSizeF(), klein)
            return 0

        self.fenster(pruefen)

    def test_bei_kleinem_fenster_darf_ein_reiter_scrollen(self):
        from PySide6 import QtCore, QtWidgets

        def pruefen(dialog):
            dialog.resize(dialog.minimumSizeHint())
            QtWidgets.QApplication.processEvents()
            tabs = dialog.bedienelemente["tabs"]
            tabs.setCurrentIndex(0)
            QtWidgets.QApplication.processEvents()
            seite = tabs.widget(0)
            self.assertEqual(seite.verticalScrollBarPolicy(),
                             QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            # Winzig: Der Inhalt bleibt erreichbar, weil die Seite scrollt.
            self.assertTrue(seite.verticalScrollBar().isVisible())
            return 0

        self.fenster(pruefen)

    def test_motorzeile_oben_einzeilig_mit_text_und_symbol(self):
        from PySide6 import QtWidgets
        zustaende = {
            "ki": {"anbieter": "openrouter", "modell": "x", "grund": ""},
            "lokal": {"anbieter": "whisper-lokal", "modell": "small", "grund": ""},
            "rueckfall": {"anbieter": "whisper-lokal", "modell": "small", "grund": "kein Netz"},
            "leer": None,
        }
        texte = {}

        def pruefen(dialog):
            motor = dialog.bedienelemente["motor"]
            tabs = dialog.bedienelemente["tabs"]
            self.assertIsInstance(motor, QtWidgets.QLineEdit)            # genau eine Zeile
            self.assertTrue(motor.isReadOnly())
            self.assertEqual(motor.accessibleName(), "Aktueller Motor")
            self.assertLess(motor.mapTo(dialog, motor.rect().topLeft()).y(),
                            tabs.mapTo(dialog, tabs.rect().topLeft()).y())      # ganz oben
            self.assertLess(motor.height(), 2.5 * motor.fontMetrics().lineSpacing())
            texte[motor.property("motorart")] = motor.text()
            return 0

        for art, zustand in zustaende.items():
            with patch.object(letzter_motor, "lesen", return_value=zustand):
                self.fenster(pruefen)
        self.assertEqual(set(texte), set(zustaende))
        for art, text in texte.items():
            self.assertTrue(text.startswith("Motor: "), text)
        formen = {art: texte[art].split()[1] for art in texte}
        self.assertEqual(len(set(formen.values())), 4, formen)            # vier Symbole
        self.assertEqual(len(set(texte.values())), 4)                      # vier Texte
        self.assertIn("KI", texte["ki"])
        self.assertIn("Lokal", texte["lokal"])
        self.assertIn("Rückfall", texte["rueckfall"])

    def test_statusfeld_hat_hoechstens_zwei_zeilen(self):
        def pruefen(dialog):
            status = dialog.bedienelemente["status"]
            self.assertLessEqual(status.height(), 3 * status.fontMetrics().lineSpacing())
            return 0

        self.fenster(pruefen)

    def test_knopfleiste_sichtbar_in_tab_reihenfolge_und_umlauf(self):
        from PySide6 import QtCore, QtTest

        def pruefen(dialog):
            namen = {}
            for w in dialog.findChildren(type(dialog.bedienelemente["speichern"])):
                namen[w.accessibleName()] = w.mapTo(dialog, w.rect().topLeft()).x()
            self.assertLess(namen["Speichern"], namen["Diktator beenden"])
            self.assertLess(namen["Diktator beenden"], namen["Schließen"])
            b = dialog.bedienelemente
            b["schliessen"].setFocus()
            QtTest.QTest.keyClick(b["schliessen"], QtCore.Qt.Key.Key_Tab)
            self.assertIs(dialog.focusWidget(), b["einstieg"])
            QtTest.QTest.keyClick(b["einstieg"], QtCore.Qt.Key.Key_Tab,
                                  QtCore.Qt.KeyboardModifier.ShiftModifier)
            self.assertIs(dialog.focusWidget(), b["schliessen"])
            b["einstieg"].setFocus()
            QtTest.QTest.keyClick(b["einstieg"], QtCore.Qt.Key.Key_Tab)
            self.assertIs(dialog.focusWidget(), b["motor"])
            return 0

        self.fenster(pruefen)


class SehrestTest(unittest.TestCase):
    """Kontrast und Fokusrahmen: nur Zahlen aus den echten Farbtabellen, ohne Qt."""

    def setUp(self):
        sys.path.insert(0, str(WURZEL.parent))
        self.addCleanup(sys.path.remove, str(WURZEL.parent))
        import importlib
        self.menue = importlib.import_module("diktat2.einstellungsmenue")
        self.qss = QSS.read_text(encoding="utf-8")

    def test_textfarben_erreichen_wcag_aa(self):
        f = self.menue.FARBEN
        d = self.menue.FARBEN_DEAKTIVIERT
        paare = {
            "Text auf Fenster": (f["WindowText"], f["Window"]),
            "Text auf Eingabefeld": (f["Text"], f["Base"]),
            "Text auf Knopf": (f["ButtonText"], f["Button"]),
            "Auswahl": (f["HighlightedText"], f["Highlight"]),
            "Platzhalter": (f["PlaceholderText"], f["Base"]),
            "Deaktiviert auf Fenster": (d["WindowText"], f["Window"]),
            "Deaktiviert auf Eingabefeld": (d["Text"], f["Base"]),
            "Deaktiviert auf Knopf": (d["ButtonText"], f["Button"]),
        }
        for art, (hinten, vorn) in self.menue.MOTOR_FARBEN.items():
            paare[f"Motor {art}"] = (vorn, hinten)
        for name, (vordergrund, hintergrund) in paare.items():
            self.assertGreaterEqual(self.menue.kontrast(vordergrund, hintergrund), 4.5, name)

    def test_fokusrahmen_hebt_sich_deutlich_ab(self):
        f = self.menue.FARBEN
        fokus = self.menue.FOKUSFARBE
        for grund in (f["Window"], f["Base"], f["Button"]):
            self.assertGreaterEqual(self.menue.kontrast(fokus, grund), 3.0, grund)
        self.assertGreaterEqual(self.menue.kontrast(fokus, f["Window"]), 7.0)
        # Die farbig gefüllte Motoranzeige hat einen weißen, dickeren Rahmen (Gelb auf Gelb wäre unsichtbar).
        self.assertGreaterEqual(self.menue.kontrast("#ffffff", f["Window"]), 7.0)
        self.assertRegex(self.qss, r'QLineEdit\[motorart\]:focus \{ border: 0\.3em solid #ffffff')

    def test_stildatei_hat_fokusregeln_fuer_alle_bedienelemente_und_keine_pixel(self):
        self.assertIn(self.menue.FOKUSFARBE, self.qss)
        for auswahl in ("QPushButton:focus", "QComboBox:focus", "QLineEdit:focus",
                        "QPlainTextEdit:focus", "QTextEdit:focus", "QCheckBox:focus",
                        "QTabBar::tab:selected:focus"):
            self.assertIn(auswahl, self.qss)
        self.assertNotRegex(self.qss, r"\d\s*px\b", "feste Pixelgrößen")
        for art, (hinten, vorn) in self.menue.MOTOR_FARBEN.items():
            self.assertRegex(self.qss, rf'motorart="{art}"\][^}}]*{hinten}[^}}]*{vorn}')

    def test_keine_information_nur_ueber_farbe_und_keine_inline_stile(self):
        quelle = MENUE.read_text(encoding="utf-8")
        self.assertEqual(quelle.count("setStyleSheet("), 1)    # nur die Stildatei
        self.assertIn("STIL_DATEI.read_text", quelle)
        self.assertNotIn("setFixedSize", quelle)
        self.assertNotIn("setFixedWidth", quelle)
        # Der Motor steht im Text (Form und Name), die Farbe ist nur Zugabe.
        self.assertIn("{a['form']} {a['text']}", quelle)


class DoppelstartTest(unittest.TestCase):
    def test_symbol_startet_mit_falls_aus_und_der_knopf_startet_neu(self):
        vorlage = (WURZEL.parent / "tools" / "diktator.desktop.vorlage").read_text(encoding="utf-8")
        self.assertRegex(vorlage, r'(?m)^Exec=".*diktator_start\.sh" --falls-aus$')
        installer = (WURZEL.parent / "tools" / "symbol_installieren.sh").read_text(encoding="utf-8")
        self.assertIn("--falls-aus", installer)
        menue = MENUE.read_text(encoding="utf-8")
        self.assertNotIn("--falls-aus", menue)           # „Speichern und Diktator starten“ = Neustart


if __name__ == "__main__":
    unittest.main()
