"""Hauptschleife des Tastenprozesses: Quelle lesen, Maschine füttern, Zeilen ausgeben.

Auf die Standardausgabe kommt je Ereignis genau eine Zeile (START, STOPP,
UMSCHALTEN). Meldungen an den Nutzer gehen kurz auf die Fehlerausgabe. Im
Protokoll stehen nur diese Zustände mit Zeit, nie die gedrückten Tasten.
"""

import logging
import sys
import time

from kern import tastenbelegung
from kern.protokoll import protokoll_einrichten

from .quelle import QuelleEnde, QuelleFehler, XInputQuelle
from .zustand import Tastenmaschine

logger = logging.getLogger("diktat2.taste.lauf")

ERFOLG = 0
FEHLER = 1
KEIN_BILDSCHIRM = 3
ABGEBROCHEN = 130


def laufen(quelle, maschine, uhr, ausgabe):
    """Läuft, bis die Quelle endet; Fehler der Quelle gehen nach oben."""
    def melden(ereignisse):
        for ereignis in ereignisse:
            logger.info("%s t=%.3f", ereignis, uhr())
            ausgabe(ereignis)

    while True:
        try:
            eintrag = quelle.ereignis(maschine.naechste_frist())
        except QuelleEnde:
            return
        if eintrag is None:
            melden(maschine.pruefen())
        else:
            art, gedrueckt, kennung = eintrag
            melden(maschine.taste(art, gedrueckt, kennung))


def _ausgeben(zeile):
    print(zeile, flush=True)


def haupt(quelle_fabrik=None, uhr=time.monotonic, ausgabe=_ausgeben, belegung=None):
    """Einstieg; gibt den Rückgabewert des Prozesses zurück.

    `belegung` ist die Diktiertaste (Voreinstellung Strg+Umschalt); der Einstieg des
    Prozesses reicht die gespeicherte Belegung herein, Tests bleiben bei der Voreinstellung.
    """
    belegung = belegung or tastenbelegung.standard()
    if quelle_fabrik is None:
        def quelle_fabrik():
            return XInputQuelle(belegung)
    try:
        try:
            protokoll_einrichten()
        except (OSError, ValueError):
            print("Fehler: Das Protokoll lässt sich nicht anlegen.", file=sys.stderr)
            return FEHLER
        try:
            quelle = quelle_fabrik()
        except QuelleFehler as fehler:
            logger.error("Quelle nicht nutzbar: %s", fehler)
            print(f"Fehler: {fehler}", file=sys.stderr)
            return KEIN_BILDSCHIRM
        try:
            laufen(quelle, Tastenmaschine(uhr, kombination=belegung.kombination), uhr, ausgabe)
        except QuelleFehler as fehler:
            logger.error("Quelle ausgefallen: %s", fehler)
            print(f"Fehler: {fehler}", file=sys.stderr)
            return FEHLER
        finally:
            quelle.schliessen()
        return ERFOLG
    except KeyboardInterrupt:
        return ABGEBROCHEN
    except BrokenPipeError:
        logger.error("Ausgabe geschlossen")
        return FEHLER
    except Exception:
        logger.exception("Tastenprozess abgestürzt")
        print("Fehler: Der Tastenprozess ist unerwartet beendet.", file=sys.stderr)
        return FEHLER
