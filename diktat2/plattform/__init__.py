"""Plattform-Schicht: alle Unterschiede zwischen Linux und Windows an einer Stelle.

Der Kern fragt hier nach Pfaden, Rechten, Ansagen und Hinweisen. Unter Linux bleibt
jedes Verhalten wie bisher. Die Windows-Teile laden ihre Systembibliotheken erst beim
Gebrauch (ctypes, winsound, sounddevice), damit alles unter Linux importierbar und mit
Attrappen testbar bleibt.
"""

import logging
import sys

logger = logging.getLogger("diktat2.plattform")


def ist_windows():
    """Wahr unter Windows. Tests ersetzen diese Funktion, um Windows-Wege zu prüfen."""
    return sys.platform == "win32"


def ist_gepackt():
    """Wahr im PyInstaller-Paket (Windows und Linux); der Quelltextbetrieb bleibt unverändert."""
    return bool(getattr(sys, "frozen", False))


def name():
    return "windows" if ist_windows() else "linux"


def programm_befehl(*argumente):
    """Befehlszeile, die den Diktator mit den Argumenten startet (Python oder gepackte Exe)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *argumente]
    return [sys.executable, "-m", "diktat2", *argumente]
