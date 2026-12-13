"""Hauptschleife des Tonprozesses: Zeilen von der Standardeingabe lesen, Töne spielen.

Aufruf: python -m diktat2.taste | python -m diktat2.ton. Im Protokoll stehen
nur Ereignisart und Zeit, nie der Inhalt einer unbekannten Zeile.
Fehler kommen kurz auf die Fehlerausgabe, nie als Stacktrace.
"""

import logging
import math
import os
import shutil
import signal
import subprocess
import sys
import time

from kern import einstellungen
from kern.protokoll import protokoll_einrichten

from .klang import Klaenge, ausklang_aktiv as klang_ausklang
from .wiedergabe import WachStrom, werkzeug_suchen

logger = logging.getLogger("diktat2.ton.lauf")

ERFOLG = 0
FEHLER = 1
KEIN_WERKZEUG = 3
ABGEBROCHEN = 130


class Beendet(Exception):
    """Wird von SIGTERM ausgelöst, damit aufgeräumt werden kann."""


def _beim_beenden(signalnummer, rahmen):
    raise Beendet()


def laufen(zeilen, klaenge, wiedergabe, uhr):
    """Jede Zeile einem Ton zuordnen; ohne Wiedergabe (None) wird nur protokolliert."""
    for roh in zeilen:
        zeile = roh.strip()
        if not zeile:
            continue
        startzeit = None
        if zeile.startswith("START\t"):
            try:
                startzeit = float(zeile.split("\t", 1)[1])
                if not math.isfinite(startzeit) or startzeit < 0 or startzeit > uhr():
                    raise ValueError("Ungültiger Zeitpunkt")
            except ValueError:
                logger.warning("Ungültiger START-Zeitpunkt")
                continue
            zeile = "START"
        elif zeile == "START":
            startzeit = uhr()
        bekannt, wav = klaenge.fuer(zeile)
        if not bekannt:
            logger.info("UNBEKANNT t=%.3f", uhr())
            continue
        logger.info("%s t=%.3f", zeile, uhr())
        if wav is not None and wiedergabe is not None:
            if startzeit is None:
                wiedergabe.abspielen(wav)
            else:
                wiedergabe.abspielen(wav, startzeit=startzeit)


class _AusgangLeser:
    """Liest den gewählten Ton-Ausgang aus den Einstellungen, nur bei geänderter Datei neu."""

    def __init__(self, pfad=None):
        self._pfad = einstellungen.DATEI if pfad is None else pfad
        self._stand = None
        self._wert = ""

    def __call__(self):
        try:
            stand = self._pfad.stat().st_mtime_ns
        except OSError:
            stand = None
        if stand != self._stand:
            self._stand = stand
            self._wert = einstellungen.laden(self._pfad).ton_ausgang
        return self._wert


def _zeilen(eingabe):
    return iter(eingabe.readline, "")


def haupt(eingabe=None, popen=subprocess.Popen, suche=shutil.which, uhr=time.monotonic,
          umgebung=None, signale=True):
    """Einstieg; gibt den Rückgabewert des Prozesses zurück."""
    eingabe = eingabe if eingabe is not None else sys.stdin
    umgebung = os.environ if umgebung is None else umgebung
    wach = None
    wiedergabe = None
    try:
        try:
            protokoll_einrichten()
        except (OSError, ValueError):
            print("Fehler: Das Protokoll lässt sich nicht anlegen.", file=sys.stderr)
            return FEHLER
        if signale:
            signal.signal(signal.SIGTERM, _beim_beenden)

        def melden(text):
            print(f"Fehler: {text}", file=sys.stderr, flush=True)

        werkzeug = werkzeug_suchen(suche)
        if werkzeug is None:
            logger.error("Kein Wiedergabewerkzeug gefunden")
            melden("Kein Wiedergabewerkzeug (pw-play oder paplay) gefunden. Es bleibt still.")
        else:
            leser = _AusgangLeser()
            wach = wiedergabe = WachStrom(
                werkzeug, popen, melden, uhr, wach=umgebung.get("DIKTAT2_TON_WACH") != "0",
                rauschen=umgebung.get("DIKTAT2_TON_RAUSCHEN") != "0",
                nachlauf=klang_ausklang(umgebung), ziel=leser(), ziel_lesen=leser)
            if not wach.starten():
                return FEHLER
        laufen(_zeilen(eingabe), Klaenge(), wiedergabe, uhr)
        if wiedergabe is not None:
            wiedergabe.warten()
        if werkzeug is None:
            return KEIN_WERKZEUG
        return FEHLER if wiedergabe.fehlgeschlagen else ERFOLG
    except (KeyboardInterrupt, Beendet):
        return ABGEBROCHEN
    except Exception:
        logger.exception("Tonprozess abgestürzt")
        print("Fehler: Der Tonprozess ist unerwartet beendet.", file=sys.stderr)
        return FEHLER
    finally:
        if wach is not None:
            wach.beenden()
