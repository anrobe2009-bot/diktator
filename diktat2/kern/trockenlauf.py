"""Selbstprüfung des gepackten Programms ohne Mikrofon, Taste und Fenster.

`Diktator.exe --trockenlauf [--ausgabe DATEI]` schreibt eine Zeile je Prüfung und liefert 0,
wenn alles in Ordnung ist. Der Bau-Workflow nutzt das nach dem Entpacken und nach der Installation.
"""

import importlib
import logging
from pathlib import Path

from kern import paketpruefung
from steuern import VERSION_TEXT

logger = logging.getLogger("diktat2.trockenlauf")
BIBLIOTHEKEN = ("numpy", "faster_whisper", "ctranslate2", "sounddevice", "PySide6.QtWidgets")
DATEIEN = ("woerter.txt", "einstellungen.qss", "haken.svg", "ton/klaenge/start.wav",
           "ton/klaenge/fertig.wav")


def pruefungen(basis=None, modelle=None):
    """Liefert eine Liste von (Name, ok, Text); `basis` ist der Ordner der Programmdaten."""
    ergebnis = [("Version", True, VERSION_TEXT)]
    basis = Path(basis) if basis is not None else paketpruefung.paket_basis()
    for name in BIBLIOTHEKEN:
        try:
            importlib.import_module(name)
            ergebnis.append((name, True, "ladbar"))
        except Exception as fehler:       # jede Art von Ladefehler zählt
            logger.error("Bibliothek %s nicht ladbar (%s)", name, type(fehler).__name__)
            ergebnis.append((name, False, f"nicht ladbar ({type(fehler).__name__})"))
    daten = [basis / d for d in DATEIEN]
    if not all(p.is_file() for p in daten):
        daten = [p for p in (Path(__file__).resolve().parents[1] / d for d in DATEIEN)]
    for pfad in daten:
        ergebnis.append((pfad.name, pfad.is_file(), "vorhanden" if pfad.is_file() else "fehlt"))
    try:
        ordner = paketpruefung.pruefen(basis=modelle)
        ergebnis.append(("Modell", True, f"{ordner.name} geprüft (Größe und SHA-256)"))
    except paketpruefung.PaketFehler as fehler:
        ergebnis.append(("Modell", False, str(fehler)))
    return ergebnis


def ausfuehren(ausgabe=None, basis=None, modelle=None):
    ergebnis = pruefungen(basis, modelle)
    zeilen = [f"{'ok' if ok else 'FEHLER'} {name}: {text}" for name, ok, text in ergebnis]
    alles = all(ok for _name, ok, _text in ergebnis)
    zeilen.append("Trockenlauf bestanden" if alles else "Trockenlauf FEHLGESCHLAGEN")
    text = "\n".join(zeilen) + "\n"
    if ausgabe:
        Path(ausgabe).write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0 if alles else 1
