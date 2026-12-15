"""Linux-Paket: Bauskript, .deb, .tar.gz mit Installationsskript, Dateien und Vorgaben (ohne PyInstaller)."""

from tests import stille  # noqa: F401

import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from tests.test_paketpruefung import NAME, modell_anlegen

WURZEL = Path(__file__).resolve().parents[1]
WERKZEUG = WURZEL / "tools" / "linux_bau.py"
Spezifikation = importlib.util.spec_from_file_location("linux_bau_test", WERKZEUG)
bau = importlib.util.module_from_spec(Spezifikation)
Spezifikation.loader.exec_module(bau)
PAKET = WURZEL / "linux_paket"


def paket_anlegen(wurzel):
    """Ein kleines Attrappenpaket: Programm, Bibliotheksordner, Modell, Lizenzen."""
    wurzel = Path(wurzel) / "Diktator"
    (wurzel / "_internal").mkdir(parents=True)
    programm = wurzel / "Diktator"
    programm.write_bytes(b"\x7fELF")
    programm.chmod(0o755)
    (wurzel / "_internal" / "a.so").write_bytes(b"1")
    modell_anlegen(wurzel / "modelle")
    for name in ("LICENSE", "DRITTLIZENZEN.md"):
        (wurzel / name).write_text("x", encoding="utf-8")
    return wurzel


class VorgabenTest(unittest.TestCase):
    def test_trockenlauf_ist_vollstaendig(self):
        self.assertEqual(bau.trockenlauf(), [])

    def test_spec_nutzt_das_bauskript_und_ist_onedir(self):
        spec = (WURZEL / "diktator-linux.spec").read_text(encoding="utf-8")
        self.assertIn("linux_bau.modul_namen()", spec)
        self.assertIn("COLLECT(", spec)
        compile(spec, "diktator-linux.spec", "exec")

    def test_kein_sounddevice_im_linux_paket(self):
        self.assertNotIn("sounddevice", bau.SAMMELN)
        self.assertIn("sounddevice", bau.AUSSCHLUSS)
        self.assertNotIn("sounddevice",
                         (WURZEL / "requirements-linux.txt").read_text(encoding="utf-8"))

    def test_fehlende_paketdatei_wird_gemeldet(self):
        with patch.object(bau, "ANWENDUNGEN", ("gibt-es-nicht.desktop",)):
            self.assertTrue(any("gibt-es-nicht" in m for m in bau.trockenlauf()))

    def test_abhaengigkeiten_sind_belegt_und_ohne_autostart(self):
        text = ", ".join(bau.DEB_ABHAENGIGKEITEN)
        for noetig in ("xclip", "xdotool", "pipewire-bin | pulseaudio-utils", "libxcb-cursor0"):
            self.assertIn(noetig, text)
        self.assertNotIn("python", text)       # selbstenthaltend: kein Systempython nötig

    def test_kontrolldatei(self):
        text = bau.kontrolldatei("1.2.3", 42)
        self.assertIn("Package: diktator\nVersion: 1.2.3\n", text)
        self.assertIn("Architecture: amd64", text)
        self.assertIn("Installed-Size: 42", text)
        for zeile in text.splitlines():
            if zeile.startswith(" "):
                self.assertTrue(zeile.strip() == "." or zeile.strip())
        self.assertNotIn("/home/", text)

    def test_startskript(self):
        text = bau.startskript("/opt/diktator", "aus")
        self.assertIn('ziel="/opt/diktator"', text)
        self.assertIn('exec "$ziel/Diktator" aus "$@"', text)
        self.assertIn('--version | --trockenlauf) exec "$ziel/Diktator" "$@"', text)
        self.assertNotIn("@ZIEL@", text)
        self.assertNotIn("@BEFEHL@", text)
        self.assertTrue(text.startswith("#!/bin/sh\n"))

    def test_keine_inline_styles_in_den_neuen_dateien(self):
        self.assertNotIn("style=", WERKZEUG.read_text(encoding="utf-8").lower())


class PaketPruefenTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.paket = paket_anlegen(temp.name)

    def test_paket_ist_in_ordnung(self):
        maengel, groesse = bau.paket_pruefen(self.paket)
        self.assertEqual(maengel, [])
        self.assertGreater(groesse, 0)

    def test_fehlendes_programm_modell_und_lizenz(self):
        (self.paket / "Diktator").unlink()
        (self.paket / "LICENSE").unlink()
        (self.paket / "modelle" / NAME / "model.bin").unlink()
        text = " ".join(bau.paket_pruefen(self.paket)[0])
        self.assertIn("Diktator fehlt", text)
        self.assertIn("LICENSE fehlt", text)
        self.assertIn("Modell", text)

    def test_nicht_ausfuehrbares_programm(self):
        (self.paket / "Diktator").chmod(0o644)
        self.assertTrue(any("nicht ausführbar" in m for m in bau.paket_pruefen(self.paket)[0]))

    def test_feste_pfade_werden_gefunden_und_das_modell_ausgenommen(self):
        (self.paket / "_internal" / "b.txt").write_bytes(b"x /home/" + b"robert/y")
        (self.paket / "modelle" / NAME / "model.bin").write_bytes(b"/home/" + b"robert")
        treffer = bau.feste_pfade_suchen(self.paket)
        self.assertEqual([t[0] for t in treffer], ["_internal/b.txt"])

    def test_modell_kopieren_prueft_die_feste_revision(self):
        with tempfile.TemporaryDirectory() as ordner:
            quelle = Path(ordner) / "q"
            quelle.mkdir()
            soll = {}
            for name, daten in {"config.json": b"{}", "model.bin": b"abc"}.items():
                (quelle / name).write_bytes(daten)
                soll[name] = (len(daten), hashlib.sha256(daten).hexdigest())
            from kern import paketpruefung
            with patch.object(paketpruefung, "MODELL_DATEIEN", soll):
                bau.modell_kopieren(quelle, Path(ordner) / "z")
                paketpruefung.pruefen(basis=Path(ordner) / "z")
                (quelle / "model.bin").write_bytes(b"abd")
                with self.assertRaises(paketpruefung.PaketFehler):
                    bau.modell_kopieren(quelle, Path(ordner) / "z2")


class DebTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.paket = paket_anlegen(self.temp)

    def test_baum_hat_alle_dateien_und_rechte(self):
        wurzel = self.temp / "w"
        bau.deb_baum(self.paket, wurzel, "9.9.9")
        for pfad in ("opt/diktator/Diktator", "opt/diktator/modelle/PRUEFSUMMEN.txt",
                     "usr/bin/diktator", "usr/bin/diktator-aus", "usr/bin/diktator-einstellungen",
                     "usr/share/applications/diktator.desktop",
                     "usr/share/applications/diktator-aus.desktop",
                     "usr/share/applications/diktator-einstellungen.desktop",
                     "usr/share/icons/hicolor/scalable/apps/diktator.svg",
                     "usr/share/doc/diktator/copyright", "usr/share/doc/diktator/changelog.gz",
                     "DEBIAN/control", "DEBIAN/md5sums", "DEBIAN/prerm", "DEBIAN/postrm"):
            self.assertTrue((wurzel / pfad).is_file(), pfad)
        self.assertTrue(os.access(wurzel / "usr/bin/diktator", os.X_OK))
        self.assertTrue(os.access(wurzel / "opt/diktator/Diktator", os.X_OK))
        self.assertFalse(os.access(wurzel / "usr/share/applications/diktator.desktop", os.X_OK))
        self.assertIn("Version: 9.9.9", (wurzel / "DEBIAN/control").read_text(encoding="utf-8"))

    def test_kein_autostart_und_keine_nutzerdateien(self):
        wurzel = self.temp / "w"
        bau.deb_baum(self.paket, wurzel)
        alle = [p.relative_to(wurzel).as_posix() for p in wurzel.rglob("*")]
        self.assertFalse([p for p in alle if "autostart" in p.lower()])
        self.assertFalse([p for p in alle if p.startswith(("home", "etc/xdg"))])

    def test_md5sums_stimmen(self):
        wurzel = self.temp / "w"
        bau.deb_baum(self.paket, wurzel)
        zeilen = (wurzel / "DEBIAN/md5sums").read_text(encoding="utf-8").splitlines()
        self.assertGreater(len(zeilen), 10)
        for zeile in zeilen:
            summe, pfad = zeile.split("  ", 1)
            self.assertEqual(hashlib.md5((wurzel / pfad).read_bytes()).hexdigest(), summe)

    @unittest.skipUnless(shutil.which("dpkg-deb"), "dpkg-deb fehlt")
    def test_echtes_deb_wird_gebaut_und_geprueft(self):
        deb = bau.deb_bauen(self.paket, self.temp / "t.deb", "0.0.1", arbeit=self.temp)
        self.assertEqual(bau.deb_pruefen(deb), [])
        kopf = subprocess.run(["dpkg-deb", "-f", str(deb)], capture_output=True, text=True,
                              check=True).stdout
        self.assertIn("Package: diktator", kopf)
        inhalt = subprocess.run(["dpkg-deb", "-c", str(deb)], capture_output=True, text=True,
                                check=True).stdout
        self.assertIn("root/root", inhalt)
        self.assertNotIn("robert", inhalt)

    @unittest.skipUnless(shutil.which("dpkg-deb"), "dpkg-deb fehlt")
    def test_deb_pruefen_meldet_fehlende_datei(self):
        shutil.rmtree(self.paket / "modelle")
        modell_anlegen(self.paket / "modelle")
        deb = bau.deb_bauen(self.paket, self.temp / "t.deb", arbeit=self.temp)
        self.assertEqual(bau.deb_pruefen(deb), [])        # Attrappenmodell hat model.bin
        (self.paket / "modelle" / NAME / "model.bin").unlink()
        deb = bau.deb_bauen(self.paket, self.temp / "u.deb", arbeit=self.temp)
        self.assertTrue(any("model.bin" in m for m in bau.deb_pruefen(deb)))


def werkzeugordner(ziel):
    """Ordner mit nur den Werkzeugen, die installieren.sh braucht: ohne spd-say, damit der Test
    nie spricht und keine Sprachdienste im Wegwerf-Heimordner startet."""
    ordner = Path(ziel) / "werkzeuge"
    ordner.mkdir()
    for name in ("sh", "dirname", "mkdir", "rm", "cp", "mv", "cat", "chmod", "sed"):
        os.symlink(shutil.which(name), ordner / name)
    return ordner


class TarTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.paket = paket_anlegen(self.temp)
        self.werkzeuge = werkzeugordner(self.temp)
        self.tar = bau.tar_bauen(self.paket, self.temp / "t.tar.gz", "0.0.1", arbeit=self.temp)

    def test_inhalt_ohne_absolute_pfade_und_mit_root_als_eigner(self):
        with tarfile.open(self.tar) as archiv:
            namen = archiv.getnames()
            for info in archiv.getmembers():
                self.assertEqual((info.uid, info.gid, info.uname), (0, 0, "root"))
        self.assertTrue(all(n.startswith("Diktator-Linux-0.0.1") for n in namen))
        for erwartet in ("installieren.sh", "Diktator/Diktator", "Diktator/modelle/PRUEFSUMMEN.txt",
                         "anwendungen/diktator.desktop", "LICENSE"):
            self.assertIn(f"Diktator-Linux-0.0.1/{erwartet}", namen)

    def installieren(self, *argumente):
        heim = self.temp / "heim"
        heim.mkdir(exist_ok=True)
        ausgepackt = self.temp / "aus"
        if not ausgepackt.exists():
            with tarfile.open(self.tar) as archiv:
                archiv.extractall(ausgepackt, filter="data")
        umgebung = {"PATH": str(self.werkzeuge), "HOME": str(heim)}   # keine echte Umgebung
        ergebnis = subprocess.run(
            [str(self.werkzeuge / "sh"), str(ausgepackt / "Diktator-Linux-0.0.1" / "installieren.sh"),
             *argumente],
            env=umgebung, capture_output=True, text=True, check=False)
        return ergebnis, heim

    def test_installieren_und_entfernen_nur_im_wegwerf_heim(self):
        ergebnis, heim = self.installieren()
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        daten = heim / ".local/share"
        self.assertTrue((daten / "diktator/Diktator").is_file())
        skript = (heim / ".local/bin/diktator-aus").read_text(encoding="utf-8")
        self.assertIn(f'ziel="{daten}/diktator"', skript)
        self.assertIn('exec "$ziel/Diktator" aus', skript)
        self.assertIn('--version | --trockenlauf) exec "$ziel/Diktator" "$@"', skript)
        desktop = (daten / "applications/diktator.desktop").read_text(encoding="utf-8")
        self.assertIn(f"Exec={heim}/.local/bin/diktator\n", desktop)
        self.assertIn(f"Icon={daten}/icons/hicolor/scalable/apps/diktator.svg\n", desktop)
        self.assertFalse((heim / ".config").exists())          # nichts im Konfigordner
        self.assertFalse(list(heim.rglob("*autostart*")))
        ergebnis, heim = self.installieren("--entfernen")
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)
        self.assertFalse((daten / "diktator").exists())
        self.assertFalse((heim / ".local/bin/diktator").exists())
        self.assertFalse((daten / "applications/diktator.desktop").exists())

    def test_installieren_bricht_ohne_modell_klar_ab(self):
        shutil.rmtree(self.paket / "modelle")
        tar = bau.tar_bauen(self.paket, self.temp / "o.tar.gz", "0.0.1", arbeit=self.temp)
        aus = self.temp / "o"
        with tarfile.open(tar) as archiv:
            archiv.extractall(aus, filter="data")
        heim = self.temp / "heim2"
        heim.mkdir()
        ergebnis = subprocess.run(
            [str(self.werkzeuge / "sh"), str(aus / "Diktator-Linux-0.0.1" / "installieren.sh")],
            env={"PATH": str(self.werkzeuge), "HOME": str(heim)}, capture_output=True, text=True)
        self.assertEqual(ergebnis.returncode, 1)
        self.assertIn("Spracherkennungsmodell fehlt", ergebnis.stderr)
        self.assertFalse((heim / ".local").exists())


class SummenTest(unittest.TestCase):
    def test_sha256_datei_im_format_von_sha256sum(self):
        with tempfile.TemporaryDirectory() as ordner:
            datei = Path(ordner) / "a.deb"
            datei.write_bytes(b"abc")
            bau.summen_dateien([datei])
            text = (Path(ordner) / "a.deb.sha256").read_text(encoding="ascii")
            self.assertEqual(text, f"{hashlib.sha256(b'abc').hexdigest()}  a.deb\n")


class DateienTest(unittest.TestCase):
    def test_skripte_sind_shellcheck_sauber(self):
        shellcheck = shutil.which("shellcheck")
        if shellcheck is None:
            self.skipTest("shellcheck fehlt")
        for name in ("installieren.sh", "prerm", "postrm", "startskript.vorlage"):
            text = (PAKET / name).read_text(encoding="utf-8")
            if name == "startskript.vorlage":
                text = bau.startskript("/opt/diktator", "starten")
            ergebnis = subprocess.run([shellcheck, "-s", "sh", "-"], input=text,
                                      capture_output=True, text=True, check=False)
            self.assertEqual(ergebnis.returncode, 0, f"{name}: {ergebnis.stdout}")

    def test_skripte_sind_gueltiges_sh(self):
        for name in ("installieren.sh", "prerm", "postrm"):
            ergebnis = subprocess.run(["sh", "-n", str(PAKET / name)], capture_output=True,
                                      text=True, check=False)
            self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)

    def test_desktop_dateien_sind_gueltig(self):
        pruefer = shutil.which("desktop-file-validate")
        for name in bau.ANWENDUNGEN:
            text = (PAKET / name).read_text(encoding="utf-8")
            self.assertIn("[Desktop Entry]", text)
            self.assertIn("Terminal=false", text)
            self.assertNotIn("/home/", text)
            if pruefer:
                ergebnis = subprocess.run([pruefer, str(PAKET / name)], capture_output=True,
                                          text=True, check=False)
                self.assertEqual(ergebnis.returncode, 0, ergebnis.stdout + ergebnis.stderr)

    def test_symbole_sind_svg(self):
        for name in bau.SYMBOLE:
            self.assertIn("<svg", (PAKET / name).read_text(encoding="utf-8"))

    def test_keine_festen_nutzerpfade_in_den_paketdateien(self):
        for datei in PAKET.iterdir():
            text = datei.read_text(encoding="utf-8")
            self.assertNotIn("/home/" + "robert", text, datei.name)
            self.assertNotIn("/mnt/" + "daten", text, datei.name)


if __name__ == "__main__":
    unittest.main()
