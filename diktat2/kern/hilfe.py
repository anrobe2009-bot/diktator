"""Kurzer Hilfetext für das Einstellungsfenster und die Merkdatei „Hilfe schon angesagt“."""

import logging
import os
from pathlib import Path

from plattform import pfade

logger = logging.getLogger("diktat2.hilfe")

HILFE_TEXT = (
    "Hilfe: Mit Tab geht es durch die Elemente, mit Umschalt plus Tab zurück. "
    "Mit Strg plus Tab wechseln Sie den Reiter. Alt plus der unterstrichene Buchstabe "
    "springt zu einem Element. Mit Escape schließen Sie das Fenster, bei ungespeicherten "
    "Änderungen kommt eine Rückfrage. F1 wiederholt diese Hilfe. "
    "Die Taste zum Diktieren stellen Sie im Reiter Diktiertaste ein. "
    "Meldungen stehen im Feld Status, das Sie mit Tab erreichen."
)


def datei():
    vorgabe = os.environ.get("DIKTAT2_HILFE_DATEI")
    return (Path(vorgabe).expanduser() if vorgabe
            else pfade.daten_ordner() / "hilfe_gesehen")


def erster_start(pfad=None):
    """Wahr genau einmal: beim ersten Öffnen ohne Merkdatei. Danach legt es die Datei an."""
    pfad = Path(datei() if pfad is None else pfad)
    if pfad.exists():
        return False
    try:
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text("1\n", encoding="utf-8")
    except OSError:
        logger.exception("Merkdatei für die Hilfe konnte nicht geschrieben werden.")
        return False   # lieber nie ansagen als bei jedem Öffnen
    return True
