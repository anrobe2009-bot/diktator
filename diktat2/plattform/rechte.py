"""Dateirechte nur für den Besitzer. Linux: chmod 600/700. Windows: Profilordner + icacls."""

import logging
import os
import subprocess
from pathlib import Path

from . import ist_windows

logger = logging.getLogger("diktat2.plattform.rechte")


def fd_privat(fd):
    """Rechte 600 auf einer offenen Datei; Windows kennt das nicht, dort gilt der Ordner."""
    if ist_windows():
        return
    os.fchmod(fd, 0o600)


def pfad_privat(pfad, ordner=False, ausfuehrer=subprocess.run):
    """Nur der Besitzer darf lesen und schreiben.

    Unter Windows werden die geerbten Rechte entfernt und nur dem aktuellen Benutzer
    Vollzugriff gegeben (icacls). Scheitert das, bleibt die Datei im Benutzerprofil, das
    ohnehin nur dem Benutzer (und Administratoren) gehört; es wird nur protokolliert.
    """
    pfad = Path(pfad)
    if not ist_windows():
        os.chmod(pfad, 0o700 if ordner else 0o600)
        return True
    benutzer = os.environ.get("USERNAME", "").strip()
    if not benutzer or any(z in benutzer for z in '":;,|<>*?\r\n'):
        logger.warning("Benutzername für die Zugriffsrechte nicht verwendbar.")
        return False
    recht = "(OI)(CI)F" if ordner else "F"
    try:
        ergebnis = ausfuehrer(["icacls", str(pfad), "/inheritance:r", "/grant:r",
                               f"{benutzer}:{recht}"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=10, check=False)
        if ergebnis.returncode != 0:
            logger.warning("icacls meldet Code %s; Rechte bleiben die des Profils.",
                           ergebnis.returncode)
            return False
        return True
    except (OSError, subprocess.SubprocessError):
        logger.warning("icacls nicht ausführbar; Rechte bleiben die des Profils.")
        return False
