"""Tastaturtests des Einstellungsfensters (WCAG 2.1.1, 2.1.2, 2.1.4, 4.1.2), offscreen mit Attrappen.

Alle echten Handler der Knöpfe werden getrennt, es wird nichts gespeichert, gesendet oder beendet.
Die Einstellungsdatei liegt in einem Temp-Ordner. Echte NVDA/Orca-Tests fehlen
(siehe BARRIEREFREIHEIT.md und PRUEFLISTE_NVDA_ORCA.md).
"""

from tests import stille  # noqa: F401

from pathlib import Path
import json
import re
import tempfile
import unittest
from unittest.mock import patch

from kern import einstellungen, tastenbelegung
from taste import quelle, quelle_windows
from taste.lauf import laufen
from taste.quelle import AttrappenQuelle, FesteUhr
from taste.zustand import Tastenmaschine
from tests.test_barrierefreiheit import FensterBasis

WURZEL = Path(__file__).resolve().parents[1]
# Tasten, die NVDA/Orca als Bedientasten nutzen: der Diktator darf sie nicht belegen.
SCREENREADER_TASTEN = ("Insert", "Caps_Lock", "KP_", "XK_Num_Lock", "VK_INSERT", "VK_CAPITAL",
                       "VK_NUMPAD", "VK_NUMLOCK")


def knoepfe(dialog):
    from PySide6 import QtWidgets
    return [b for b in dialog.findChildren(QtWidgets.QPushButton) if b.isVisible() and b.isEnabled()]


def klicks_zaehlen(dialog):
    """Trennt alle echten Handler und hängt Zähler an; so löst keine Taste eine Folge aus."""
    zaehler = {}
    from PySide6 import QtWidgets
    for knopf in dialog.findChildren(QtWidgets.QPushButton):
        try:
            knopf.clicked.disconnect()
        except (RuntimeError, TypeError):
            pass
        name = knopf.accessibleName() or knopf.text()
        zaehler[name] = 0

        def zaehlen(_=False, name=name):
            zaehler[name] += 1
        knopf.clicked.connect(zaehlen)
    return zaehler


class KnopfTastenTest(FensterBasis):
    def taste_je_knopf(self, taste):
        from PySide6 import QtTest, QtWidgets

        def pruefen(dialog):
            zaehler = klicks_zaehlen(dialog)
            tabs = dialog.bedienelemente["tabs"]
            fehlt = []
            for seite in range(tabs.count()):
                tabs.setCurrentIndex(seite)
                QtWidgets.QApplication.processEvents()
                for knopf in knoepfe(dialog):
                    name = knopf.accessibleName()
                    vorher = zaehler[name]
                    knopf.setFocus()
                    QtTest.QTest.keyClick(knopf, taste)
                    QtWidgets.QApplication.processEvents()
                    if zaehler[name] != vorher + 1:
                        fehlt.append(name)
            self.assertEqual(sorted(set(fehlt)), [], f"löst mit {taste} nicht aus")
            self.assertGreaterEqual(len(zaehler), 8)
            return 0

        self.fenster(pruefen)

    def test_leertaste_loest_jeden_knopf_aus(self):
        from PySide6 import QtCore
        self.taste_je_knopf(QtCore.Qt.Key.Key_Space)

    def test_eingabetaste_loest_jeden_knopf_aus(self):
        from PySide6 import QtCore
        self.taste_je_knopf(QtCore.Qt.Key.Key_Return)

    def test_enter_im_zahlenblock_loest_jeden_knopf_aus(self):
        from PySide6 import QtCore
        self.taste_je_knopf(QtCore.Qt.Key.Key_Enter)

    def test_eingabetaste_im_textfeld_loest_keinen_knopf_aus(self):
        from PySide6 import QtCore, QtTest

        def pruefen(dialog):
            zaehler = klicks_zaehlen(dialog)
            dialog.bedienelemente["tabs"].setCurrentIndex(1)
            from PySide6 import QtWidgets
            QtWidgets.QApplication.processEvents()
            feld = dialog.findChildren(QtWidgets.QLineEdit)
            feld = [f for f in feld if f.isVisible() and not f.isReadOnly()][0]
            feld.setFocus()
            QtTest.QTest.keyClick(feld, QtCore.Qt.Key.Key_Return)
            self.assertEqual(sum(zaehler.values()), 0)
            return 0

        self.fenster(pruefen)


class TextfeldTastenTest(FensterBasis):
    def test_strg_a_und_c_im_statusfeld_und_motorzeile(self):
        from PySide6 import QtCore, QtTest, QtWidgets

        def pruefen(dialog):
            status = dialog.bedienelemente["status"]
            status.setPlainText("Probe Eins Zwei")
            status.setFocus()
            QtTest.QTest.keyClick(status, QtCore.Qt.Key.Key_A, QtCore.Qt.KeyboardModifier.ControlModifier)
            self.assertEqual(status.textCursor().selectedText(), "Probe Eins Zwei")
            QtTest.QTest.keyClick(status, QtCore.Qt.Key.Key_C, QtCore.Qt.KeyboardModifier.ControlModifier)
            self.assertEqual(QtWidgets.QApplication.clipboard().text(), "Probe Eins Zwei")
            return 0

        self.fenster(pruefen)

    def test_strg_a_c_v_x_z_im_eingabefeld(self):
        from PySide6 import QtCore, QtTest, QtWidgets
        strg = QtCore.Qt.KeyboardModifier.ControlModifier

        def pruefen(dialog):
            dialog.bedienelemente["tabs"].setCurrentIndex(2)
            QtWidgets.QApplication.processEvents()
            feld = [f for f in dialog.findChildren(QtWidgets.QLineEdit)
                    if f.isVisible() and not f.isReadOnly()][0]
            feld.setFocus()
            QtTest.QTest.keyClicks(feld, "Hallo")
            QtTest.QTest.keyClick(feld, QtCore.Qt.Key.Key_A, strg)
            self.assertEqual(feld.selectedText(), "Hallo")
            QtTest.QTest.keyClick(feld, QtCore.Qt.Key.Key_X, strg)
            self.assertEqual(feld.text(), "")
            QtTest.QTest.keyClick(feld, QtCore.Qt.Key.Key_Z, strg)
            self.assertEqual(feld.text(), "Hallo")
            QtTest.QTest.keyClick(feld, QtCore.Qt.Key.Key_A, strg)
            QtTest.QTest.keyClick(feld, QtCore.Qt.Key.Key_C, strg)
            QtTest.QTest.keyClick(feld, QtCore.Qt.Key.Key_Right)
            QtTest.QTest.keyClick(feld, QtCore.Qt.Key.Key_V, strg)
            self.assertEqual(feld.text(), "HalloHallo")
            return 0

        self.fenster(pruefen)

    def test_kontextmenue_ist_erlaubt_und_oeffnet_bei_tastaturausloesung(self):
        """Menütaste und Umschalt+F10 liefert das Betriebssystem als Kontextmenü-Ereignis (Tastatur)."""
        from PySide6 import QtCore, QtGui, QtWidgets
        def pruefen(dialog):
            dialog.bedienelemente["tabs"].setCurrentIndex(2)
            QtWidgets.QApplication.processEvents()
            felder = [f for f in dialog.findChildren(QtWidgets.QLineEdit) if f.isVisible()]
            felder.append(dialog.bedienelemente["status"])
            for feld in felder:
                self.assertNotEqual(feld.contextMenuPolicy(),
                                    QtCore.Qt.ContextMenuPolicy.NoContextMenu)
                feld.setFocus()
                ereignis = QtGui.QContextMenuEvent(
                    QtGui.QContextMenuEvent.Reason.Keyboard, feld.rect().center())
                QtWidgets.QApplication.sendEvent(feld, ereignis)
                menue = QtWidgets.QApplication.activePopupWidget()
                self.assertIsInstance(menue, QtWidgets.QMenu,
                                      feld.accessibleName() or feld.objectName())
                self.assertTrue(menue.actions())
                menue.close()
            return 0

        self.fenster(pruefen)


class DialogTastenTest(FensterBasis):
    def test_beenden_rueckfrage_esc_und_fokus_kehrt_zurueck(self):
        from PySide6 import QtCore, QtTest, QtWidgets

        def pruefen(dialog):
            dialog.show()
            dialog.activateWindow()
            QtWidgets.QApplication.processEvents()
            knopf = [b for b in knoepfe(dialog) if b.accessibleName() == "Diktator beenden"][0]
            knopf.setFocus()
            gesehen = {}

            def frage(box):
                gesehen["standard"] = box.defaultButton().accessibleName()
                gesehen["escape"] = box.escapeButton().accessibleName()
                box.escapeButton().click()
                return 0

            with patch.object(QtWidgets.QMessageBox, "exec", frage):
                QtTest.QTest.keyClick(knopf, QtCore.Qt.Key.Key_Space)
                QtWidgets.QApplication.processEvents()
            self.assertEqual(gesehen, {"standard": "Nein", "escape": "Nein"})
            self.assertTrue(dialog.isVisible())
            self.assertIs(dialog.focusWidget(), dialog.bedienelemente["status"])
            return 0

        self.fenster(pruefen)

    def test_alt_kuerzel_der_hauptfunktionen_wechseln_reiter_und_loesen_knoepfe_aus(self):
        from PySide6 import QtCore, QtTest, QtWidgets

        def pruefen(dialog):
            tabs = dialog.bedienelemente["tabs"]
            alt = QtCore.Qt.KeyboardModifier.AltModifier
            erwartet = {QtCore.Qt.Key.Key_M: 0, QtCore.Qt.Key.Key_S: 1,
                        QtCore.Qt.Key.Key_F: 2, QtCore.Qt.Key.Key_T: 3}
            for taste, seite in erwartet.items():
                tabs.setCurrentIndex(4)
                QtWidgets.QApplication.processEvents()
                QtTest.QTest.keyClick(dialog, taste, alt)
                QtWidgets.QApplication.processEvents()
                self.assertEqual(tabs.currentIndex(), seite, taste)
            zaehler = klicks_zaehlen(dialog)
            tabs.setCurrentIndex(0)
            QtWidgets.QApplication.processEvents()
            for taste, name in ((QtCore.Qt.Key.Key_C, "Speichern"),
                                (QtCore.Qt.Key.Key_K, "Diktator beenden"),
                                (QtCore.Qt.Key.Key_H, "Schließen")):
                QtTest.QTest.keyClick(dialog, taste, alt)
                QtTest.QTest.qWait(250)      # Alt-Kürzel drücken den Knopf mit Verzögerung
                self.assertEqual(zaehler[name], 1, name)
            return 0

        self.fenster(pruefen)


class GlobaleTastenTest(unittest.TestCase):
    """Die globale Diktiertaste: Befund aus dem Quelltext, nicht aus einem echten Tastendruck."""

    def test_keine_screenreader_taste_und_kein_ein_tasten_kuerzel(self):
        for datei in ("taste/quelle.py", "taste/quelle_windows.py", "taste/zustand.py"):
            text = (WURZEL / datei).read_text(encoding="utf-8")
            code = re.sub(r'""".*?"""|#.*', "", text, flags=re.S)
            for name in SCREENREADER_TASTEN:
                self.assertNotIn(name, code, f"{datei} belegt {name}")
        zustand = (WURZEL / "taste/zustand.py").read_text(encoding="utf-8")
        self.assertIn("ANDERE", zustand)   # eine fremde Taste dazu sperrt, nie Ein-Tasten-Kürzel


VERBOTENE = {
    "insert": "Einfügen", "einfuegen": "Einfügen", "strg+insert": "Einfügen",
    "capslock": "Feststelltaste", "feststell": "Feststelltaste",
    "kp_5": "Num-Block", "numblock": "Num-Block", "numlock": "Num-Block",
    "a": "einzelne", "7": "einzelne", "umschalt+a": "Großbuchstaben",
    "super": "Windows-Taste", "windows": "Windows-Taste", "leertaste": "Leertaste",
    "tab": "Tab", "strg+tab": "Tab", "enter": "Eingabetaste", "esc": "Esc",
    "strg+v": "belegt", "strg+c": "belegt", "strg": "Umschalttaste",
    "alt+umschalt": "Umschalttaste", "strg+alt": "Umschalttaste",
}


class BelegungTest(unittest.TestCase):
    """Die Diktiertaste: Voreinstellung, Prüfung, Speichern und Laden (ohne Fenster, Temp-Ordner)."""

    def setUp(self):
        ordner = tempfile.TemporaryDirectory(prefix="belegung-")
        self.addCleanup(ordner.cleanup)
        self.datei = Path(ordner.name) / "einstellungen.json"

    def test_voreinstellung_ist_strg_umschalt_und_die_ansage_bleibt_wortgleich(self):
        from steuern import einprozess
        self.assertEqual(einstellungen.STANDARD.diktiertaste, "strg+umschalt")
        standard = tastenbelegung.standard()
        self.assertEqual(standard.kombination, ("strg", "umschalt"))
        self.assertEqual(standard.ansage(), einprozess.BEREIT_ERST)
        self.assertEqual(tastenbelegung.aus_einstellungen(self.datei), standard)

    def test_alle_vorschlaege_sind_gueltig_und_gehen_beidseitig_ueber_neutrale_namen(self):
        for wert, name, beschreibung in tastenbelegung.VORSCHLAEGE:
            belegung, meldung = tastenbelegung.pruefen(wert)
            self.assertIsNotNone(belegung, (wert, meldung))
            self.assertEqual(belegung.wert, wert)
            self.assertTrue(name and beschreibung)
            self.assertTrue(belegung.ansage().startswith("Diktator ist bereit"))
        self.assertEqual(tastenbelegung.VORSCHLAEGE[0][0], "strg+umschalt")

    def test_speichern_und_laden(self):
        for wert in ("strg+alt+d", "f9", "strg_rechts", "strg+umschalt"):
            einstellungen.speichern(einstellungen.Einstellungen(diktiertaste=wert), self.datei)
            self.assertEqual(einstellungen.laden(self.datei).diktiertaste, wert)
            self.assertEqual(json.loads(self.datei.read_text())["diktiertaste"], wert)
            self.assertEqual(tastenbelegung.aus_einstellungen(self.datei).wert, wert)

    def test_andere_einstellungen_bleiben_beim_aendern_der_taste(self):
        einstellungen.speichern(einstellungen.Einstellungen(modell="medium", ton_ausgang="x1"),
                                self.datei)
        einstellungen.speichern(
            einstellungen.replace(einstellungen.laden(self.datei), diktiertaste="f9"), self.datei)
        geladen = einstellungen.laden(self.datei)
        self.assertEqual((geladen.modell, geladen.ton_ausgang, geladen.diktiertaste),
                         ("medium", "x1", "f9"))

    def test_alte_datei_ohne_schluessel_laeuft_mit_der_voreinstellung(self):
        self.datei.write_text(json.dumps({"motor": "lokal", "modell": "small", "stil": "normal",
                                          "lautstaerke": 0.4}), encoding="utf-8")
        self.assertEqual(einstellungen.laden(self.datei).diktiertaste, "strg+umschalt")
        self.assertEqual(tastenbelegung.aus_einstellungen(self.datei), tastenbelegung.standard())

    def test_ungueltige_oder_verbotene_werte_in_der_datei_fallen_auf_die_voreinstellung(self):
        for wert in ("insert", "a", "kp_1", "unsinn+++", "", 5, None, ["f9"], "strg+strg"):
            self.datei.write_text(json.dumps({"diktiertaste": wert}), encoding="utf-8")
            self.assertEqual(einstellungen.laden(self.datei).diktiertaste, "strg+umschalt", wert)
            self.assertEqual(tastenbelegung.aus_einstellungen(self.datei).wert, "strg+umschalt")

    def test_verbotene_belegungen_werden_mit_verstaendlicher_meldung_abgelehnt(self):
        for wert, stichwort in VERBOTENE.items():
            belegung, meldung = tastenbelegung.pruefen(wert)
            self.assertIsNone(belegung, wert)
            self.assertIn(stichwort, meldung, wert)
            self.assertTrue(meldung.endswith("."), meldung)

    def test_keine_belegung_haengt_an_screenreader_tasten(self):
        """Die Übersetzungstabellen kennen weder Einfügen, Feststell-, Num-Block- noch Windows-Tasten."""
        for symbol in (0xFF63, 0xFFE5, 0xFF7F, 0xFF8D, 0xFFB5, 0xFFEB, 0xFF09, 0xFF0D, 0xFF1B):
            self.assertIsNone(tastenbelegung.name_von_keysym(symbol), hex(symbol))
        for vk in (0x2D, 0x14, 0x90, 0x60, 0x65, 0x5B, 0x5C, 0x09, 0x0D, 0x1B):
            self.assertIsNone(tastenbelegung.name_von_vk(vk), hex(vk))

    def test_namen_aus_x11_und_windows_stimmen_ueberein(self):
        paare = [(0xFFE3, 0xA2), (0xFFE4, 0xA3), (0xFFE1, 0xA0), (0xFFE2, 0xA1), (0xFFE9, 0xA4),
                 (0xFFEA, 0xA5), (ord("d"), 0x44), (ord("5"), 0x35), (0xFFC6, 0x78),
                 (0x20, 0x20), (0xFFBE, 0x70)]
        for symbol, vk in paare:
            self.assertEqual(tastenbelegung.name_von_keysym(symbol),
                             tastenbelegung.name_von_vk(vk), (hex(symbol), hex(vk)))


def lauf_mit(belegung_wert, skript):
    """Spielt ein Tastenskript durch die Quelle und die Maschine; gibt die Ereignisse zurück."""
    belegung = tastenbelegung.pruefen(belegung_wert)[0]
    uhr = FesteUhr()
    ausgabe = []
    laufen(AttrappenQuelle(uhr, skript), Tastenmaschine(uhr, kombination=belegung.kombination),
           uhr, ausgabe.append)
    return ausgabe


class BelegungVerhaltenTest(unittest.TestCase):
    """Die Maschine mit anderer Belegung verhält sich wie mit Strg+Umschalt (halten, tippen, sperren)."""

    def test_f9_halten_gibt_start_und_loslassen_stopp(self):
        art = tastenbelegung.pruefen("f9")[0].art_von("f9")
        self.assertEqual(lauf_mit("f9", [(0.0, art, True, 67), (0.5, art, False, 67)]),
                         ["START", "STOPP"])

    def test_zweimal_tippen_schaltet_um(self):
        art = tastenbelegung.pruefen("f9")[0].art_von("f9")
        skript = [(0.0, art, True, 67), (0.05, art, False, 67),
                  (0.2, art, True, 67), (0.25, art, False, 67)]
        self.assertEqual(lauf_mit("f9", skript), ["UMSCHALTEN"])

    def test_strg_alt_d_braucht_alle_drei_und_eine_fremde_taste_sperrt(self):
        b = tastenbelegung.pruefen("strg+alt+d")[0]
        strg, alt, d = b.art_von("strg_l"), b.art_von("alt_l"), b.art_von("d")
        self.assertEqual((strg, alt, d), ("strg", "alt", "d"))
        nur_zwei = [(0.0, strg, True, 37), (0.0, alt, True, 64), (0.6, alt, False, 64),
                    (0.7, strg, False, 37)]
        self.assertEqual(lauf_mit("strg+alt+d", nur_zwei), [])
        alle = [(0.0, strg, True, 37), (0.0, alt, True, 64), (0.0, d, True, 40),
                (0.5, d, False, 40)]
        self.assertEqual(lauf_mit("strg+alt+d", alle), ["START", "STOPP"])
        fremd = alle[:3] + [(0.1, b.art_von("x"), True, 53)]
        self.assertEqual(lauf_mit("strg+alt+d", fremd), [])

    def test_rechte_strg_taste_zaehlt_die_linke_nicht(self):
        b = tastenbelegung.pruefen("strg_rechts")[0]
        self.assertEqual(b.art_von("strg_r"), "strg_rechts")
        self.assertEqual(b.art_von("strg_l"), "andere")
        self.assertEqual(lauf_mit("strg_rechts", [(0.0, "strg_rechts", True, 105),
                                                  (0.5, "strg_rechts", False, 105)]),
                         ["START", "STOPP"])

    def test_voreinstellung_bleibt_unveraendert(self):
        skript = [(0.0, "strg", True, 37), (0.0, "umschalt", True, 50), (0.5, "umschalt", False, 50)]
        self.assertEqual(lauf_mit("strg+umschalt", skript), ["START", "STOPP"])
        self.assertEqual(Tastenmaschine(FesteUhr())._kombination, ("strg", "umschalt"))

    def test_windows_hook_nutzt_die_belegung_eingeschleuste_tasten_zaehlen_nicht(self):
        f9 = tastenbelegung.pruefen("f9")[0]
        self.assertEqual(quelle_windows.ereignis_aus_hook(0x100, 0, 0x78, f9), ("f9", True, 0x78))
        self.assertEqual(quelle_windows.ereignis_aus_hook(0x101, 0, 0xA2, f9), ("andere", False, 0xA2))
        self.assertIsNone(quelle_windows.ereignis_aus_hook(0x100, 0x10, 0x78, f9))
        # ohne Belegung wie bisher
        self.assertEqual(quelle_windows.ereignis_aus_hook(0x100, 0, 0xA2), ("strg", True, 0xA2))

    def test_abgleich_laeuft_fuer_jede_taste_der_kombination(self):
        aufrufe = []

        class Abgleich:
            def frist(self, frist):
                return frist

            def takt(self):
                pass

            def vor_start(self):
                aufrufe.append(1)

        wege = iter([("f9", True, 67), ("andere", True, 30)])
        hilfs = quelle.AbgleichQuelle(lambda frist: next(wege), Abgleich())
        hilfs.ereignis()
        hilfs.ereignis()
        self.assertEqual(len(aufrufe), 1)


class FensterTasteTest(FensterBasis):
    """Reiter Taste: Auswahlliste und Aufnahme, nur mit der Tastatur (offscreen, nichts Echtes)."""

    def reiter(self, dialog):
        from PySide6 import QtWidgets
        tabs = dialog.bedienelemente["tabs"]
        tabs.setCurrentIndex([tabs.tabText(i).replace("&", "") for i in range(tabs.count())].index("Taste (x)"))
        QtWidgets.QApplication.processEvents()
        feld, knopf = dialog.seiten_elemente["Taste"]
        return feld, knopf

    def test_liste_und_knopf_haben_namen_beschreibung_und_stehen_in_der_tab_reihenfolge(self):
        def pruefen(dialog):
            feld, knopf = self.reiter(dialog)
            for element in (feld, knopf):
                self.assertTrue(element.accessibleName())
                self.assertTrue(element.accessibleDescription())
            self.assertEqual(feld.accessibleName(), "Diktiertaste")
            self.assertEqual(feld.currentData(), "strg+umschalt")
            self.assertEqual([feld.itemData(i) for i in range(feld.count())],
                             list(tastenbelegung.VORSCHLAG_WERTE))
            tabs = dialog.bedienelemente["tabs"]
            self.assertIn("Taste (&x)", [tabs.tabText(i) for i in range(tabs.count())])
            return 0

        self.fenster(pruefen)

    def test_pfeiltasten_waehlen_aus_und_speichern_schreibt_die_taste(self):
        from PySide6 import QtCore, QtTest

        def pruefen(dialog):
            feld, _knopf = self.reiter(dialog)
            feld.setFocus()
            for _ in range(3):
                QtTest.QTest.keyClick(feld, QtCore.Qt.Key.Key_Down)
            self.assertEqual(feld.currentData(), "f9")
            dialog.bedienelemente["speichern"].click()
            self.assertEqual(einstellungen.laden(self.datei).diktiertaste, "f9")
            self.assertIn("Neustart", dialog.bedienelemente["status"].toPlainText())
            return 0

        self.fenster(pruefen)

    def test_gespeicherte_eigene_belegung_steht_in_der_liste(self):
        einstellungen.speichern(einstellungen.Einstellungen(diktiertaste="strg+alt+k"), self.datei)

        def pruefen(dialog):
            feld, _knopf = self.reiter(dialog)
            self.assertEqual(feld.currentData(), "strg+alt+k")
            self.assertIn("Strg+Alt+K", feld.currentText())
            return 0

        self.fenster(pruefen)

    def aufnehmen(self, dialog, tasten):
        """Startet die Aufnahme mit Eingabetaste auf dem Knopf und spielt `tasten` ein."""
        from PySide6 import QtCore, QtTest, QtWidgets
        feld, knopf = self.reiter(dialog)
        knopf.setFocus()
        QtTest.QTest.keyClick(knopf, QtCore.Qt.Key.Key_Return)
        QtWidgets.QApplication.processEvents()
        self.assertTrue(knopf.property("tastenAufnahme"))
        for taste, modifikator in tasten:
            QtTest.QTest.keyClick(knopf, taste, modifikator)
        QtWidgets.QApplication.processEvents()
        return feld, knopf, dialog.bedienelemente["status"].toPlainText()

    def test_aufnahme_uebernimmt_strg_alt_d_und_sagt_das_ergebnis_an(self):
        from PySide6 import QtCore

        def pruefen(dialog):
            mods = QtCore.Qt.KeyboardModifier
            feld, knopf, status = self.aufnehmen(
                dialog, [(QtCore.Qt.Key.Key_D, mods.ControlModifier | mods.AltModifier)])
            self.assertEqual(feld.currentData(), "strg+alt+d")
            self.assertIn("Taste aufgenommen: Strg+Alt+D", status)
            self.assertFalse(knopf.property("tastenAufnahme"))
            self.assertIs(dialog.focusWidget(), dialog.bedienelemente["status"])
            return 0

        self.fenster(pruefen)

    def test_aufnahme_nur_modifikatoren_strg_umschalt_und_funktionstaste(self):
        from PySide6 import QtCore, QtTest

        def pruefen(dialog):
            K, M = QtCore.Qt.Key, QtCore.Qt.KeyboardModifier
            feld, knopf, _ = self.aufnehmen(dialog, [(K.Key_F8, M.NoModifier)])
            self.assertEqual(feld.currentData(), "f8")
            knopf.setFocus()
            QtTest.QTest.keyClick(knopf, K.Key_Return)
            QtTest.QTest.keyPress(knopf, K.Key_Control)
            QtTest.QTest.keyPress(knopf, K.Key_Shift, M.ControlModifier)
            QtTest.QTest.keyRelease(knopf, K.Key_Shift, M.ControlModifier)
            QtTest.QTest.keyRelease(knopf, K.Key_Control)
            self.assertEqual(feld.currentData(), "strg+umschalt")
            return 0

        self.fenster(pruefen)

    def test_aufnahme_erkennt_rechte_strg_taste_an_den_systemcodes(self):
        from PySide6 import QtCore, QtGui, QtTest, QtWidgets

        def pruefen(dialog):
            feld, knopf = self.reiter(dialog)
            knopf.setFocus()
            QtTest.QTest.keyClick(knopf, QtCore.Qt.Key.Key_Return)
            K, T = QtCore.Qt.Key, QtCore.QEvent.Type
            for typ in (T.KeyPress, T.KeyRelease):
                QtWidgets.QApplication.sendEvent(knopf, QtGui.QKeyEvent(
                    typ, K.Key_Control, QtCore.Qt.KeyboardModifier.ControlModifier,
                    105, 0xFFE4, 0))
            self.assertEqual(feld.currentData(), "strg_rechts")
            return 0

        self.fenster(pruefen)

    def test_aufnahme_lehnt_verbotene_tasten_mit_meldung_ab_und_behaelt_die_wahl(self):
        from PySide6 import QtCore
        K, M = QtCore.Qt.Key, QtCore.Qt.KeyboardModifier
        faelle = [((K.Key_D, M.NoModifier), "einzelne"), ((K.Key_Insert, M.NoModifier), "Einfügen"),
                  ((K.Key_CapsLock, M.NoModifier), "Feststelltaste"),
                  ((K.Key_5, M.KeypadModifier), "Num-Block"),
                  ((K.Key_Meta, M.NoModifier), "Windows-Taste"),
                  ((K.Key_Space, M.NoModifier), "Leertaste"), ((K.Key_Tab, M.NoModifier), "Tab"),
                  ((K.Key_Return, M.NoModifier), "Eingabetaste"),
                  ((K.Key_Comma, M.NoModifier), "Satzzeichen"),
                  ((K.Key_V, M.ControlModifier), "belegt")]

        def pruefen(dialog):
            for eingabe, stichwort in faelle:
                feld, knopf, status = self.aufnehmen(dialog, [eingabe])
                self.assertEqual(feld.currentData(), "strg+umschalt", stichwort)
                self.assertIn("Diese Taste geht nicht", status, stichwort)
                self.assertIn(stichwort, status)
                self.assertFalse(knopf.property("tastenAufnahme"), stichwort)
            return 0

        self.fenster(pruefen)

    def test_escape_bricht_ab_ohne_falle_und_tab_geht_danach_weiter(self):
        from PySide6 import QtCore, QtWidgets

        def pruefen(dialog):
            K, M = QtCore.Qt.Key, QtCore.Qt.KeyboardModifier
            feld, knopf, status = self.aufnehmen(dialog, [(K.Key_Escape, M.NoModifier)])
            self.assertIn("abgebrochen", status)
            self.assertEqual(feld.currentData(), "strg+umschalt")
            self.assertTrue(dialog.isVisible())               # Escape hat das Fenster nicht geschlossen
            self.assertEqual(knopf.text(), "Taste &jetzt aufnehmen")
            knopf.setFocus()
            dialog.focusNextChild()
            QtWidgets.QApplication.processEvents()
            self.assertIsNot(dialog.focusWidget(), knopf)
            return 0

        self.fenster(pruefen)

    def test_fokuswechsel_und_zeitablauf_beenden_die_aufnahme(self):
        from PySide6 import QtCore, QtTest, QtWidgets

        def pruefen(dialog):
            feld, knopf = self.reiter(dialog)
            knopf.setFocus()
            QtTest.QTest.keyClick(knopf, QtCore.Qt.Key.Key_Return)
            self.assertTrue(knopf.property("tastenAufnahme"))
            feld.setFocus()
            QtWidgets.QApplication.processEvents()
            self.assertFalse(knopf.property("tastenAufnahme"))
            zeit = [z for z in dialog.findChildren(QtCore.QTimer) if z.isSingleShot()
                    and z.interval() == 15000]
            self.assertEqual(len(zeit), 1)
            knopf.setFocus()
            QtTest.QTest.keyClick(knopf, QtCore.Qt.Key.Key_Return)
            self.assertTrue(zeit[0].isActive())
            zeit[0].timeout.emit()
            self.assertFalse(knopf.property("tastenAufnahme"))
            self.assertIn("keine Taste", dialog.bedienelemente["status"].toPlainText())
            return 0

        self.fenster(pruefen)


class QuelltextTest(unittest.TestCase):
    def test_die_quellen_halten_sich_an_die_neutralen_namen(self):
        for datei in ("taste/quelle.py", "taste/quelle_windows.py"):
            text = (WURZEL / datei).read_text(encoding="utf-8")
            self.assertIn("tastenbelegung", text, datei)


if __name__ == "__main__":
    unittest.main()
