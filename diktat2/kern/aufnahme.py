"""Aufnahme vom Standard-Mikrofon als WAV (16 kHz, mono, 16 Bit).

Das installierte Kommandozeilenwerkzeug (pw-record, parecord oder arecord)
läuft als Unterprozess. Kein Fenster, kein Qt, keine Tastenabfrage.
Aufnahmen liegen in einem eigenen temporären Ordner, der nach Gebrauch
geleert wird; dabei werden nur eigene Dateien entfernt.
"""

import logging
import shutil
import signal
import subprocess
import tempfile
import time
import wave
from pathlib import Path

import plattform

logger = logging.getLogger("diktat2.aufnahme")

ABTASTRATE = 16000
KANAELE = 1
BREITE = 2  # Bytes je Probe, also 16 Bit
TAKT = 0.05  # Sekunden zwischen zwei Prüfungen der Abbruchbedingung
ENDE_WARTEN = 5.0  # Sekunden, die das Werkzeug zum sauberen Abschluss bekommt
HOECHSTDAUER = 600.0

# Reihenfolge der Wahl; jeder Eintrag baut den Befehl für eine Zieldatei.
WERKZEUGE = {
    "pw-record": lambda ziel: ["pw-record", "--rate", str(ABTASTRATE), "--channels",
                               str(KANAELE), "--format", "s16", str(ziel)],
    "parecord": lambda ziel: ["parecord", f"--rate={ABTASTRATE}", f"--channels={KANAELE}",
                              "--format=s16le", "--file-format=wav", str(ziel)],
    "arecord": lambda ziel: ["arecord", "-q", "-t", "wav", "-f", "S16_LE",
                             "-r", str(ABTASTRATE), "-c", str(KANAELE), str(ziel)],
}
# Unter Windows gibt es kein Kommandozeilenwerkzeug; aufnahme_windows liefert den Ersatz.
WINDOWS_WERKZEUG = "sounddevice"


class AufnahmeFehler(Exception):
    """Grundklasse; die Meldung ist ein ruhiger deutscher Satz."""


class KeinMikrofon(AufnahmeFehler):
    pass


class LeereAufnahme(AufnahmeFehler):
    pass


class FalschesFormat(AufnahmeFehler):
    pass


class Arbeitsordner:
    """Eigener temporärer Ordner; beim Verlassen nur eigene Dateien löschen."""

    def __init__(self):
        self.pfad = None
        self._eigene = []

    def __enter__(self):
        self.pfad = Path(tempfile.mkdtemp(prefix="diktat2-aufnahme-"))
        return self

    def datei(self, name):
        pfad = self.pfad / name
        self._eigene.append(pfad)
        return pfad

    def aufraeumen(self):
        if self.pfad is None:
            return
        for pfad in self._eigene:
            try:
                pfad.unlink(missing_ok=True)
            except OSError as fehler:
                logger.error("Temporäre Datei nicht entfernt: %s (%s)",
                             pfad, type(fehler).__name__)
        try:
            self.pfad.rmdir()
        except OSError as fehler:
            logger.warning("Temporärer Ordner bleibt stehen: %s (%s)",
                           self.pfad, type(fehler).__name__)
        self.pfad = None

    def __exit__(self, *_ausnahme):
        self.aufraeumen()
        return False


def werkzeug_finden():
    if plattform.ist_windows():
        return WINDOWS_WERKZEUG
    for name in WERKZEUGE:
        if shutil.which(name):
            return name
    logger.error("Kein Aufnahmewerkzeug gefunden")
    raise KeinMikrofon("Kein Aufnahmewerkzeug gefunden (pw-record, parecord oder arecord).")


def _windows_starten(ziel):
    from kern import aufnahme_windows
    from kern import einstellungen
    wahl = einstellungen.zusatz_lesen("mikrofon", "")
    return aufnahme_windows.SounddeviceAufnahme(
        ziel, aufnahme_windows.geraet_waehlen(wahl) if wahl else None)


def _prozess_starten(befehl):
    if befehl and befehl[0] == WINDOWS_WERKZEUG:
        return _windows_starten(befehl[1])
    return subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)


def wav_pruefen(pfad):
    """Format prüfen und die Dauer in Sekunden liefern."""
    pfad = Path(pfad)
    if not pfad.is_file() or pfad.stat().st_size == 0:
        logger.error("Aufnahmewerkzeug hat keine Datei geschrieben")
        raise KeinMikrofon("Kein Mikrofon erreichbar, die Aufnahme ist leer geblieben.")
    try:
        with wave.open(str(pfad), "rb") as w:
            art = (w.getnchannels(), w.getsampwidth(), w.getframerate())
            anzahl = w.getnframes()
    except (wave.Error, EOFError) as fehler:
        logger.error("Aufnahme nicht lesbar (%s)", type(fehler).__name__)
        raise FalschesFormat("Die Aufnahme ist keine lesbare WAV-Datei.") from None
    if art != (KANAELE, BREITE, ABTASTRATE):
        logger.error("Aufnahme im falschen Format: %s", art)
        raise FalschesFormat("Die Aufnahme hat nicht 16 kHz, mono, 16 Bit.")
    if anzahl == 0:
        logger.error("Aufnahme ohne Proben")
        raise LeereAufnahme("Die Aufnahme ist leer.")
    return anzahl / ABTASTRATE


def aufnehmen(ziel, ende, *, hoechstens=HOECHSTDAUER, prozess_fabrik=None, werkzeug=None,
              beginn_melden=None):
    """Nach `ziel` aufnehmen, bis `ende()` wahr wird oder `hoechstens` Sekunden um sind.

    `prozess_fabrik` ist die Testattrappe für den Unterprozess.
    """
    ziel = Path(ziel)
    werkzeug = werkzeug or werkzeug_finden()
    starten = prozess_fabrik or _prozess_starten
    beginn = time.monotonic()
    try:
        befehl = ([WINDOWS_WERKZEUG, ziel] if werkzeug == WINDOWS_WERKZEUG
                  else WERKZEUGE[werkzeug](ziel))
        prozess = starten(befehl)
    except OSError as fehler:
        logger.error("%s nicht startbar (%s)", werkzeug, type(fehler).__name__)
        raise KeinMikrofon(getattr(fehler, "meldung",
                                   "Das Aufnahmewerkzeug lässt sich nicht starten.")) from None
    logger.info("Aufnahme gestartet mit %s", werkzeug)
    try:
        if beginn_melden is not None:
            beginn_melden(beginn)
        while not ende() and time.monotonic() - beginn < hoechstens:
            if prozess.poll() is not None:
                logger.error("%s vorzeitig beendet, Rückgabewert %s",
                             werkzeug, prozess.returncode)
                raise KeinMikrofon("Kein Mikrofon erreichbar.")
            time.sleep(TAKT)
    finally:
        _beenden(prozess, werkzeug)
    dauer = wav_pruefen(ziel)
    logger.info("Aufnahme beendet: %.2f s Audio, %d Bytes, Laufzeit %.2f s",
                dauer, ziel.stat().st_size, time.monotonic() - beginn)
    return ziel


def _beenden(prozess, werkzeug):
    """Mit SIGINT sauber beenden lassen, damit der WAV-Kopf stimmt; notfalls hart."""
    if prozess.poll() is not None:
        return
    try:
        prozess.send_signal(signal.SIGINT)
        prozess.wait(timeout=ENDE_WARTEN)
    except subprocess.TimeoutExpired:
        logger.error("%s reagiert nicht, wird hart beendet", werkzeug)
        prozess.kill()
        prozess.wait(timeout=ENDE_WARTEN)
    except ProcessLookupError:
        pass
