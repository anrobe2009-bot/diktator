"""Verbindet Aufnahme und Einfügen; die Ausgabe enthält nur Tonbefehle."""

import logging
import os
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from kern.befehl import KEIN_TEXT_NACH_FILTER
from kern.protokoll import protokoll_einrichten
from kern.motor import RUECKFALL_MELDUNGEN
from ton.klang import start_sperrdauer
from . import VERSION, VERSION_TEXT

logger = logging.getLogger("diktat2.steuern.lauf")
PROJEKT = Path(__file__).resolve().parents[2]
TERMINALS = {
    "gnome-terminal-server", "gnome-terminal-", "gnome-terminal",
    "konsole", "xterm", "kitty", "alacritty", "tilix", "terminator",
    "xfce4-terminal", "mate-terminal", "qterminal", "lxterminal",
    "wezterm", "wezterm-gui", "org.wezfurlong.wezterm", "foot", "footclient",
    "tabby", "warp", "warp-terminal", "dev.warp.warp",
    "zorin-terminal", "com.zorin.terminal",
}


class Beendet(Exception):
    """SIGTERM unterbricht die Schleife und führt zum Aufräumen."""


def _beim_beenden(nummer, rahmen):
    raise Beendet()


def stopp_anlegen(pfad):
    pfad.touch(exist_ok=True)


def ordner_anlegen():
    return tempfile.TemporaryDirectory(prefix=".diktator-steuern-", dir=PROJEKT)


def desktop_melden(meldung):
    subprocess.run(["notify-send", "--expire-time=4000", "Diktator", meldung],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1,
                   check=True)


class Steuerung:
    """Eine Zustandsmaschine mit austauschbaren Systemzugriffen."""

    def __init__(self, ausgabe, fehler, popen=subprocess.Popen,
                 fenster=subprocess.run, uhr=time.monotonic,
                 ordner=ordner_anlegen, stopp=stopp_anlegen, hinweis=desktop_melden,
                 terminal=None, fehler_ansagen=False):
        self.ausgabe, self.fehler = ausgabe, fehler
        self.popen, self.fenster, self.uhr = popen, fenster, uhr
        self.ordner_anlegen, self.stopp_anlegen = ordner, stopp
        self.hinweis = hinweis
        # Windows (ein Prozess): eigene Terminalabfrage; Fehlertext des Kerns hörbar machen.
        self.terminal_pruefer, self.fehler_ansagen = terminal, fehler_ansagen
        self.letzte_fehlerzeile = ""
        self.fehler_angesagt = False
        self.zustand = "ruhig"
        self.prozess = self.ordner = self.stopp_datei = None
        self.phase = None
        self.frist = None
        self.startfrist = None
        self.startmeldung = b""
        self.stopp_gesendet = False

    def zustand_setzen(self, zustand):
        self.zustand = zustand
        logger.info("%s t=%.3f", zustand, self.uhr())

    def senden(self, zeile):
        print(zeile, file=self.ausgabe, flush=True)

    def melden(self):
        logger.error("FEHLER t=%.3f", self.uhr())
        print("Fehler: Aufnahme oder Einfügen fehlgeschlagen.",
              file=self.fehler, flush=True)
        self.senden("FEHLER")

    def zeile(self, zeile, eingangszeit=None):
        eingangszeit = self.uhr() if eingangszeit is None else eingangszeit
        befehl = zeile.strip()
        if befehl not in {"START", "STOPP", "UMSCHALTEN"}:
            return
        if self.zustand == "ruhig" and befehl != "STOPP":
            tonzeit = self.uhr()
            self.senden(f"START\t{eingangszeit:.9f}")  # Ton vor jedem Datei- und Prozesszugriff.
            try:
                self.ordner = self.ordner_anlegen()
                self.stopp_datei = Path(self.ordner.name) / "stopp"
                self.prozess = self.popen(
                    [sys.executable, "-m", "diktat2", "diktieren",
                     "--anfang-verwerfen", str(start_sperrdauer()),
                     "--startton-zeit", str(tonzeit),
                     "--stopp-datei", str(self.stopp_datei)],
                    cwd=PROJEKT, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, text=True, encoding="utf-8")
                if not hasattr(self.prozess, "fehler_lesen"):
                    os.set_blocking(self.prozess.stderr.fileno(), False)
                self.phase = "kernstart"
                self.startfrist = self.uhr() + 10
                self.startmeldung = b""
                self.zustand_setzen("aufnehmend")
            except (OSError, ValueError):
                self.melden()
                self.aufraeumen()
        elif ((self.zustand == "aufnehmend" and befehl != "START")
              or (befehl == "STOPP" and self.zustand == "verarbeitend")):
            try:
                logger.info("STOPP angenommen zustand=%s phase=%s t=%.3f",
                            self.zustand, self.phase, self.uhr())
                if self.zustand == "aufnehmend":
                    self.frist = self.uhr() + 120
                    self.zustand_setzen("verarbeitend")
                self.aufnahme_stoppen()
            except (OSError, ValueError, TimeoutError):
                self.melden()
                self.aufraeumen()
        elif befehl == "STOPP" and self.zustand == "ruhig":
            logger.info("STOPP bestätigt: bereits ruhig t=%.3f", self.uhr())
        else:
            logger.info("IGNORIERT zustand=%s t=%.3f", self.zustand, self.uhr())

    def aufnahme_stoppen(self):
        """Wiederholbar, ohne die Bereitschaftsfrist zu verlängern."""
        if self.phase in {"kernstart", "kern"} and self.kern_bereit():
            if not self.stopp_gesendet:
                self.stopp_anlegen(self.stopp_datei)
                self.stopp_gesendet = True

    def kern_bereit(self):
        """Erst die Kernmeldung bestätigt die Prüfung der fehlenden Stopp-Datei."""
        if self.phase != "kernstart":
            strom = getattr(self.prozess, "stderr", None)
            if self.phase == "kern" and strom is not None and not strom.closed:
                try:
                    while daten := self._fehler_lesen():
                        self.kern_hinweise(daten)
                except (BlockingIOError, OSError, ValueError):
                    pass
            return True
        if self.uhr() >= self.startfrist:
            raise TimeoutError()
        try:
            daten = self._fehler_lesen()
        except BlockingIOError:
            daten = b""
        self.startmeldung += daten
        erwartet = (f"Aufnahme läuft. Zum Beenden die Datei anlegen: {self.stopp_datei}"
                    ).encode("utf-8")
        while b"\n" in self.startmeldung:
            zeile, self.startmeldung = self.startmeldung.split(b"\n", 1)
            if zeile.rstrip(b"\r") == erwartet:
                self.phase = "kern"
                rest, self.startmeldung = self.startmeldung, b""
                self.kern_hinweise(rest)
                return True
            if zeile.startswith(b"Fehler:"):
                self.letzte_fehlerzeile = zeile.decode("utf-8", "replace")
        if len(self.startmeldung) > 8192 or self.prozess.poll() is not None:
            if self.prozess.poll() is not None:
                self.kern_fehler_ansagen("")
            raise OSError("Kernstart fehlgeschlagen")
        return False

    def _fehler_lesen(self):
        """Neue Bytes der Kern-Fehlerausgabe; Thread-Prozesse (Windows) liefern sie selbst."""
        if hasattr(self.prozess, "fehler_lesen"):
            return self.prozess.fehler_lesen()
        return os.read(self.prozess.stderr.fileno(), 4096)

    def kern_hinweise(self, daten):
        zeilen = (self.startmeldung + daten).split(b"\n")
        self.startmeldung = zeilen.pop()[-8192:]
        for zeile in zeilen:
            if zeile.startswith(b"Fehler:"):
                self.letzte_fehlerzeile = zeile.decode("utf-8", "replace")
            for meldung in RUECKFALL_MELDUNGEN:
                if zeile != meldung.encode("utf-8"):
                    continue
                print(meldung, file=self.fehler, flush=True)
                try:
                    self.hinweis(meldung.removeprefix("Diktator: "))
                except (OSError, subprocess.SubprocessError):
                    logger.warning("Desktop-Hinweis konnte nicht angezeigt werden.")

    def kern_fehler_ansagen(self, kernfehler):
        """Windows: die letzte Fehlerzeile des Kerns als Klartext hörbar machen."""
        if not self.fehler_ansagen or self.fehler_angesagt:
            return
        zeilen = [z.strip() for z in (kernfehler or "").splitlines()
                  if z.strip().startswith("Fehler:")]
        if self.letzte_fehlerzeile:
            zeilen.append(self.letzte_fehlerzeile)
        if zeilen:
            self.fehler_angesagt = True         # je Diktat höchstens einmal
            try:
                self.hinweis(zeilen[-1].removeprefix("Fehler:").strip())
            except (OSError, subprocess.SubprocessError):
                logger.warning("Fehlerhinweis konnte nicht ausgegeben werden.")

    def ist_terminal(self):
        if self.terminal_pruefer is not None:
            return bool(self.terminal_pruefer())
        fehler = []

        def abfragen(*befehl):
            name = " ".join(befehl[:2])
            try:
                ergebnis = self.fenster(
                    list(befehl), capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=2, cwd=PROJEKT)
            except (OSError, subprocess.SubprocessError) as ausnahme:
                stderr = getattr(ausnahme, "stderr", None)
                fehler.append(f"{name}: {stderr or ausnahme}")
                return ""
            ausgabe = ergebnis.stdout.strip()
            if ergebnis.returncode == 0 and ausgabe:
                return ausgabe
            stderr = ergebnis.stderr.strip()
            fehler.append(f"{name} (Code {ergebnis.returncode}): "
                          f"{stderr or 'keine verwertbare Ausgabe'}")
            return ""

        kennung = abfragen("xdotool", "getactivewindow")
        if not kennung.isascii() or not kennung.isdigit():
            logger.warning("Einfügeziel Fensterkennung=unbekannt: %s",
                           "; ".join(fehler) or "ungültige Fensterkennung")
            return False

        wm_class = abfragen("xprop", "-id", kennung, "WM_CLASS")
        klassen = [wert for wert in re.findall(r'"([^"]*)"', wm_class) if wert]
        if not klassen:
            if wm_class:
                fehler.append(f"xprop: {wm_class}")
            klasse = abfragen("xdotool", "getwindowclassname", kennung)
            if klasse:
                klassen = [klasse]
        if klassen:
            logger.info("Einfügeziel Fensterkennung=%s Fensterklasse=%s",
                        kennung, ", ".join(klassen))
            return any(klasse.lower() in TERMINALS for klasse in klassen)

        # Ohne Fensterklasse den Prozessnamen abfragen. Fenstertitel können
        # beliebigen Text enthalten und sind kein zuverlässiges Merkmal.
        pid = abfragen("xdotool", "getwindowpid", kennung)
        prozessname = ""
        if pid.isascii() and pid.isdigit():
            prozessname = abfragen("ps", "-p", pid, "-o", "comm=")
        logger.warning("Einfügeziel Fensterkennung=%s Fensterklasse=unbekannt: %s",
                       kennung, "; ".join(fehler))
        return prozessname.lower() in TERMINALS

    def schritt(self):
        if self.zustand == "ruhig":
            return
        try:
            if not self.kern_bereit():
                return
            if self.zustand == "aufnehmend" and self.prozess.poll() is not None:
                self.frist = self.uhr() + 120
                self.zustand_setzen("verarbeitend")
            if self.zustand != "verarbeitend":
                return
            self.aufnahme_stoppen()
            if self.uhr() >= self.frist:
                raise TimeoutError()
            try:
                ausgabe, kernfehler = self.prozess.communicate(timeout=0.01)
            except subprocess.TimeoutExpired:
                return
            if self.phase == "kern":
                if kernfehler:
                    self.kern_hinweise(kernfehler.encode("utf-8"))
                if self.prozess.returncode == KEIN_TEXT_NACH_FILTER:
                    logger.info("Nur Füllwörter erkannt; nichts eingefügt")
                    self.senden("FERTIG")
                    self.aufraeumen()
                    return
                if self.prozess.returncode != 0 or not ausgabe.strip():
                    self.kern_fehler_ansagen(kernfehler)
                    self.melden()
                    self.aufraeumen()
                    return
                befehl = [sys.executable, "-m", "diktat2.einfuegen"]
                if self.ist_terminal():
                    befehl.append("--terminal")
                self.prozess.stderr.close()
                self.prozess = self.popen(
                    befehl, cwd=PROJEKT, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, encoding="utf-8")
                self.phase = "einfuegen"
                self.frist = self.uhr() + 15
                try:
                    ausgabe, _ = self.prozess.communicate(input=ausgabe, timeout=0.01)
                except subprocess.TimeoutExpired:
                    return
            if self.prozess.returncode == 0 and ausgabe.strip() == "FERTIG":
                self.senden("FERTIG")
            else:
                self.melden()
            self.aufraeumen()
        except (OSError, ValueError, UnicodeError, TimeoutError, subprocess.SubprocessError):
            self.melden()
            self.aufraeumen()

    def aufraeumen(self):
        try:
            if self.prozess is not None:
                try:
                    if (self.zustand == "aufnehmend" and self.stopp_datei is not None
                            and self.kern_bereit()):
                        self.stopp_anlegen(self.stopp_datei)
                    self.prozess.communicate(timeout=0.5)
                except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
                    try:
                        self.prozess.terminate()
                        self.prozess.communicate(timeout=0.5)
                    except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
                        self.prozess.kill()
                        self.prozess.communicate(timeout=0.5)
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
            logger.exception("Kern oder Einfügeprozess nicht vollständig aufgeräumt")
        finally:
            prozess, ordner = self.prozess, self.ordner
            self.prozess = None
            self.ordner = None
            self.stopp_datei = None
            self.phase = self.startfrist = self.frist = None
            self.startmeldung = b""
            self.letzte_fehlerzeile = ""
            self.fehler_angesagt = False
            self.stopp_gesendet = False
            self.zustand_setzen("ruhig")
            try:
                if prozess is not None and prozess.stderr is not None:
                    prozess.stderr.close()
            except (OSError, ValueError):
                logger.exception("Prozessausgabe nicht geschlossen")
            try:
                if ordner is not None:
                    ordner.cleanup()
            except OSError:
                logger.exception("Arbeitsordner nicht entfernt")


def _lesen(eingabe, nachrichten, beendet, steuerung):
    """Begrenzte Warteschlange; liest unabhängig von Erkennung und Einfügen."""
    try:
        while not beendet.is_set():
            zeile = eingabe.readline(4096)
            nachricht = (None if zeile == "" else
                         (zeile, steuerung.zustand == "verarbeitend", steuerung.uhr()))
            while not beendet.is_set():
                try:
                    nachrichten.put(nachricht, timeout=0.05)
                    break
                except queue.Full:
                    continue
            if nachricht is None:
                return
    except (OSError, ValueError):
        logger.error("Eingabe beendet")
        beendet.set()


def haupt(eingabe=None, ausgabe=None, fehler=None, signale=True, **parameter):
    eingabe = sys.stdin if eingabe is None else eingabe
    ausgabe = sys.stdout if ausgabe is None else ausgabe
    fehler = sys.stderr if fehler is None else fehler
    steuerung = Steuerung(ausgabe, fehler, **parameter)
    beendet = threading.Event()
    vorher = None
    try:
        protokoll_einrichten()
        print(f"Diktator {VERSION}", file=fehler, flush=True)
        logger.info("%s", VERSION_TEXT)
        if signale:
            vorher = signal.signal(signal.SIGTERM, _beim_beenden)
        nachrichten = queue.Queue(maxsize=64)
        threading.Thread(target=_lesen, args=(eingabe, nachrichten, beendet, steuerung),
                         daemon=True).start()
        eingabe_ende = False
        while not beendet.is_set():
            if not eingabe_ende:
                try:
                    nachricht = nachrichten.get(timeout=0.02)
                    # Bereits anstehende Befehle vor dem nächsten Prozessschritt
                    # bearbeiten; STOPP wird auch während der Verarbeitung zugestellt.
                    for nummer in range(64):
                        if nachricht is None:
                            eingabe_ende = True
                            break
                        zeile, war_verarbeitend, eingangszeit = nachricht
                        if war_verarbeitend and zeile.strip() in {"START", "UMSCHALTEN"}:
                            logger.info("IGNORIERT zustand=verarbeitend t=%.3f", steuerung.uhr())
                        else:
                            steuerung.zeile(zeile, eingangszeit)
                        if nummer == 63:
                            break
                        try:
                            nachricht = nachrichten.get_nowait()
                        except queue.Empty:
                            break
                except queue.Empty:
                    pass
            if eingabe_ende and steuerung.zustand != "verarbeitend":
                break
            steuerung.schritt()
        return 0
    except (KeyboardInterrupt, Beendet):
        return 0
    except Exception:
        logger.exception("Steuerprozess fehlgeschlagen")
        print("Fehler: Der Steuerprozess wurde beendet.", file=fehler, flush=True)
        return 1
    finally:
        beendet.set()
        try:
            steuerung.aufraeumen()
        except Exception:
            logger.error("Aufräumen fehlgeschlagen")
        if vorher is not None:
            signal.signal(signal.SIGTERM, vorher)
