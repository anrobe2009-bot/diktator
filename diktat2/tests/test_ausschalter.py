"""Schutztests für das Ausschalten: Stopp-Logik, Starter „Diktator aus“, Knopf im Fenster.

Nur eigene Attrappen und Wegwerf-Ordner; Aufruf ausschließlich über tools/tests_still.sh.
"""

from tests import stille  # noqa: F401

import contextlib
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import tests.test_start_stopp as basis_modul

aktiv = basis_modul.aktiv

logger = logging.getLogger(__name__)
WURZEL = Path(__file__).resolve().parents[1]
STARTER = WURZEL / "starter" / "Diktator aus.desktop"
MENUE = WURZEL / "einstellungsmenue.py"
KOENNTE_WEITER_DOPPELT = set()   # 0.5.2: alle früheren Doppelungen (e, i, l, p, s, t, v) sind behoben

# Ein Player-Ersatz schreibt, was er auf der Standardeingabe bekommt, in eine Datei.
PLAYER = '''#!/bin/sh
printf '%s\\n' "$@" > "$PLAYER_AUSGABE.args"
cat > "$PLAYER_AUSGABE.tmp"
mv "$PLAYER_AUSGABE.tmp" "$PLAYER_AUSGABE"
'''


def exec_zerlegen(wert):
    """Exec-Wert nach der Desktop-Spezifikation: erst String-Escapes, dann Anführungszeichen."""
    zeichen = {"s": " ", "n": "\n", "r": "\r", "t": "\t", "\\": "\\"}
    roh, stelle = [], 0
    while stelle < len(wert):
        if wert[stelle] == "\\":
            stelle += 1
            roh.append(zeichen[wert[stelle]])
        else:
            roh.append(wert[stelle])
        stelle += 1
    roh, args, aktuell, innen, stelle = "".join(roh), [], None, False, 0
    while stelle < len(roh):
        z = roh[stelle]
        if innen:
            if z == "\\":
                stelle += 1
                aktuell += roh[stelle]
            elif z == '"':
                innen = False
            else:
                aktuell += z
        elif z == '"':
            innen = True
            aktuell = aktuell or ""
        elif z == " ":
            if aktuell is not None:
                args.append(aktuell)
                aktuell = None
        else:
            aktuell = (aktuell or "") + z
        stelle += 1
    if aktuell is not None:
        args.append(aktuell)
    return args


def wav_frequenz(daten):
    """Grundfrequenz aus den Nulldurchgängen eines 16-Bit-Mono-WAV (Kopf 44 Byte)."""
    import struct
    rate = struct.unpack("<I", daten[24:28])[0]
    proben = struct.unpack(f"<{(len(daten) - 44) // 2}h", daten[44:44 + (len(daten) - 44) // 2 * 2])
    aktiv_ = [i for i, p in enumerate(proben) if abs(p) > 200]
    erste, letzte = aktiv_[0], aktiv_[-1]
    wechsel = sum(1 for i in range(erste + 1, letzte)
                  if proben[i - 1] < 0 <= proben[i])
    return wechsel * rate / (letzte - erste), (letzte - erste) / rate


class StoppTest(basis_modul.StartStoppTest):
    """Erbt die Attrappen-Kette von StartStoppTest; die geerbten Tests laufen hier nicht mit."""

    def setUp(self):
        super().setUp()
        self.player_ordner = self.wurzel / "player"
        self.player_ordner.mkdir()
        self.ausgabe = self.wurzel / "endton.wav"
        for name in ("pw-play", "paplay"):
            datei = self.player_ordner / name
            datei.write_text(PLAYER, encoding="utf-8")
            datei.chmod(0o755)
        self.umgebung.update(DIKTATOR_TEST_PFAD=f"{self.player_ordner}:/usr/bin:/bin",
                             PLAYER_AUSGABE=str(self.ausgabe), HOME=str(self.wurzel))

    def warte_datei(self, datei):
        frist = time.monotonic() + 5
        while time.monotonic() < frist and not datei.exists():
            time.sleep(0.02)
        return datei.exists()

    def test_stopp_beendet_alle_kettenprozesse_und_meldet_exit_null(self):
        self.umgebung["ATTRAPPE_ENKEL"] = "1"
        gruppe = self.starten()
        self.warte(lambda: len(self.aktive_attrappen()) >= 2)
        prozesse = set(self.aktive_attrappen())
        self.assertGreaterEqual(len(prozesse), 2)
        ergebnis = self.lauf("diktator_stop.sh")
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertIn("Diktator beendet", ergebnis.stderr)
        self.assertTrue(all(not aktiv(pid) for pid in prozesse))
        self.assertFalse(aktiv(gruppe))
        self.assertFalse((self.laufzeit / "kette.pid").exists())

    def test_endton_ist_der_bestehende_784_hertz_ton_ueber_den_player(self):
        self.starten()
        ergebnis = self.lauf("diktator_stop.sh")
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertTrue(self.warte_datei(self.ausgabe), "Der Player bekam keinen Endton")
        daten = self.ausgabe.read_bytes()
        self.assertEqual(daten[:4], b"RIFF")
        frequenz, dauer = wav_frequenz(daten)
        self.assertAlmostEqual(frequenz, 784.0, delta=15)
        self.assertAlmostEqual(dauer, 0.2, delta=0.03)
        argumente = Path(str(self.ausgabe) + ".args").read_text().split()
        self.assertIn("--channels", argumente)     # Mono, wie in befehl_fuer vorgegeben

    def test_ohne_laufende_kette_kein_endton_aber_exit_null(self):
        ergebnis = self.lauf("diktator_stop.sh")
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertIn("Diktator war nicht gestartet", ergebnis.stderr)
        time.sleep(0.3)
        self.assertFalse(self.ausgabe.exists())

    def test_fehlender_player_stoppt_das_ausschalten_nicht(self):
        self.umgebung["DIKTATOR_TEST_PFAD"] = str(self.wurzel / "leer")
        self.starten()
        ergebnis = self.lauf("diktator_stop.sh")
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertFalse((self.laufzeit / "kette.pid").exists())

    def test_falls_aus_startet_nicht_doppelt(self):
        erste = self.starten()
        ergebnis = self.lauf_mit(["--falls-aus"])
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertIn("Diktator läuft schon", ergebnis.stderr)
        self.assertEqual(self.gruppe(), erste)
        self.assertTrue(aktiv(erste))
        self.assertEqual(set(self.aktive_attrappen().values()), {erste})

    def test_falls_aus_startet_wenn_nichts_laeuft(self):
        ergebnis = self.lauf_mit(["--falls-aus"])
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertIn("Diktator gestartet", ergebnis.stderr)
        self.assertTrue(aktiv(self.gruppe()))

    def test_normaler_start_bei_laufender_kette_sagt_es_und_ersetzt_sie(self):
        erste = self.starten()
        ergebnis = self.lauf()
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertIn("lief schon", ergebnis.stderr)
        self.assertIn("Diktator gestartet", ergebnis.stderr)
        self.assertFalse(aktiv(erste))
        self.warte(lambda: len(set(self.aktive_attrappen().values()) - {erste}) == 1)

    def lauf_mit(self, argumente):
        return subprocess.run(["sh", str(WURZEL.parent / "tools" / "diktator_start.sh"),
                               *argumente], env=self.umgebung, capture_output=True,
                              text=True, timeout=15, check=False)

    # Geerbte Tests gehören zu test_start_stopp und laufen dort.
    for _name in [n for n in dir(basis_modul.StartStoppTest) if n.startswith("test_")]:
        locals()[_name] = None
    del _name


class StarterTest(unittest.TestCase):
    def setUp(self):
        text = STARTER.read_text(encoding="utf-8")
        self.werte = dict(z.split("=", 1) for z in text.splitlines() if "=" in z)
        self.text = text

    def test_datei_ist_gueltig_und_ausfuehrbar(self):
        self.assertEqual(self.werte["Name"], "Diktator aus")
        self.assertEqual(self.werte["Type"], "Application")
        self.assertEqual(self.werte["Terminal"], "false")
        self.assertTrue(os.access(STARTER, os.X_OK))
        pruefer = subprocess.run(["which", "desktop-file-validate"], capture_output=True,
                                 text=True, check=False)
        if pruefer.returncode == 0:
            ergebnis = subprocess.run(["desktop-file-validate", str(STARTER)],
                                      capture_output=True, text=True, check=False)
            self.assertEqual(ergebnis.returncode, 0, ergebnis.stdout + ergebnis.stderr)

    def test_keine_festen_nutzerpfade(self):
        self.assertNotIn("/home/", self.text)
        self.assertNotRegex(self.text, r"/(Users|root|mnt)/")
        self.assertNotIn("robert", self.text.lower())
        self.assertNotIn("Path=", self.text)

    def projekt_attrappe(self, ordner):
        werkzeuge = Path(ordner) / "tools"
        werkzeuge.mkdir(parents=True)
        skript = werkzeuge / "diktator_stop.sh"
        skript.write_text('#!/bin/sh\nprintf "gestoppt\\n" > "$SPUR"\n', encoding="utf-8")
        skript.chmod(0o755)
        return Path(ordner)

    def ausfuehren(self, umgebung, pfad_der_datei):
        args = exec_zerlegen(self.werte["Exec"])
        args = [pfad_der_datei if a == "%k" else a for a in args]
        self.assertNotIn("%", "".join(args))
        return subprocess.run(args, env=umgebung, capture_output=True, text=True,
                              timeout=10, check=False)

    def test_exec_findet_das_projekt_ueber_umgebungsvariable(self):
        with tempfile.TemporaryDirectory(prefix="aus-starter-") as ordner:
            projekt = self.projekt_attrappe(Path(ordner) / "projekt mit Leerzeichen")
            spur = Path(ordner) / "spur"
            umgebung = {**os.environ, "DIKTATOR_HOME": str(projekt), "SPUR": str(spur),
                        "HOME": ordner}
            ergebnis = self.ausfuehren(umgebung, str(Path(ordner) / "kopie.desktop"))
            self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
            self.assertEqual(spur.read_text(), "gestoppt\n")

    def test_exec_findet_das_projekt_relativ_zur_verknuepften_datei(self):
        with tempfile.TemporaryDirectory(prefix="aus-starter-") as ordner:
            projekt = self.projekt_attrappe(Path(ordner) / "p")
            (projekt / "diktat2" / "starter").mkdir(parents=True)
            echt = projekt / "diktat2" / "starter" / STARTER.name
            echt.write_bytes(STARTER.read_bytes())
            verknuepfung = Path(ordner) / "Schreibtisch.desktop"
            verknuepfung.symlink_to(echt)
            spur = Path(ordner) / "spur"
            umgebung = {k: v for k, v in os.environ.items() if k != "DIKTATOR_HOME"}
            umgebung.update(SPUR=str(spur), HOME=ordner)
            ergebnis = self.ausfuehren(umgebung, str(verknuepfung))
            self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
            self.assertTrue(spur.exists())

    def test_exec_findet_das_projekt_unter_home(self):
        with tempfile.TemporaryDirectory(prefix="aus-starter-") as ordner:
            self.projekt_attrappe(Path(ordner) / "projekte" / "diktator")
            spur = Path(ordner) / "spur"
            umgebung = {k: v for k, v in os.environ.items() if k != "DIKTATOR_HOME"}
            umgebung.update(SPUR=str(spur), HOME=ordner)
            ergebnis = self.ausfuehren(umgebung, str(Path(ordner) / "kopie.desktop"))
            self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
            self.assertTrue(spur.exists())

    def test_ohne_projekt_exit_ungleich_null(self):
        with tempfile.TemporaryDirectory(prefix="aus-starter-") as ordner:
            leer = Path(ordner) / "leer"
            leer.mkdir()
            attrappen = Path(ordner) / "bin"
            attrappen.mkdir()
            sprache = attrappen / "spd-say"
            sprache.write_text('#!/bin/sh\nexit 0\n', encoding="utf-8")
            sprache.chmod(0o755)
            umgebung = {k: v for k, v in os.environ.items() if k != "DIKTATOR_HOME"}
            umgebung.update(HOME=str(leer), PATH=f"{attrappen}:{os.environ['PATH']}")
            ergebnis = self.ausfuehren(umgebung, str(leer / "kopie.desktop"))
            self.assertNotEqual(ergebnis.returncode, 0)


class KnopfTest(unittest.TestCase):
    """Das Fenster wird offscreen aufgebaut und vor dem Anzeigen untersucht."""

    def fenster(self, pruefen, **ersatz):
        try:
            from PySide6 import QtWidgets
        except ImportError:
            self.skipTest("PySide6 fehlt")
        sys.path.insert(0, str(WURZEL.parent))
        self.addCleanup(sys.path.remove, str(WURZEL.parent))
        import importlib
        menue = importlib.import_module("diktat2.einstellungsmenue")
        echt = QtWidgets.QApplication

        def anwendung(argumente):
            # Eine QApplication je Prozess: später Aufrufe bekommen die vorhandene.
            return echt.instance() or echt(argumente)

        with contextlib.ExitStack() as stapel:
            stapel.enter_context(patch.dict(os.environ, {"DISPLAY": ":99"}))
            stapel.enter_context(patch.object(QtWidgets.QDialog, "exec", pruefen))
            stapel.enter_context(patch.object(QtWidgets, "QApplication", anwendung))
            for name, wert in ersatz.items():
                stapel.enter_context(patch.object(menue, name, wert))
            self.assertEqual(menue.oeffnen(), 0)
        return menue

    def kuerzel(self, dialog):
        from PySide6 import QtWidgets
        gefunden = []
        for w in (dialog.findChildren(QtWidgets.QLabel)
                  + dialog.findChildren(QtWidgets.QAbstractButton)):
            treffer = re.search(r"&(.)", w.text())
            if treffer:
                gefunden.append((treffer.group(1).lower(), w.text()))
        tabs = dialog.findChild(QtWidgets.QTabWidget)
        for i in range(tabs.count()):
            treffer = re.search(r"&(.)", tabs.tabText(i))
            gefunden.append((treffer.group(1).lower(), "Reiter " + tabs.tabText(i)))
        return gefunden

    def test_knopf_hat_name_beschreibung_und_eigenes_kuerzel(self):
        ergebnis = {}

        def pruefen(dialog):
            from PySide6 import QtWidgets
            knopf = [k for k in dialog.findChildren(QtWidgets.QPushButton)
                     if k.accessibleName() == "Diktator beenden"]
            ergebnis["anzahl"] = len(knopf)
            ergebnis["beschreibung"] = knopf[0].accessibleDescription()
            ergebnis["text"] = knopf[0].text()
            ergebnis["fokus"] = knopf[0].focusPolicy()
            ergebnis["autodefault"] = knopf[0].autoDefault()
            return 0

        self.fenster(pruefen)
        self.assertEqual(ergebnis["anzahl"], 1)
        self.assertIn("Rückfrage", ergebnis["beschreibung"])
        self.assertIn("Nein", ergebnis["beschreibung"])
        self.assertEqual(ergebnis["text"], "Di&ktator beenden")
        from PySide6 import QtCore
        self.assertTrue(ergebnis["fokus"] & QtCore.Qt.FocusPolicy.TabFocus)
        self.assertFalse(ergebnis["autodefault"])

    def test_neues_alt_kuerzel_ist_einmalig_und_keine_neuen_doppelten(self):
        ergebnis = {}

        def pruefen(dialog):
            ergebnis["kuerzel"] = self.kuerzel(dialog)
            return 0

        self.fenster(pruefen)
        buchstaben = [b for b, _ in ergebnis["kuerzel"]]
        self.assertEqual(buchstaben.count("k"), 1, ergebnis["kuerzel"])
        doppelt = {b for b in buchstaben if buchstaben.count(b) > 1}
        # Schutz: seit 0.5.2 gibt es keine doppelten Kürzel mehr.
        self.assertLessEqual(doppelt, KOENNTE_WEITER_DOPPELT, ergebnis["kuerzel"])

    def test_knopf_ist_per_tab_erreichbar_nach_speichern_vor_schliessen(self):
        ergebnis = {}

        def pruefen(dialog):
            from PySide6 import QtWidgets
            kette, start = [], dialog.findChild(QtWidgets.QTabWidget)
            w = start
            for _ in range(80):
                w = w.nextInFocusChain()
                if isinstance(w, QtWidgets.QPushButton):
                    kette.append(w.accessibleName() or w.text().replace("&", ""))
            ergebnis["kette"] = kette
            return 0

        self.fenster(pruefen)
        kette = ergebnis["kette"]
        i = kette.index("Diktator beenden")
        self.assertEqual(kette[i - 1], "Speichern")
        self.assertEqual(kette[i + 1], "Schließen")

    def test_rueckfrage_fokus_auf_nein_und_nein_beendet_nichts(self):
        from PySide6 import QtWidgets
        aufgerufen, fragen = [], {}

        def frage_zeigen(frage):
            fragen["text"] = frage.text()
            fragen["standard"] = frage.defaultButton().text()
            fragen["escape"] = frage.escapeButton().text()
            fragen["knoepfe"] = [b.text() for b in frage.buttons()]
            nein = [b for b in frage.buttons() if b.text() == "&Nein"][0]
            fragen["fokus"] = nein.hasFocus() or frage.defaultButton() is nein
            frage.done(0)
            nein.click()
            return 0

        def pruefen(dialog):
            knopf = [k for k in dialog.findChildren(QtWidgets.QPushButton)
                     if k.accessibleName() == "Diktator beenden"][0]
            with patch.object(QtWidgets.QMessageBox, "exec", frage_zeigen), \
                    patch("subprocess.run", side_effect=aufgerufen.append):
                knopf.click()
            fragen["offen"] = dialog.result()
            fragen["aktiv"] = knopf.isEnabled()
            return 0

        self.fenster(pruefen)
        self.assertEqual(fragen["text"], "Diktator wirklich beenden?")
        self.assertEqual(fragen["standard"], "&Nein")
        self.assertEqual(fragen["escape"], "&Nein")
        self.assertEqual(fragen["knoepfe"], ["&Ja", "&Nein"])
        self.assertTrue(fragen["fokus"])
        self.assertTrue(fragen["aktiv"])
        self.assertEqual(aufgerufen, [])

    def test_ja_ruft_das_stoppskript_und_schliesst_das_fenster(self):
        from PySide6 import QtWidgets
        ergebnis = {}
        with tempfile.TemporaryDirectory(prefix="aus-knopf-") as ordner:
            spur = Path(ordner) / "spur"
            skript = Path(ordner) / "diktator_stop.sh"
            skript.write_text(f'#!/bin/sh\nprintf "gestoppt\\n" > "{spur}"\nexit 0\n',
                              encoding="utf-8")
            skript.chmod(0o755)

            def ja(frage):
                [b for b in frage.buttons() if b.text() == "&Ja"][0].click()
                return 0

            def pruefen(dialog):
                from PySide6 import QtCore
                knopf = [k for k in dialog.findChildren(QtWidgets.QPushButton)
                         if k.accessibleName() == "Diktator beenden"][0]
                with patch.object(QtWidgets.QMessageBox, "exec", ja):
                    knopf.click()
                frist = time.monotonic() + 8
                while time.monotonic() < frist and dialog.result() == 0:
                    QtCore.QCoreApplication.processEvents()
                    time.sleep(0.01)
                ergebnis["ergebnis"] = dialog.result()
                return 0

            self.fenster(pruefen, STOPP_SKRIPT=skript)
            self.assertEqual(spur.read_text(), "gestoppt\n")
        self.assertEqual(ergebnis["ergebnis"], QtWidgets.QDialog.DialogCode.Accepted.value)

    def test_misslungenes_beenden_laesst_fenster_offen(self):
        from PySide6 import QtWidgets
        ergebnis = {}
        with tempfile.TemporaryDirectory(prefix="aus-knopf-") as ordner:
            skript = Path(ordner) / "diktator_stop.sh"
            skript.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            skript.chmod(0o755)

            def ja(frage):
                [b for b in frage.buttons() if b.text() == "&Ja"][0].click()
                return 0

            def pruefen(dialog):
                from PySide6 import QtCore
                knopf = [k for k in dialog.findChildren(QtWidgets.QPushButton)
                         if k.accessibleName() == "Diktator beenden"][0]
                with patch.object(QtWidgets.QMessageBox, "exec", ja):
                    knopf.click()
                frist = time.monotonic() + 8
                while time.monotonic() < frist and not knopf.isEnabled():
                    QtCore.QCoreApplication.processEvents()
                    time.sleep(0.01)
                ergebnis["ergebnis"] = dialog.result()
                ergebnis["aktiv"] = knopf.isEnabled()
                return 0

            self.fenster(pruefen, STOPP_SKRIPT=skript)
        self.assertEqual(ergebnis["ergebnis"], 0)
        self.assertTrue(ergebnis["aktiv"])


class VersionTextTest(unittest.TestCase):
    def test_version_ist_0_6_3_und_im_changelog(self):
        import steuern
        self.assertEqual(steuern.VERSION, "0.6.3")
        zeile = [z for z in (WURZEL / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
                 if z.startswith("- ")][0]
        self.assertIn("0.6.3", zeile)


if __name__ == "__main__":
    unittest.main()
