"""Vorhandene Ausgabegeräte (nur lesend, über pactl) für die Auswahl der Tonausgabe."""

import json
import logging
import subprocess

import plattform

logger = logging.getLogger("diktat2.ausgaenge")


def liste(run=subprocess.run):
    """[(Gerätename, Beschreibung)] der Ausgänge; leer, wenn pactl fehlt oder scheitert."""
    if plattform.ist_windows():
        return []        # Unter Windows gilt immer das Standardgerät (winsound)
    try:
        antwort = run(["pactl", "--format=json", "list", "sinks"], capture_output=True,
                      text=True, timeout=3, check=False)
        if antwort.returncode == 0:
            return [(eintrag["name"], eintrag.get("description") or eintrag["name"])
                    for eintrag in json.loads(antwort.stdout) if eintrag.get("name")]
        kurz = run(["pactl", "list", "short", "sinks"], capture_output=True, text=True,
                   timeout=3, check=False)
        zeilen = [z.split("\t") for z in kurz.stdout.splitlines() if z.strip()]
        return [(z[1], z[1]) for z in zeilen if len(z) > 1]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        logger.exception("Ausgabegeräte nicht lesbar")
        return []
