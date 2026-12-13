"""Ordner und Dateien je Plattform. Linux wie bisher, Windows im Benutzerprofil."""

import logging
import os
from pathlib import Path

from . import ist_windows

logger = logging.getLogger("diktat2.plattform.pfade")
ANWENDUNG = "Diktator"


def _umgebung(name, ersatz):
    wert = os.environ.get(name, "").strip()
    return Path(wert) if wert else ersatz


def konfig_ordner():
    """Privater Ordner für Schlüssel und Einstellungen des Nutzers."""
    if ist_windows():
        return _umgebung("APPDATA", Path.home() / "AppData" / "Roaming") / ANWENDUNG
    return Path.home() / ".config" / "diktator"


def daten_ordner():
    """Ordner für Protokolle und Merkdateien."""
    if ist_windows():
        return _umgebung("LOCALAPPDATA", Path.home() / "AppData" / "Local") / ANWENDUNG
    return Path.home() / ".local" / "share" / "diktat2"


def cache_ordner():
    """Ordner für Diagnose-Aufnahmen."""
    if ist_windows():
        return daten_ordner() / "cache"
    basis = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(basis) / "diktator"


def laufzeit_ordner():
    """Ordner für Stopp-Anfrage, PID-Datei und kurzlebige Arbeitsordner (Windows)."""
    return daten_ordner() / "laufzeit"


def einstellungen_datei(projekt_datei):
    """Unter Linux die Datei im Projekt, unter Windows eine beschreibbare im Profil."""
    if ist_windows():
        return konfig_ordner() / "einstellungen.json"
    return projekt_datei


def protokoll_datei():
    return daten_ordner() / "diktat2.log"
