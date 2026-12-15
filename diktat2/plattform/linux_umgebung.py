"""Saubere Umgebung für Systemprogramme im gepackten Linux-Paket.

Der PyInstaller-Starter stellt `LD_LIBRARY_PATH` auf die mitgelieferten Bibliotheken
(`_internal`). Erbte xclip, xdotool oder pw-play das, würden sie unpassende eigene
Bibliotheken laden und abstürzen. Hier bekommen alle Unterprozesse die ursprüngliche
Umgebung zurück, die der Starter in `LD_LIBRARY_PATH_ORIG` gesichert hat. Das eigene
Programm behält seine Bibliotheken. Im Quelltextbetrieb tut `installieren()` nichts.
"""

import logging
import os
import subprocess
import sys

logger = logging.getLogger("diktat2.plattform.linux_umgebung")
_installiert = []


def bereinigt(umgebung):
    """Kopie der Umgebung ohne die Bibliothekspfade des Starters."""
    neu = dict(umgebung)
    if "LD_LIBRARY_PATH_ORIG" in neu:
        urspruenglich = neu.pop("LD_LIBRARY_PATH_ORIG")
        if urspruenglich:
            neu["LD_LIBRARY_PATH"] = urspruenglich
        else:
            neu.pop("LD_LIBRARY_PATH", None)
    else:
        neu.pop("LD_LIBRARY_PATH", None)
    return neu


def installieren(gepackt=None):
    """Ersetzt `subprocess.Popen` einmalig durch eine Fassung mit bereinigter Umgebung.

    Muss vor dem Import der anderen Module laufen, weil manche `subprocess.Popen` als
    Vorgabewert binden. Gibt True zurück, wenn der Austausch erfolgt ist.
    """
    gepackt = bool(getattr(sys, "frozen", False)) if gepackt is None else gepackt
    if not gepackt or not sys.platform.startswith("linux") or _installiert:
        return False
    original = subprocess.Popen

    class BereinigtesPopen(original):
        def __init__(self, *args, env=None, **kwargs):
            super().__init__(*args, env=bereinigt(os.environ if env is None else env), **kwargs)

    subprocess.Popen = BereinigtesPopen
    _installiert.append(original)
    logger.info("Unterprozesse starten mit der Umgebung des Systems")
    return True
