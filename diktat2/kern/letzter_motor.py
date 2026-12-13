"""Merkt sich, womit zuletzt wirklich geschrieben wurde, und baut Anzeige und Ansage.

Die Datei enthält nur Anbieter, Modell, Rückfallgrund und Zeit, nie einen Schlüssel.
"""

import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import plattform
from plattform import ansage, pfade, rechte

logger = logging.getLogger("diktat2.letzter_motor")
WERKZEUGE = ("spd-say", "espeak-ng")
ANBIETER = ("openrouter", "openai", "whisper-lokal")
KI_NAMEN = {"openrouter": "OpenRouter", "openai": "OpenAI"}


def datei():
    vorgabe = os.environ.get("DIKTAT2_MOTOR_DATEI")
    return (Path(vorgabe).expanduser() if vorgabe
            else pfade.daten_ordner() / "letzter_motor.json")


def schreiben(anbieter, modell, grund=""):
    """Zustand ablegen (Rechte 600). Fehler brechen das Diktat nie ab."""
    zustand = {"anbieter": anbieter, "modell": str(modell), "grund": str(grund),
               "zeit": time.time()}
    try:
        ziel = datei()
        ziel.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=ziel.parent,
                                         delete=False) as zwischen:
            rechte.fd_privat(zwischen.fileno())
            json.dump(zustand, zwischen)
        Path(zwischen.name).replace(ziel)
    except OSError:
        logger.exception("Letzter Motor konnte nicht gespeichert werden.")
        return
    logger.info("Letzter Motor: %s, Modell %s%s.", anbieter, modell,
                f", Rückfall: {grund}" if grund else "")


def lesen():
    """Zustand oder None, wenn noch nichts diktiert wurde oder die Datei unlesbar ist."""
    try:
        daten = json.loads(datei().read_text(encoding="utf-8"))
        if daten.get("anbieter") in ANBIETER:
            return {"anbieter": daten["anbieter"], "modell": str(daten.get("modell", "")),
                    "grund": str(daten.get("grund", ""))}
    except FileNotFoundError:
        return None
    except (OSError, ValueError, AttributeError):
        logger.warning("Letzter Motor unlesbar.")
    return None


def anzeige(zustand):
    """Dict mit text, art ('ki', 'lokal', 'rueckfall', 'leer'), form und hinweis.

    Die Art wird immer auch als Text und Zeichenform geliefert, nie nur als Farbe.
    """
    if not zustand:
        return {"text": "Noch nicht diktiert", "art": "leer", "form": "○", "hinweis": ""}
    anbieter, modell = zustand["anbieter"], zustand["modell"]
    if anbieter in KI_NAMEN:
        zusatz = f" {modell}" if anbieter == "openai" and modell else ""
        return {"text": f"KI: {KI_NAMEN[anbieter]}{zusatz}", "art": "ki",
                "form": "◆", "hinweis": ""}
    text = f"Lokal: Whisper {modell}".rstrip()
    if zustand["grund"]:
        return {"text": text, "art": "rueckfall", "form": "▲",
                "hinweis": f"Rückfall auf lokal, weil: {zustand['grund']}"}
    return {"text": text, "art": "lokal", "form": "■", "hinweis": ""}


def ansage_text(zustand):
    if not zustand:
        return "Es wurde noch nicht diktiert."
    a = anzeige(zustand)
    art = a["art"]
    if art == "ki":
        satz = f"Zuletzt mit KI geschrieben, {a['text'].removeprefix('KI: ')}."
    else:
        satz = f"Zuletzt lokal geschrieben, Whisper {zustand['modell']}."
    if a["hinweis"]:
        satz += f" {a['hinweis']}."
    return satz


def ansagen(text, suche=shutil.which, popen=subprocess.Popen):
    """Spricht den festen Text; ohne Sprachwerkzeug bleibt es still."""
    if plattform.ist_windows():
        return ansage.sprechen(text) != "keine"
    for name in WERKZEUGE:
        if suche(name):
            try:
                popen([name, text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                logger.exception("Ansage des Motors fehlgeschlagen.")
                return False
            return True
    logger.warning("Kein Sprachwerkzeug für die Motoransage gefunden.")
    return False
