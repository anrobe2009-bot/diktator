"""Hörbare Ansagen unter Windows: NVDA direkt, sonst SAPI, sonst eine Tonfolge.

Entscheidung (Auftrag Paket 8):
1. NVDA direkt über die nvdaControllerClient-DLL, wenn sie gefunden wird und NVDA läuft.
   Die DLL wird NICHT mitgeliefert: ihre Lizenz und die Paketierung sind nicht geprüft.
   Gesucht wird sie über DIKTAT2_NVDA_DLL, neben dem Programm und im NVDA-Ordner.
2. Sonst SAPI über Windows PowerShell (System.Speech), ohne zusätzliche Bibliothek.
   Der Text geht nur als Base64 in den Befehl, nie als Befehlstext.
3. Sonst eine kurze Tonfolge (winsound.Beep).
Läuft NVDA, wird SAPI nicht zusätzlich benutzt, wenn der Weg 1 klappt (keine Doppelung).
Die Ansage des Einstellungsfensters läuft weiter über das Qt-Ansage-Ereignis; diese Schicht
ist für Prozesse ohne Fenster (Steuerung, Motoransage, Vorlesen).
"""

import base64
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys

from . import ist_windows

logger = logging.getLogger("diktat2.plattform.ansage")
DLL_NAMEN = ("nvdaControllerClient64.dll", "nvdaControllerClient32.dll")
MAX_TEXT = 1000


def dll_kandidaten(umgebung=None):
    umgebung = os.environ if umgebung is None else umgebung
    ordner = []
    if umgebung.get("DIKTAT2_NVDA_DLL"):
        yield Path(umgebung["DIKTAT2_NVDA_DLL"])
    if getattr(sys, "frozen", False):
        ordner.append(Path(sys.executable).resolve().parent)
    ordner.append(Path(__file__).resolve().parent)
    for var in ("ProgramFiles(x86)", "ProgramFiles"):
        if umgebung.get(var):
            ordner.append(Path(umgebung[var]) / "NVDA")
    for pfad in ordner:
        for name in DLL_NAMEN:
            yield pfad / name


class NvdaClient:
    """Dünne Hülle um die NVDA-DLL; `lader` ersetzt ctypes in Tests."""

    def __init__(self, lader=None, kandidaten=None):
        self._lader = lader or (lambda pfad: __import__("ctypes").WinDLL(str(pfad)))
        self._kandidaten = kandidaten
        self._dll = None

    def _laden(self):
        if self._dll is not None:
            return self._dll
        for pfad in (self._kandidaten if self._kandidaten is not None else dll_kandidaten()):
            try:
                if not Path(pfad).is_file():
                    continue
                dll = self._lader(pfad)
                self._dll = dll
                return dll
            except OSError:
                logger.warning("NVDA-DLL nicht ladbar: %s", Path(pfad).name)
        return None

    def laeuft(self):
        dll = self._laden()
        try:
            return dll is not None and dll.nvdaController_testIfRunning() == 0
        except (OSError, AttributeError):
            logger.warning("NVDA-Abfrage gescheitert.")
            return False

    def sprechen(self, text):
        dll = self._laden()
        if dll is None:
            return False
        try:
            return dll.nvdaController_speakText(text) == 0
        except (OSError, AttributeError, TypeError):
            logger.warning("NVDA-Ansage gescheitert.")
            return False

    def abbrechen(self):
        dll = self._laden()
        try:
            if dll is not None:
                dll.nvdaController_cancelSpeech()
        except (OSError, AttributeError):
            logger.warning("NVDA-Abbruch gescheitert.")


def sapi_befehl(text):
    """Befehl, der `text` über SAPI spricht; der Text steht nur als Base64 darin."""
    roh = base64.b64encode(text[:MAX_TEXT].encode("utf-8")).decode("ascii")
    skript = ("Add-Type -AssemblyName System.Speech; "
              "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              "$s.Speak([System.Text.Encoding]::UTF8.GetString("
              f"[Convert]::FromBase64String('{roh}')))")
    kodiert = base64.b64encode(skript.encode("utf-16-le")).decode("ascii")
    return ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", kodiert]


def sapi_sprechen(text, popen=subprocess.Popen):
    """Startet die Sprachausgabe und gibt den Prozess zurück (oder None)."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        return popen(sapi_befehl(text), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=flags)
    except (OSError, ValueError):
        logger.warning("SAPI-Ansage nicht startbar.")
        return None


def tonfolge(beep=None):
    """Letzter Ausweg: drei kurze Töne, damit der Fehler nie lautlos bleibt."""
    try:
        if beep is None:
            import winsound
            beep = winsound.Beep
        for hoehe in (660, 440, 660):
            beep(hoehe, 150)
        return True
    except (ImportError, RuntimeError, OSError):
        logger.warning("Auch die Tonfolge ist nicht möglich.")
        return False


class Ansager:
    """Wählt den ersten Weg, der klappt, und sagt, welcher es war."""

    def __init__(self, nvda=None, sapi=sapi_sprechen, ton=tonfolge):
        self.nvda = nvda or NvdaClient()
        self._sapi, self._ton = sapi, ton
        self.letzter_weg = None

    def sprechen(self, text):
        text = str(text)[:MAX_TEXT]
        if not text.strip():
            return "keine"
        weg = "keine"
        if self.nvda.laeuft() and self.nvda.sprechen(text):
            weg = "nvda"
        elif self._sapi(text) is not None:
            weg = "sapi"
        elif self._ton():
            weg = "ton"
        self.letzter_weg = weg
        logger.info("Ansage über %s (%d Zeichen)", weg, len(text))
        return weg


_ansager = None


def sprechen(text):
    """Unter Windows laut sprechen; unter Linux wird diese Funktion nicht benutzt."""
    global _ansager
    if not ist_windows():
        return "keine"
    if _ansager is None:
        _ansager = Ansager()
    return _ansager.sprechen(text)


LINUX_SPRECHER = (("spd-say", ("--", )), ("espeak-ng", ("-v", "de", "--")),
                  ("espeak", ("-v", "de", "--")))
LINUX_SIGNALTON = Path("/usr/share/sounds/freedesktop/stereo/complete.oga")


def linux_sprechen(text, suche=shutil.which, popen=subprocess.Popen):
    """Ansage im gepackten Linux-Paket: Sprachausgabe des Systems (Orca nutzt dieselbe).

    Reihenfolge: spd-say (Speech Dispatcher), espeak-ng, espeak, zuletzt ein kurzer Signalton.
    Gibt den Namen des Wegs zurück oder "keine". Der Text geht nur als Argument nach `--`.
    """
    text = str(text)[:MAX_TEXT]
    if not text.strip():
        return "keine"
    kandidaten = [(name, [name, *vorspann, text]) for name, vorspann in LINUX_SPRECHER]
    for spieler in ("pw-play", "paplay"):
        kandidaten.append((spieler, [spieler, str(LINUX_SIGNALTON)]))
    for name, befehl in kandidaten:
        if not suche(name):
            continue
        if name in ("pw-play", "paplay") and not LINUX_SIGNALTON.is_file():
            continue
        try:
            popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                  stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
        except OSError:
            logger.warning("Ansage über %s nicht startbar.", name)
            continue
        logger.info("Ansage über %s (%d Zeichen)", name, len(text))
        return name
    logger.warning("Keine Ansage möglich: weder Sprachausgabe noch Signalton gefunden.")
    return "keine"
