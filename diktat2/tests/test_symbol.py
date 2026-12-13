"""Desktop-Dateien nur in isolierten Ordnern, ohne Desktop oder Programmstart prüfen."""

from tests import stille  # noqa: F401

import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as XML


logger = logging.getLogger(__name__)
WERKZEUGE = Path(__file__).resolve().parents[2] / "tools"


def desktop_lesen(wert):
    """Die Escape-Ebene eines Desktop-Strings entfernen."""
    zeichen = {"s": " ", "n": "\n", "r": "\r", "t": "\t", "\\": "\\"}
    ergebnis = []
    stelle = 0
    while stelle < len(wert):
        if wert[stelle] == "\\":
            stelle += 1
            ergebnis.append(zeichen[wert[stelle]])
        else:
            ergebnis.append(wert[stelle])
        stelle += 1
    return "".join(ergebnis)


def exec_lesen(wert):
    """Ein doppelt quotiertes Exec-Argument nach der Desktop-Spezifikation lesen."""
    wert = desktop_lesen(wert)
    if not (wert.startswith('"') and wert.endswith('"')):
        raise ValueError("Exec muss ein quotiertes Argument sein")
    innen = wert[1:-1]
    ergebnis = []
    stelle = 0
    while stelle < len(innen):
        zeichen = innen[stelle]
        if zeichen == "\\":
            stelle += 1
            zeichen = innen[stelle]
            if zeichen not in ('"', "\\", "$", "`"):
                raise ValueError("Ungültige Exec-Escape-Sequenz")
        elif zeichen in ('"', "$", "`"):
            raise ValueError("Nicht geschütztes Exec-Zeichen")
        elif zeichen == "%":
            stelle += 1
            if innen[stelle] != "%":
                raise ValueError("Unerwarteter Desktop-Feldcode")
        ergebnis.append(zeichen)
        stelle += 1
    return "".join(ergebnis)


class SymbolTest(unittest.TestCase):
    def setUp(self):
        self.temporaer = tempfile.TemporaryDirectory(prefix="symbol-")
        self.addCleanup(self.temporaer.cleanup)
        self.wurzel = Path(self.temporaer.name)
        # Sonderzeichen dürfen weder Argumente noch Desktop-Feldcodes einschleusen.
        self.projekt = self.wurzel / 'Projekt mit Leerzeichen $ ` " % \\'
        self.werkzeuge = self.projekt / "tools"
        self.werkzeuge.mkdir(parents=True)
        for name in ("symbol_installieren.sh", "diktator.desktop.vorlage", "diktator.svg",
                     "diktator_aus.desktop.vorlage", "diktator_aus.svg"):
            shutil.copy2(WERKZEUGE / name, self.werkzeuge / name)
        self.starter = self.werkzeuge / "diktator_start.sh"
        self.starter.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
        self.starter.chmod(0o755)
        self.stopper = self.werkzeuge / "diktator_stop.sh"
        self.stopper.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
        self.stopper.chmod(0o755)
        self.ziel = self.wurzel / "Ziel mit Leerzeichen"
        self.ziel.mkdir()
        self.datei = self.ziel / "Diktator.desktop"
        self.aus_datei = self.ziel / "Diktator aus.desktop"
        self.attrappen = self.wurzel / "attrappen"
        self.attrappen.mkdir()
        self.gio = self.attrappen / "gio"
        self.gio.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit 0\n', encoding="utf-8")
        self.gio.chmod(0o755)
        self.umgebung = os.environ.copy()
        self.umgebung.update(HOME=str(self.wurzel),
                             PATH=str(self.attrappen) + os.pathsep + os.environ["PATH"])
        self.umgebung.pop("DISPLAY", None)
        self.umgebung.pop("WAYLAND_DISPLAY", None)

    def lauf(self, *argumente):
        try:
            return subprocess.run(
                ["bash", str(self.werkzeuge / "symbol_installieren.sh"), *argumente],
                env=self.umgebung, capture_output=True, text=True, timeout=10,
                check=False)
        except (OSError, subprocess.TimeoutExpired):
            logger.exception("Symbolskript konnte nicht geprüft werden")
            raise

    def test_datei_pfade_und_ausfuehrbarkeit(self):
        ergebnis = self.lauf("--ziel", str(self.ziel))
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        text = self.datei.read_text(encoding="utf-8")
        self.assertNotIn("/PFAD/", text)
        werte = dict(zeile.split("=", 1) for zeile in text.splitlines() if "=" in zeile)
        self.assertEqual(werte["Name"], "Diktator")
        self.assertEqual(werte["Comment"], "Sprache zu Text")
        self.assertEqual(werte["Terminal"], "false")
        self.assertEqual(werte["Type"], "Application")
        self.assertEqual(werte["Categories"], "Utility;")
        # Das Symbol startet nie doppelt: --falls-aus sagt bei laufender Kette „Diktator läuft schon“.
        self.assertTrue(werte["Exec"].endswith('" --falls-aus'), werte["Exec"])
        starter = Path(exec_lesen(werte["Exec"].removesuffix(" --falls-aus")))
        self.assertEqual(starter, self.starter)
        self.assertTrue(starter.is_file())
        symbol = Path(desktop_lesen(werte["Icon"]))
        self.assertEqual(symbol, self.werkzeuge / "diktator.svg")
        self.assertTrue(symbol.is_file())
        self.assertTrue(os.access(self.datei, os.X_OK))
        self.assertEqual(ergebnis.stdout.splitlines()[-1], str(self.datei))
        self.assertIn("metadata::trusted\ntrue", ergebnis.stdout)

    def test_vorhandene_datei_bleibt_unveraendert(self):
        self.assertEqual(self.lauf("--ziel", str(self.ziel)).returncode, 0)
        vorher = self.datei.read_bytes()
        stand = self.datei.stat().st_mtime_ns
        ergebnis = self.lauf("--ziel", str(self.ziel))
        self.assertNotEqual(ergebnis.returncode, 0)
        self.assertIn("--ueberschreiben", ergebnis.stderr)
        self.assertEqual(self.datei.read_bytes(), vorher)
        self.assertEqual(self.datei.stat().st_mtime_ns, stand)
        self.assertEqual(set(self.ziel.iterdir()), {self.datei, self.aus_datei})

    def test_ueberschreiben(self):
        self.datei.write_text("Attrappe", encoding="utf-8")
        ergebnis = self.lauf("--ziel", str(self.ziel), "--ueberschreiben")
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertIn("Name=Diktator", self.datei.read_text(encoding="utf-8"))

    def test_pruefen_schreibt_nichts(self):
        vorher = sorted(self.wurzel.rglob("*"))
        ergebnis = self.lauf("--pruefen", "--ziel", str(self.wurzel / "fehlt"))
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertEqual(sorted(self.wurzel.rglob("*")), vorher)
        self.assertFalse((self.wurzel / "Schreibtisch").exists())
        self.assertEqual(list(self.ziel.iterdir()), [])

    def test_pruefen_fehlende_dateien(self):
        for name in ("diktator.desktop.vorlage", "diktator.svg", "diktator_start.sh",
                     "diktator_aus.desktop.vorlage", "diktator_aus.svg", "diktator_stop.sh"):
            with self.subTest(name=name):
                datei = self.werkzeuge / name
                beiseite = datei.with_suffix(".beiseite")
                datei.rename(beiseite)
                try:
                    self.assertNotEqual(self.lauf("--pruefen").returncode, 0)
                finally:
                    beiseite.rename(datei)
        self.assertEqual(list(self.ziel.iterdir()), [])

    def test_pruefen_starter_nicht_ausfuehrbar(self):
        self.starter.chmod(0o644)
        self.assertNotEqual(self.lauf("--pruefen").returncode, 0)

    def test_fehlender_zielordner_wird_nicht_angelegt(self):
        ziel = self.wurzel / "fehlt"
        self.assertNotEqual(self.lauf("--ziel", str(ziel)).returncode, 0)
        self.assertFalse(ziel.exists())

    def test_standardziel_nur_in_attrappen_home(self):
        ziel = self.wurzel / "Schreibtisch"
        ziel.mkdir()
        ergebnis = self.lauf()
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertTrue((ziel / "Diktator.desktop").is_file())
        self.assertTrue((ziel / "Diktator aus.desktop").is_file())

    def test_gio_fehler_ist_nur_warnung(self):
        self.gio.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        ergebnis = self.lauf("--ziel", str(self.ziel))
        self.assertEqual(ergebnis.returncode, 0)
        self.assertIn("Warnung:", ergebnis.stderr)
        self.assertEqual(ergebnis.stdout.splitlines(), [str(self.aus_datei), str(self.datei)])
        self.assertTrue(self.datei.is_file())

    def test_symbol_und_kontrast(self):
        wurzel = XML.parse(WERKZEUGE / "diktator.svg").getroot()
        self.assertEqual(wurzel.attrib["viewBox"], "0 0 256 256")
        farben = set()
        for element in wurzel.iter():
            self.assertIn(element.tag.rsplit("}", 1)[-1], {"svg", "rect", "path", "circle", "ellipse", "line", "polyline", "polygon"})
            for name, wert in element.attrib.items():
                self.assertFalse(name.lower().startswith("on"))
                self.assertNotIn(name.rsplit("}", 1)[-1], {"href", "style"})
                self.assertNotIn("url(", wert.lower())
                if name in {"fill", "stroke"} and wert != "none":
                    farben.add(wert)
        self.assertEqual(len(farben), 3)

        def helligkeit(farbe):
            kanaele = [int(farbe[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            linear = [k / 12.92 if k <= 0.04045 else ((k + 0.055) / 1.055) ** 2.4
                      for k in kanaele]
            return sum(k * gewicht for k, gewicht in zip(linear, (0.2126, 0.7152, 0.0722)))

        grund = helligkeit("#10264d")
        for farbe in farben - {"#10264d"}:
            self.assertGreaterEqual((helligkeit(farbe) + 0.05) / (grund + 0.05), 4.5)

    def test_vorlage_ohne_autostart(self):
        for name in ("diktator.desktop.vorlage", "diktator_aus.desktop.vorlage"):
            with self.subTest(name=name):
                text = (WERKZEUGE / name).read_text(encoding="utf-8")
                self.assertIn("Terminal=false", text.splitlines())
                for verboten in ("autostart", "x-gnome-autostart", ".config"):
                    self.assertNotIn(verboten, text.lower())

    def test_aus_datei_pfade_und_ausfuehrbarkeit(self):
        ergebnis = self.lauf("--ziel", str(self.ziel))
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        text = self.aus_datei.read_text(encoding="utf-8")
        self.assertNotIn("/PFAD/", text)
        werte = dict(zeile.split("=", 1) for zeile in text.splitlines() if "=" in zeile)
        self.assertEqual(werte["Name"], "Diktator aus")
        self.assertEqual(werte["Terminal"], "false")
        self.assertEqual(werte["Type"], "Application")
        self.assertEqual(Path(exec_lesen(werte["Exec"])), self.stopper)
        self.assertEqual(Path(desktop_lesen(werte["Icon"])), self.werkzeuge / "diktator_aus.svg")
        self.assertTrue(os.access(self.aus_datei, os.X_OK))

    def test_vorhandenes_aus_symbol_verhindert_teilinstallation(self):
        self.aus_datei.write_text("Unverändert", encoding="utf-8")
        ergebnis = self.lauf("--ziel", str(self.ziel))
        self.assertNotEqual(ergebnis.returncode, 0)
        self.assertIn("--ueberschreiben", ergebnis.stderr)
        self.assertEqual(self.aus_datei.read_text(encoding="utf-8"), "Unverändert")
        self.assertFalse(self.datei.exists())
        ergebnis = self.lauf("--ziel", str(self.ziel), "--ueberschreiben")
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertIn("Name=Diktator aus", self.aus_datei.read_text(encoding="utf-8"))

    def test_aus_symbol_form_und_kontrast(self):
        wurzel = XML.parse(WERKZEUGE / "diktator_aus.svg").getroot()
        self.assertEqual(wurzel.attrib["viewBox"], "0 0 256 256")
        for element in wurzel.iter():
            self.assertIn(element.tag.rsplit("}", 1)[-1], {"svg", "rect"})
            for name, wert in element.attrib.items():
                self.assertFalse(name.lower().startswith("on"))
                self.assertNotIn(name.rsplit("}", 1)[-1], {"href", "style"})
                self.assertNotIn("url(", wert.lower())
        rechtecke = list(wurzel)
        self.assertEqual([r.attrib["fill"] for r in rechtecke], ["#ffffff", "#a00000"])
        self.assertEqual(rechtecke[1].attrib["width"], rechtecke[1].attrib["height"])
        rot = ((160 / 255 + 0.055) / 1.055) ** 2.4
        self.assertGreaterEqual(1.05 / (0.2126 * rot + 0.05), 4.5)

    def test_ungueltige_optionen(self):
        for argumente in (("--ziel",), ("--ziel", ""), ("--unbekannt",)):
            with self.subTest(argumente=argumente):
                self.assertNotEqual(self.lauf(*argumente).returncode, 0)
        self.assertEqual(list(self.ziel.iterdir()), [])
