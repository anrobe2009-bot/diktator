"""Optionale Diagnose (Standard AUS): letzte 5 Aufnahmen samt Rohtext, nur lokal.

Einschalten: in einstellungen.json "diagnose": true. Ablage: ~/.cache/diktator/diagnose/
(Ordner 700, Dateien 600). Alles, was älter als 24 Stunden ist, wird gelöscht.
Nichts verlässt den Rechner; Fehler hier stören nie das Diktat.
"""

import json
import logging
import os
import shutil
import time
from pathlib import Path

from plattform import pfade

logger = logging.getLogger("diktat2.diagnose")

ANZAHL = 5
HOECHSTALTER = 24 * 3600


def ordner() -> Path:
    return pfade.cache_ordner() / "diagnose"


def aktiv(einstellungen_datei) -> bool:
    try:
        daten = json.loads(Path(einstellungen_datei).read_text(encoding="utf-8"))
        return isinstance(daten, dict) and daten.get("diagnose") is True
    except (OSError, ValueError):
        return False


def aufraeumen(ziel: Path, jetzt=None) -> None:
    jetzt = time.time() if jetzt is None else jetzt
    paare = sorted(ziel.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
    for index, wav in enumerate(paare):
        if index >= ANZAHL or jetzt - wav.stat().st_mtime > HOECHSTALTER:
            wav.unlink(missing_ok=True)
            wav.with_suffix(".txt").unlink(missing_ok=True)
    for text in ziel.glob("*.txt"):
        if not text.with_suffix(".wav").exists():
            text.unlink(missing_ok=True)


def sichern(wav, rohtext, einstellungen_datei, ziel=None) -> bool:
    """Nur bei eingeschalteter Diagnose; liefert False, wenn nichts gespeichert wurde."""
    try:
        if not aktiv(einstellungen_datei):
            return False
        ziel = ordner() if ziel is None else Path(ziel)
        ziel.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(ziel, 0o700)
        name = time.strftime("%Y-%m-%d_%H-%M-%S")
        wav_ziel = ziel / f"{name}.wav"
        shutil.copyfile(wav, wav_ziel)
        os.chmod(wav_ziel, 0o600)
        text_ziel = wav_ziel.with_suffix(".txt")
        fd = os.open(text_ziel, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as datei:
            datei.write(rohtext + "\n")
        aufraeumen(ziel)
        logger.info("Diagnose gespeichert (%d Zeichen)", len(rohtext))
        return True
    except Exception as fehler:
        logger.error("Diagnose nicht gespeichert (%s)", type(fehler).__name__)
        return False
