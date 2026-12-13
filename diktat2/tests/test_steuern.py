"""Steuerung ohne Desktop, Mikrofon, Modell oder echte Unterprozesse."""

from tests import stille  # noqa: F401

import io
import logging
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from einfuegen.ablauf import einfuegen
from kern import befehl
from steuern import VERSION, lauf
from tests.test_einfuegen import Ausfuehrer

logger = logging.getLogger("diktat2.tests.steuern")
GRENZE = 1024 * 1024


class Ausgabe(io.StringIO):
    def __init__(self, ereignisse):
        super().__init__()
        self.ereignisse = ereignisse

    def write(self, text):
        if self.tell() + len(text.encode("utf-8")) > GRENZE:
            raise MemoryError("Ausgabegrenze")
        return super().write(text)

    def flush(self):
        if len(self.ereignisse) >= 100:
            raise MemoryError("Ereignisgrenze")
        self.ereignisse.append("flush")


class Prozess:
    def __init__(self, fabrik, kern):
        self.fabrik, self.kern = fabrik, kern
        self.returncode = None
        self.terminiert = self.getoetet = False
        self.eingabe = None
        self.aufrufe = 0
        self.gestartet = False
        self.stderr = self.meldungen = None
        if kern:
            lesen, schreiben = os.pipe()
            self.stderr = os.fdopen(lesen, "rb")
            self.meldungen = os.fdopen(schreiben, "wb", buffering=0)

    def starten(self):
        if self.fabrik.stopp_datei.exists():
            raise AssertionError("Stopp-Datei existiert vor dem verzögerten Kernstart")
        self.gestartet = True
        self.fabrik.ereignisse.append("kernstart")
        self.meldungen.write(
            (f"Aufnahme läuft. Zum Beenden die Datei anlegen: {self.fabrik.stopp_datei}\n"
             ).encode("utf-8"))

    def poll(self):
        if self.kern and self.fabrik.startfehler:
            self.returncode = 1
        return self.returncode

    def communicate(self, input=None, timeout=None):
        self.aufrufe += 1
        if self.aufrufe > 100:
            raise TimeoutError("Aufrufgrenze der Attrappe")
        if input is not None:
            if len(input.encode("utf-8")) > GRENZE:
                raise MemoryError("Eingabegrenze")
            self.eingabe = input
        if self.terminiert or self.getoetet:
            self.returncode = -15
            return "", None
        if self.kern:
            if self.fabrik.startfehler:
                self.returncode = 1
                return "", None
            if not self.gestartet:
                raise subprocess.TimeoutExpired("Kernstart", timeout)
            if not self.fabrik.stopp or self.fabrik.haengt:
                raise subprocess.TimeoutExpired("Attrappe", timeout)
            self.returncode = self.fabrik.kern_code
            return self.fabrik.text, None
        if self.fabrik.einfuegen_haengt:
            raise subprocess.TimeoutExpired("Attrappe", timeout)
        self.returncode = 0 if self.fabrik.antwort == "FERTIG" else 1
        return self.fabrik.antwort + "\n", None

    def terminate(self):
        self.terminiert = True

    def kill(self):
        self.getoetet = True


class Fabrik:
    def __init__(self):
        self.ereignisse, self.prozesse, self.befehle = [], [], []
        self.stopp = self.haengt = self.einfuegen_haengt = False
        self.kern_code = 0
        self.text = "Vertraulicher Beispieltext\n"
        self.antwort = "FERTIG"
        self.fensterklasse = "Editor"
        self.fensterfehler = False
        self.zeit = 100.0
        self.stopp_pfade = []
        self.ordner_pfade = []
        self.start_verzoegert = self.startfehler = False
        self.stopp_datei = None

    def popen(self, befehl, **parameter):
        if len(self.prozesse) >= 20:
            raise MemoryError("Prozessgrenze")
        self.ereignisse.append("prozess")
        self.befehle.append((befehl, parameter))
        kern = "diktat2" in befehl
        if kern:
            pfad = Path(befehl[-1])
            if pfad.exists():
                raise AssertionError("Stopp-Datei existiert vor dem Kernstart")
            self.stopp = False
            self.stopp_datei = pfad
        prozess = Prozess(self, kern)
        self.prozesse.append(prozess)
        if kern and not self.start_verzoegert and not self.startfehler:
            prozess.starten()
        return prozess

    def schliessen(self):
        for prozess in self.prozesse:
            if prozess.stderr is not None:
                prozess.stderr.close()
                prozess.meldungen.close()

    def ordner(self):
        ordner = tempfile.TemporaryDirectory(prefix="steuern-test-", dir=lauf.PROJEKT)
        self.ordner_pfade.append(Path(ordner.name))
        return ordner

    def anlegen(self, pfad):
        self.ereignisse.append("stopp")
        self.stopp_pfade.append(pfad)
        pfad.touch()
        self.stopp = True

    def fenster(self, befehl, **parameter):
        if self.fensterfehler:
            raise OSError("Fenstererkennung nicht verfügbar")
        if befehl == ["xdotool", "getactivewindow"]:
            return SimpleNamespace(returncode=0, stdout="4711\n")
        if befehl == ["xprop", "-id", "4711", "WM_CLASS"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="WM_CLASS fehlt")
        if befehl != ["xdotool", "getwindowclassname", "4711"]:
            raise AssertionError("Falsche Fensterabfrage")
        return SimpleNamespace(returncode=0, stdout=self.fensterklasse)


class SteuerTests(unittest.TestCase):
    def setUp(self):
        self.fabrik = Fabrik()
        self.addCleanup(self.fabrik.schliessen)
        self.ausgabe = Ausgabe(self.fabrik.ereignisse)
        self.fehler = Ausgabe([])
        self.parameter = dict(popen=self.fabrik.popen, fenster=self.fabrik.fenster,
                              uhr=lambda: self.fabrik.zeit, ordner=self.fabrik.ordner,
                              stopp=self.fabrik.anlegen)
        self.steuerung = lauf.Steuerung(self.ausgabe, self.fehler, **self.parameter)
        self.addCleanup(self.steuerung.aufraeumen)

    def fertig(self):
        self.steuerung.schritt()
        self.assertEqual(self.steuerung.zustand, "ruhig")

    def ausgabe_ist(self, *zeilen):
        self.assertEqual([z.split("\t", 1)[0] for z in self.ausgabe.getvalue().splitlines()],
                         list(zeilen))

    def start_stopp(self):
        self.steuerung.zeile("START")
        self.steuerung.zeile("STOPP")

    def test_a_start_vor_kern(self):
        self.steuerung.zeile("START")
        self.ausgabe_ist("START")
        self.assertEqual(self.fabrik.ereignisse[:2], ["flush", "prozess"])
        befehl, parameter = self.fabrik.befehle[0]
        self.assertEqual(befehl[1:4], ["-m", "diktat2", "diktieren"])
        self.assertEqual(befehl[4], "--anfang-verwerfen")
        self.assertEqual(float(befehl[5]), lauf.start_sperrdauer())
        self.assertEqual(befehl[6:8], ["--startton-zeit", "100.0"])
        self.assertEqual(befehl[8], "--stopp-datei")
        self.assertEqual(parameter["cwd"], lauf.PROJEKT)
        self.assertEqual(self.ausgabe.getvalue(), "START\t100.000000000\n")

    def test_startzeit_vom_eingang_bleibt_erhalten(self):
        self.steuerung.zeile("START", eingangszeit=99.975)
        self.assertEqual(self.ausgabe.getvalue(), "START\t99.975000000\n")

    def test_b_erfolgreich_ohne_stoppton(self):
        self.start_stopp()
        self.assertTrue(self.fabrik.stopp_pfade[0].exists())
        self.fertig()
        self.ausgabe_ist("START", "FERTIG")
        self.assertEqual(self.fabrik.prozesse[1].eingabe, self.fabrik.text)

    def test_c_leere_aufnahme(self):
        self.fabrik.kern_code = 5
        self.start_stopp()
        self.fertig()
        self.ausgabe_ist("START", "FEHLER")
        self.assertEqual(len(self.fabrik.prozesse), 1)

    def test_c_leere_aufnahme_ohne_code(self):
        self.fabrik.text = " \n"
        self.start_stopp()
        self.fertig()
        self.ausgabe_ist("START", "FEHLER")
        self.assertEqual(len(self.fabrik.prozesse), 1)

    def test_c_nur_fuellwoerter_ohne_einfuegen_und_fehler(self):
        self.fabrik.kern_code = befehl.KEIN_TEXT_NACH_FILTER
        self.fabrik.text = ""
        self.start_stopp()
        self.fertig()
        self.ausgabe_ist("START", "FERTIG")
        self.assertEqual(len(self.fabrik.prozesse), 1)
        self.assertNotIn("Fehler", self.fehler.getvalue())

    def test_d_einfuegen_fehler(self):
        self.fabrik.antwort = "FEHLER"
        self.start_stopp()
        self.fertig()
        self.ausgabe_ist("START", "FEHLER")

    def test_e_umschalten(self):
        for _ in range(2):
            self.steuerung.zeile("UMSCHALTEN")
            self.assertEqual(self.steuerung.zustand, "aufnehmend")
            self.steuerung.zeile("UMSCHALTEN")
            self.assertEqual(self.steuerung.zustand, "verarbeitend")
            self.fertig()
        self.ausgabe_ist("START", "FERTIG", "START", "FERTIG")

    def test_f_ignorieren(self):
        with self.assertLogs(lauf.logger, level="INFO") as protokoll:
            self.steuerung.zeile("STOPP")
            self.steuerung.zeile("START")
            self.steuerung.zeile("START")
            self.steuerung.zeile("STOPP")
            for befehl in ("START", "STOPP", "UMSCHALTEN"):
                self.steuerung.zeile(befehl)
        self.assertEqual(sum("IGNORIERT" in zeile for zeile in protokoll.output), 3)
        self.assertTrue(any("STOPP angenommen zustand=verarbeitend" in zeile
                            for zeile in protokoll.output))
        self.assertEqual(len(self.fabrik.prozesse), 1)
        self.fertig()

    def test_g_eingabe_ende(self):
        code = lauf.haupt(io.StringIO("START\n"), self.ausgabe, self.fehler,
                          signale=False, **self.parameter)
        self.assertEqual(code, 0)
        self.assertTrue(self.fabrik.stopp)
        self.assertTrue(self.fabrik.ordner_pfade)
        self.assertTrue(all(not pfad.exists() for pfad in self.fabrik.ordner_pfade))
        self.assertIn(f"Diktator {VERSION}", self.fehler.getvalue())  # Version nur aus steuern.VERSION

    def test_h_terminal(self):
        self.fabrik.fensterklasse = "Gnome-terminal"
        self.start_stopp()
        self.fertig()
        self.assertIn("--terminal", self.fabrik.befehle[1][0])

    def test_h_fensterfehler(self):
        self.fabrik.fensterfehler = True
        self.start_stopp()
        self.fertig()
        self.assertNotIn("--terminal", self.fabrik.befehle[1][0])

    def eingefuegte_taste(self, antworten):
        def fenster(befehl, **parameter):
            if befehl == ["xdotool", "getactivewindow"]:
                return subprocess.CompletedProcess(befehl, 0, "4711", "")
            antwort = antworten[tuple(befehl)]
            if isinstance(antwort, OSError):
                raise antwort
            return subprocess.CompletedProcess(befehl, *antwort)

        self.steuerung.fenster = fenster
        self.start_stopp()
        self.fertig()
        ausfuehrer = Ausfuehrer()
        befehl = self.fabrik.befehle[-1][0]
        self.assertTrue(einfuegen(self.fabrik.prozesse[-1].eingabe,
                                  terminal="--terminal" in befehl,
                                  ausfuehrer=ausfuehrer, schlafen=lambda _: None))
        taste, = [aufruf for aufruf in ausfuehrer.befehle()
                  if aufruf[:2] == ["xdotool", "key"]]
        return taste

    def test_wm_class_instanz_terminal(self):
        taste = self.eingefuegte_taste({
            ("xprop", "-id", "4711", "WM_CLASS"):
                (0, 'WM_CLASS(STRING) = "XFce4-Terminal", "AndereKlasse"', ""),
        })
        self.assertEqual(taste[-1], "ctrl+shift+v")

    def test_wm_class_browser(self):
        taste = self.eingefuegte_taste({
            ("xprop", "-id", "4711", "WM_CLASS"):
                (0, 'WM_CLASS(STRING) = "Navigator", "Firefox"', ""),
        })
        self.assertEqual(taste[-1], "ctrl+v")

    def test_wm_class_editor(self):
        taste = self.eingefuegte_taste({
            ("xprop", "-id", "4711", "WM_CLASS"):
                (0, 'WM_CLASS(STRING) = "editor", "Editor"', ""),
        })
        self.assertEqual(taste[-1], "ctrl+v")

    def test_wm_class_fehlt_mit_warnung(self):
        with self.assertLogs(lauf.logger, level="WARNING") as protokoll:
            taste = self.eingefuegte_taste({
                ("xprop", "-id", "4711", "WM_CLASS"): (0, "WM_CLASS: not found.", ""),
                ("xdotool", "getwindowclassname", "4711"): (1, "", "Unknown command"),
                ("xdotool", "getwindowpid", "4711"): (1, "", "no PID"),
            })
        self.assertEqual(taste[-1], "ctrl+v")
        meldung = "\n".join(protokoll.output)
        self.assertIn("Fensterklasse=unbekannt", meldung)
        self.assertIn("WM_CLASS: not found.", meldung)
        self.assertIn("Unknown command", meldung)
        self.assertNotIn(self.fabrik.text.strip(), meldung)

    def test_wm_class_rueckfall_auf_xdotool(self):
        taste = self.eingefuegte_taste({
            ("xprop", "-id", "4711", "WM_CLASS"): (1, "", "BadWindow"),
            ("xdotool", "getwindowclassname", "4711"): (0, "WezTerm", ""),
        })
        self.assertEqual(taste[-1], "ctrl+shift+v")

    def test_xprop_fehlt_prozessname_ist_terminal(self):
        with self.assertLogs(lauf.logger, level="WARNING") as protokoll:
            taste = self.eingefuegte_taste({
                ("xprop", "-id", "4711", "WM_CLASS"): FileNotFoundError("xprop fehlt"),
                ("xdotool", "getwindowclassname", "4711"): (1, "", "Unknown command"),
                ("xdotool", "getwindowpid", "4711"): (0, "1234", ""),
                ("ps", "-p", "1234", "-o", "comm="): (0, "qterminal", ""),
            })
        self.assertEqual(taste[-1], "ctrl+shift+v")
        self.assertIn("xprop fehlt", "\n".join(protokoll.output))

    def test_i_protokoll_ohne_text(self):
        with self.assertLogs(lauf.logger, level="INFO") as protokoll:
            self.start_stopp()
            self.fertig()
        self.assertNotIn(self.fabrik.text.strip(), "\n".join(protokoll.output))
        self.assertNotIn(self.fabrik.text.strip(), self.fehler.getvalue())
        self.assertTrue(any("Einfügeziel Fensterkennung=4711 Fensterklasse=Editor" in zeile
                            for zeile in protokoll.output))

    def test_stopp_wiederholt_vor_bereitmeldung(self):
        self.fabrik.start_verzoegert = True
        self.start_stopp()
        frist = self.steuerung.frist
        startfrist = self.steuerung.startfrist
        for _ in range(3):
            self.fabrik.zeit += 1
            self.steuerung.zeile("STOPP")
        self.assertEqual(self.fabrik.stopp_pfade, [])
        self.assertEqual(self.steuerung.frist, frist)
        self.assertEqual(self.steuerung.startfrist, startfrist)
        self.fabrik.prozesse[0].starten()
        self.steuerung.zeile("STOPP")
        self.steuerung.zeile("STOPP")
        self.assertEqual(len(self.fabrik.stopp_pfade), 1)
        self.fertig()
        self.steuerung.zeile("STOPP")
        self.assertEqual(self.steuerung.zustand, "ruhig")

    def test_stopp_waehrend_einfuegen_verlaengert_frist_nicht(self):
        self.fabrik.einfuegen_haengt = True
        self.start_stopp()
        self.steuerung.schritt()
        frist = self.steuerung.frist
        self.fabrik.zeit += 1
        self.steuerung.zeile("STOPP")
        self.assertEqual(self.steuerung.frist, frist)
        self.assertEqual(len(self.fabrik.stopp_pfade), 1)
        self.fabrik.einfuegen_haengt = False
        self.fertig()

    def test_stopp_aus_verarbeitender_eingabe_wird_zugestellt(self):
        # Feste Uhr; keine echten Prozesse, Tasten oder Fenster.
        from unittest.mock import patch

        def lesen(_eingabe, nachrichten, _beendet, _steuerung):
            for nachricht in (("START", False, 100.0), ("STOPP", True, 100.0), None):
                nachrichten.put(nachricht)

        with patch.object(lauf, "_lesen", side_effect=lesen):
            code = lauf.haupt(io.StringIO(), self.ausgabe, self.fehler,
                              signale=False, **self.parameter)
        self.assertEqual(code, 0)
        self.assertEqual(len(self.fabrik.stopp_pfade), 1)
        self.ausgabe_ist("START", "FERTIG")

    def test_kern_beendet_sich_ohne_stopp(self):
        self.steuerung.zeile("START")
        self.fabrik.prozesse[0].returncode = 3
        self.fabrik.kern_code = 3
        self.fertig()
        self.ausgabe_ist("START", "FEHLER")

    def test_aufraeumen_bei_abgelaufener_bereitfrist(self):
        self.fabrik.start_verzoegert = True
        self.steuerung.zeile("START")
        self.fabrik.zeit += 11
        self.steuerung.aufraeumen()
        self.assertEqual(self.steuerung.zustand, "ruhig")
        self.assertTrue(self.fabrik.prozesse[0].terminiert)
        self.assertEqual(self.fabrik.stopp_pfade, [])

    def test_j_kern_zeitgrenze(self):
        self.fabrik.haengt = True
        self.start_stopp()
        self.steuerung.schritt()
        self.fabrik.zeit += 121
        self.fertig()
        self.ausgabe_ist("START", "FEHLER")
        self.assertTrue(self.fabrik.prozesse[0].terminiert)

    def test_einfuegen_zeitgrenze(self):
        self.fabrik.einfuegen_haengt = True
        self.start_stopp()
        self.steuerung.schritt()
        self.fabrik.zeit += 16
        self.fertig()
        self.ausgabe_ist("START", "FEHLER")
        self.assertTrue(self.fabrik.prozesse[1].terminiert)

    def test_k_stopp_vor_kernstart(self):
        self.fabrik.start_verzoegert = True
        self.start_stopp()
        ordner = self.fabrik.ordner_pfade[0]
        self.ausgabe_ist("START")
        self.assertEqual(self.fehler.getvalue(), "")
        self.assertFalse(self.fabrik.stopp_datei.exists())
        self.assertEqual(self.fabrik.stopp_pfade, [])
        for _ in range(3):
            self.steuerung.schritt()
            self.ausgabe_ist("START")
            self.assertFalse(self.fabrik.stopp_datei.exists())
        self.fabrik.prozesse[0].starten()
        self.assertFalse(self.fabrik.stopp_datei.exists())
        self.fertig()
        self.ausgabe_ist("START", "FERTIG")
        self.assertLess(self.fabrik.ereignisse.index("kernstart"),
                        self.fabrik.ereignisse.index("stopp"))
        self.assertEqual(len(self.fabrik.stopp_pfade), 1)
        self.assertEqual(self.fabrik.prozesse[1].eingabe, self.fabrik.text)
        self.assertFalse(ordner.exists())

    def test_k_kernstart_scheitert(self):
        self.fabrik.start_verzoegert = True
        self.start_stopp()
        self.fabrik.startfehler = True
        self.fertig()
        self.ausgabe_ist("START", "FEHLER")
        self.assertEqual(self.fehler.getvalue(),
                         "Fehler: Aufnahme oder Einfügen fehlgeschlagen.\n")
        self.assertEqual(len(self.fabrik.prozesse), 1)
        self.assertEqual(self.fabrik.stopp_pfade, [])
        self.assertFalse(self.fabrik.ordner_pfade[0].exists())

    def test_k_kernstart_zeitgrenze(self):
        self.fabrik.start_verzoegert = True
        self.start_stopp()
        self.steuerung.schritt()
        self.ausgabe_ist("START")
        self.fabrik.zeit += 11
        self.fertig()
        self.ausgabe_ist("START", "FEHLER")
        self.assertEqual(self.fabrik.stopp_pfade, [])
        self.assertTrue(self.fabrik.prozesse[0].terminiert)
        self.assertFalse(self.fabrik.ordner_pfade[0].exists())

    def test_k_aufraeumen_vor_kernstart(self):
        self.fabrik.start_verzoegert = True
        self.steuerung.zeile("START")
        self.steuerung.aufraeumen()
        self.assertEqual(self.fabrik.stopp_pfade, [])
        self.assertTrue(self.fabrik.prozesse[0].terminiert)
        self.assertFalse(self.fabrik.ordner_pfade[0].exists())
