"""Bauskript im Trockenlauf (ohne Windows, ohne Netz) und Selbstprüfung des Pakets."""

from tests import stille  # noqa: F401

import importlib.machinery
import importlib.util
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as XML

from kern import paketpruefung, trockenlauf
from tests.test_paketpruefung import NAME, modell_anlegen

WURZEL = Path(__file__).resolve().parents[1]
WERKZEUG = WURZEL / "tools" / "windows_bau.py"
Spezifikation = importlib.util.spec_from_file_location("windows_bau_test", WERKZEUG)
bau = importlib.util.module_from_spec(Spezifikation)
Spezifikation.loader.exec_module(bau)
WIX = "{http://wixtoolset.org/schemas/v4/wxs}"


def paket_anlegen(wurzel):
    """Ein kleines Attrappenpaket mit Programm, Modell, Lizenzen und Unterordnern."""
    wurzel = Path(wurzel) / "Diktator"
    (wurzel / "_internal" / "sub ordner").mkdir(parents=True)
    (wurzel / "Diktator.exe").write_bytes(b"MZ")
    (wurzel / "_internal" / "a.dll").write_bytes(b"1")
    (wurzel / "_internal" / "sub ordner" / "b&c.txt").write_bytes(b"2")
    modell_anlegen(wurzel / "modelle")
    for name in ("LICENSE", "DRITTLIZENZEN.md"):
        (wurzel / name).write_text("x", encoding="utf-8")
    return wurzel


class TrockenlaufTest(unittest.TestCase):
    def test_alle_dateien_und_abhaengigkeiten_sind_benannt(self):
        self.assertEqual(bau.trockenlauf(), [])

    def test_module_der_windows_teile_sind_in_der_liste(self):
        namen = bau.modul_namen()
        for erwartet in ("kern.paketpruefung", "kern.paketstart", "kern.trockenlauf",
                         "kern.startschritte", "steuern.einprozess", "taste.quelle_windows",
                         "ton.wiedergabe_windows", "einfuegen.windows", "plattform.dpapi",
                         "einstellungsmenue"):
            self.assertIn(erwartet, namen)

    def test_spec_nutzt_das_bauskript_und_ist_fensterlos(self):
        spec = (WURZEL / "diktator.spec").read_text(encoding="utf-8")
        self.assertIn("windows_bau.modul_namen()", spec)
        self.assertIn("console=False", spec)
        self.assertIn("COLLECT(", spec)             # onedir
        compile(spec, "diktator.spec", "exec")      # Syntax stimmt

    def test_fehlende_abhaengigkeit_wird_gemeldet(self):
        with patch.object(bau, "ABHAENGIGKEITEN", ("gibt-es-nicht",)):
            self.assertTrue(any("gibt-es-nicht" in m for m in bau.trockenlauf()))

    def test_fehlendes_dokument_wird_gemeldet(self):
        with patch.object(bau, "dokument_pfad", return_value=None):
            self.assertTrue(any("Dokument fehlt" in m for m in bau.trockenlauf()))

    def test_workflow_hat_die_geforderten_bausteine(self):
        text = bau.WORKFLOW.read_text(encoding="utf-8")
        for stichwort in ("workflow_dispatch", "tags:", "windows-latest", "modell-holen",
                          "paket-pruefen", "wix build", "msiexec.exe", "/qn", "--trockenlauf",
                          ".sha256", "Compress-Archive", "1500000000", "--draft"):
            self.assertIn(stichwort, text, stichwort)
        self.assertNotIn("--prerelease=false", text)   # nichts wird von selbst veröffentlicht

    def test_keine_inline_skripte_oder_styles_in_den_neuen_dateien(self):
        for datei in (WURZEL / "kern" / "paketpruefung.py", WERKZEUG):
            self.assertNotIn("style=", datei.read_text(encoding="utf-8").lower().replace(
                "style=quoteattr", ""))


class PaketTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.paket = paket_anlegen(temp.name)

    def test_paket_ist_in_ordnung(self):
        maengel, groesse = bau.paket_pruefen(self.paket)
        self.assertEqual(maengel, [])
        self.assertGreater(groesse, 0)

    def test_fehlendes_programm_modell_und_lizenz(self):
        (self.paket / "Diktator.exe").unlink()
        (self.paket / "LICENSE").unlink()
        (self.paket / "modelle" / NAME / "model.bin").unlink()
        maengel, _ = bau.paket_pruefen(self.paket)
        text = " ".join(maengel)
        self.assertIn("Diktator.exe fehlt", text)
        self.assertIn("LICENSE fehlt", text)
        self.assertIn("Modell", text)

    def test_zu_grosses_paket_bricht_ab(self):
        with patch.object(bau, "FEHLER_GRENZE", 3):
            maengel, _ = bau.paket_pruefen(self.paket)
        self.assertTrue(any("zu groß" in m for m in maengel))

    def test_warnung_ab_eineinhalb_gigabyte(self):
        self.assertEqual(bau.WARN_GRENZE, 1_500_000_000)
        self.assertLess(bau.WARN_GRENZE, bau.FEHLER_GRENZE)

    def test_summen_schreiben_gegen_feste_revision(self):
        with tempfile.TemporaryDirectory() as ordner:
            modell = Path(ordner) / NAME
            modell.mkdir()
            soll = {}
            for name, daten in {"config.json": b"{}", "model.bin": b"abc"}.items():
                (modell / name).write_bytes(daten)
                soll[name] = (len(daten), hashlib.sha256(daten).hexdigest())
            with patch.object(paketpruefung, "MODELL_DATEIEN", soll):
                bau.summen_schreiben(ordner)
                text = (Path(ordner) / paketpruefung.PRUEFSUMMEN_NAME).read_text(encoding="utf-8")
                self.assertIn(paketpruefung.MODELL_REVISION, text)
                paketpruefung.pruefen(basis=ordner)
                (modell / "model.bin").write_bytes(b"abd")          # gleiche Größe, andere Summe
                with self.assertRaises(paketpruefung.PaketFehler):
                    bau.summen_schreiben(ordner)


class WixTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.paket = paket_anlegen(temp.name)
        self.text = bau.wxs_erzeugen(self.paket, "9.8.7")
        self.baum = XML.fromstring(self.text)

    def test_ist_gueltiges_xml_pro_benutzer_mit_version(self):
        paket = self.baum.find(f"{WIX}Package")
        self.assertEqual(paket.get("Scope"), "perUser")
        self.assertEqual(paket.get("Version"), "9.8.7")
        self.assertEqual(paket.get("UpgradeCode"), bau.UPGRADE_CODE)

    def test_startmenue_und_optionale_desktopsymbole(self):
        namen = [s.get("Name") for s in self.baum.iter(f"{WIX}Shortcut")]
        for erwartet in ("Diktator", "Diktator aus", "Diktator Einstellungen"):
            self.assertIn(erwartet, namen)
        merkmale = {f.get("Id"): f.get("Level") for f in self.baum.iter(f"{WIX}Feature")}
        self.assertEqual(merkmale["Programm"], "1")
        self.assertEqual(merkmale["Desktopsymbole"], "2")     # nicht standardmäßig

    def test_kein_autostart_und_keine_eingabedialoge(self):
        for verboten in ("CurrentVersion\\Run", "WixUI", "<Dialog", "<UI"):
            self.assertNotIn(verboten, self.text)

    def test_jede_datei_ist_eine_komponente_mit_eindeutiger_kennung(self):
        dateien = [f.get("Source") for f in self.baum.iter(f"{WIX}File")]
        self.assertEqual(len(dateien), 8)
        kennungen = [k.get("Id") for k in self.baum.iter()
                     if k.get("Id") and k.tag != f"{WIX}ComponentRef"]
        self.assertEqual(len(kennungen), len(set(kennungen)))
        referenzen = {r.get("Id") for r in self.baum.iter(f"{WIX}ComponentRef")}
        komponenten = {c.get("Id") for c in self.baum.iter(f"{WIX}Component")}
        self.assertEqual(referenzen, komponenten)

    def test_sonderzeichen_im_dateinamen_sind_maskiert(self):
        self.assertIn("b&amp;c.txt", self.text)

    def test_ansage_nach_der_installation_nur_mit_oberflaeche(self):
        aktion = self.baum.find(f".//{WIX}CustomAction[@Id='Ansage']")
        self.assertEqual(aktion.get("ExeCommand"), "installiert")
        self.assertEqual(aktion.get("Return"), "ignore")
        bedingung = self.baum.find(f".//{WIX}Custom").get("Condition")
        self.assertIn("UILevel > 2", bedingung)            # bei msiexec /qn bleibt es still
        self.assertIn("NOT REMOVE", bedingung)


class SelbstpruefungTest(unittest.TestCase):
    def test_trockenlauf_des_programms_ok_und_fehler(self):
        with tempfile.TemporaryDirectory() as ordner:
            paket = paket_anlegen(ordner)
            ausgabe = Path(ordner) / "tl.txt"
            self.assertEqual(trockenlauf.ausfuehren(ausgabe, modelle=paket / "modelle"), 0)
            text = ausgabe.read_text(encoding="utf-8")
            self.assertIn("Trockenlauf bestanden", text)
            self.assertIn("Diktator Version", text)
            (paket / "modelle" / NAME / "model.bin").unlink()
            self.assertEqual(trockenlauf.ausfuehren(ausgabe, modelle=paket / "modelle"), 1)
            self.assertIn("Bitte Diktator neu installieren", ausgabe.read_text(encoding="utf-8"))

    def test_version_und_installiert_ueber_den_einstieg(self):
        spez = importlib.util.spec_from_file_location("diktator_pyw_test", WURZEL / "diktator.pyw",
                                                      loader=importlib.machinery.SourceFileLoader(
                                                          "diktator_pyw_test", str(WURZEL / "diktator.pyw")))
        modul = importlib.util.module_from_spec(spez)
        spez.loader.exec_module(modul)
        with tempfile.TemporaryDirectory() as ordner:
            datei = Path(ordner) / "v.txt"
            self.assertEqual(modul._hilfsbefehl(["--version", "--ausgabe", str(datei)]), 0)
            from steuern import VERSION
            self.assertIn(VERSION, datei.read_text(encoding="utf-8"))
        gesagt = []
        with patch("plattform.ansage.sprechen", gesagt.append):
            self.assertEqual(modul._hilfsbefehl(["installiert"]), 0)
        self.assertIn("Startmenü", gesagt[0])
        self.assertIn("Diktator", gesagt[0])

    def test_ladefehler_wird_angesagt_statt_still_zu_scheitern(self):
        lader = importlib.machinery.SourceFileLoader("diktator_pyw_test2", str(WURZEL / "diktator.pyw"))
        spez = importlib.util.spec_from_loader("diktator_pyw_test2", lader)
        modul = importlib.util.module_from_spec(spez)
        lader.exec_module(modul)
        gesagt = []
        with patch.dict("sys.modules", {"kern.befehl": None}), \
                patch("plattform.ansage.sprechen", gesagt.append), \
                patch.object(modul.sys, "argv", ["Diktator.exe"]):
            self.assertEqual(modul.haupt(), 1)
        self.assertEqual(gesagt, ["Diktator lässt sich nicht starten. Bitte Diktator neu installieren."])


if __name__ == "__main__":
    unittest.main()
