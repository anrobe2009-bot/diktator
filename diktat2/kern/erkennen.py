"""Spracherkennung mit faster-whisper: eine WAV-Datei wird zu deutschem Text.

Aufruf: python -m kern.erkennen datei.wav --modell medium
Kein Mikrofon, kein Fenster, kein Qt. Jedes Modell wird einmal geladen.
"""

import argparse
import json
import logging
import math
import os
import sys
import threading
import time
import unicodedata
import wave
from pathlib import Path

from kern import paketpruefung
from kern.einstellungen import STANDARD
from kern.protokoll import protokoll_einrichten
from plattform import pfade

logger = logging.getLogger("diktat2.erkennen")

MODELLNAME = "turbo"  # Standard, gemessen am genauesten (siehe tests/test_genauigkeit.py)
MODELLE = ("tiny", "base", "small", "medium", "turbo")
# Ein Satz je Modell für die Einstellungen (Messung: 12 Testsätze, Wortfehler mit Ziffern).
BESCHREIBUNG = {
    "tiny": "sehr schnell, aber ungenau; muss erst lokal bereitliegen",
    "base": "sehr schnell, ungenau (rund 19 % Wortfehler)",
    "small": "schnell, ordentlich (rund 9 % Wortfehler, etwa 1 s)",
    "medium": "genau (rund 8 % Wortfehler, etwa 3 s)",
    "turbo": "am genauesten (rund 5 % Wortfehler, etwa 5 s)",
}
# Modelle, deren lokaler Name nicht dem faster-whisper-Kurznamen entspricht.
MODELL_QUELLEN = {"turbo": "deepdml/faster-whisper-large-v3-turbo-ct2"}
BEAM_BREITE = 1  # gemessen: Beam 5 war bei keinem Modell messbar besser
PROJEKT = Path(__file__).resolve().parents[1]
EINSTELLUNGEN_DATEI = pfade.einstellungen_datei(PROJEKT / "einstellungen.json")
WOERTER_DATEI = PROJEKT / "woerter.txt"
RECHENART = "int8"
ABTASTRATE = 16000
STILLE_SCHWELLE = 0.005  # Spitzenwert (0..1), darunter gilt die Aufnahme als leer
MINDESTDAUER = 0.250  # Nutzaufnahme nach dem Entfernen des Starttons
ZIEL_SPITZE = 0.7  # leise Aufnahmen werden auf diese Spitze angehoben
ANHEBEN_UNTER = 0.3  # nur Aufnahmen mit kleinerer Spitze werden verstärkt
MAX_VERSTAERKUNG_DB = 18.0
BEGRENZER = 0.95  # nie darüber, kein Übersteuern
RAUSCH_EFFEKTIV = 0.003  # lautester 20-ms-Block darunter: nur Rauschen, nicht verstärken
MINDEST_SIGNALDAUER = 0.100  # Energie über der Schwelle, in 20-ms-Blöcken

_modelle = {}


def modell_quelle(modellname):
    """Ein mitgeliefertes Modell (Ordner `modelle/<name>` oder DIKTAT2_MODELL_ORDNER) hat Vorrang."""
    ordner = paketpruefung.modell_unterordner(modellname)
    if ordner is not None:
        return str(ordner)
    return MODELL_QUELLEN.get(modellname, modellname)


def modell_vorhanden(modellname):
    """Wahr, wenn das Modell ohne Netz ladbar wäre (mitgeliefert oder im lokalen Cache)."""
    quelle = modell_quelle(modellname)
    if Path(quelle).is_dir():
        return True
    try:
        from faster_whisper.utils import download_model
        download_model(quelle, local_files_only=True)
        return True
    except Exception:
        return False
_modell_sperre = threading.Lock()


class ErkennungsFehler(Exception):
    """Grundklasse; die Meldung ist ein ruhiger deutscher Satz."""


class DateiFehlt(ErkennungsFehler):
    pass


class FalschesFormat(ErkennungsFehler):
    pass


class LeereAufnahme(ErkennungsFehler):
    pass


class ModellFehlt(ErkennungsFehler):
    pass


class UnbekanntesModell(ErkennungsFehler):
    pass


class WortlistenFehler(ErkennungsFehler):
    pass


class EinstellungsFehler(ErkennungsFehler):
    pass


def modell_pruefen(modellname):
    if modellname not in MODELLE:
        logger.error("Unbekanntes Modell; erlaubt sind %s", ", ".join(MODELLE))
        raise UnbekanntesModell("Bitte tiny, base, small, medium oder turbo als Modell wählen.")
    return modellname


def einstellungen_laden(pfad=None):
    """Projekteinstellung lesen, ohne Dateien anzulegen oder zu verändern."""
    try:
        einstellungen = json.loads(Path(
            EINSTELLUNGEN_DATEI if pfad is None else pfad).read_text(encoding="utf-8"))
        if not isinstance(einstellungen, dict):
            raise ValueError("Objekt erwartet")
    except (OSError, ValueError) as fehler:
        if pfad is None and isinstance(fehler, FileNotFoundError):
            return STANDARD.modell
        logger.error("Einstellungen nicht lesbar (%s)", type(fehler).__name__)
        raise EinstellungsFehler("Die Einstellungen sind nicht lesbar.") from None
    return modell_pruefen(einstellungen.get("modell", MODELLNAME))


def woerter_laden(pfad=None):
    """Zeilen bereinigen; keine Kommentare, Steuerzeichen oder reinen Zahlen."""
    try:
        zeilen = Path(WOERTER_DATEI if pfad is None else pfad).read_text(
            encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as fehler:
        logger.error("Wortliste nicht lesbar (%s)", type(fehler).__name__)
        raise WortlistenFehler("Die Wortliste fehlt oder ist nicht lesbar.") from None
    woerter = []
    gesehen = set()
    for zeile in zeilen:
        wort = unicodedata.normalize("NFC", zeile.strip())
        if (not wort or len(wort) > 100 or wort.startswith("#")
                or not any(zeichen.isalpha() for zeichen in wort)
                or any(not (zeichen.isalnum() or zeichen in " .'-’–") for zeichen in wort)):
            continue
        wort = " ".join(wort.split())
        vergleich = wort.casefold()
        if vergleich not in gesehen:
            gesehen.add(vergleich)
            woerter.append(wort)
    logger.info("Wortliste geladen: %d Wörter, %d Zeilen verworfen",
                len(woerter), len(zeilen) - len(woerter))
    return woerter


def modell_laden(modellname=MODELLNAME):
    """Je Modell einmal laden (lokal, ohne Netz), auch bei parallelen Aufrufen."""
    modell_pruefen(modellname)
    beginn = time.monotonic()
    with _modell_sperre:
        try:
            if modellname not in _modelle:
                from faster_whisper import WhisperModel
                _modelle[modellname] = WhisperModel(
                    modell_quelle(modellname), device="cpu", compute_type=RECHENART,
                    local_files_only=True)
            return _modelle[modellname]
        except Exception as fehler:
            logger.error("Modell %s konnte nicht geladen werden (%s)",
                         modellname, type(fehler).__name__)
            raise ModellFehlt(
                f"Das Erkennungsmodell {modellname} ist lokal nicht ladbar.") from None
        finally:
            logger.info("Modell %s (%s): Ladezeit %.2f s, verfügbar: %s",
                        modellname, RECHENART, time.monotonic() - beginn,
                        modellname in _modelle)


def aufnahme_lesen(pfad, *, anfang_verwerfen=0.0):
    """WAV prüfen (16 kHz, mono, 16 Bit) und als float32-Feld (-1..1) liefern."""
    import numpy as np
    datei = Path(pfad)
    if not datei.is_file():
        logger.error("Datei fehlt: %s", datei)
        raise DateiFehlt(f"Die Datei {datei} gibt es nicht.")
    try:
        with wave.open(str(datei), "rb") as w:
            kanaele, breite, rate, anzahl = (
                w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes())
            if (kanaele, breite, rate) != (1, 2, ABTASTRATE):
                raise FalschesFormat(
                    f"Erwartet 16 kHz, mono, 16 Bit; gefunden {rate} Hz, "
                    f"{kanaele} Kanal/Kanäle, {breite * 8} Bit.")
            roh = w.readframes(anzahl)
    except (wave.Error, EOFError) as fehler:
        logger.error("Keine lesbare WAV-Datei: %s (%s)", datei, fehler)
        raise FalschesFormat(f"{datei.name} ist keine lesbare WAV-Datei.") from fehler
    except FalschesFormat as fehler:
        logger.error("%s: %s", datei, fehler)
        raise
    daten = np.frombuffer(roh, dtype="<i2").astype(np.float32) / 32768.0
    if not 0 <= anfang_verwerfen <= 600:
        raise ValueError("Ungültige Anfangssperre")
    schnitt = min(round(anfang_verwerfen * ABTASTRATE), len(daten))
    anfang = daten[:schnitt]
    daten = daten[schnitt:]
    block = round(0.020 * ABTASTRATE)
    signalproben = 0
    for beginn in range(0, len(daten), block):
        stueck = daten[beginn:beginn + block]
        if float(np.sqrt(np.mean(stueck ** 2))) >= STILLE_SCHWELLE:
            signalproben += len(stueck)
    logger.info("Audioprüfung: verworfen %.3f s, Anfangsspitze %.4f, "
                "Rest %.3f s, Restspitze %.4f, Signal %.3f s",
                schnitt / ABTASTRATE, float(np.max(np.abs(anfang))) if anfang.size else 0,
                len(daten) / ABTASTRATE, float(np.max(np.abs(daten))) if daten.size else 0,
                signalproben / ABTASTRATE)
    if (len(daten) / ABTASTRATE < MINDESTDAUER
            or signalproben / ABTASTRATE < MINDEST_SIGNALDAUER):
        logger.error("Leere Aufnahme: %s", datei)
        raise LeereAufnahme("Die Aufnahme ist leer, still oder zu kurz.")
    return daten


def pegel_normalisieren(daten):
    """Leise Sprache anheben (Spitze < 0,3 auf 0,7, höchstens +18 dB, Begrenzer 0,95).

    Liefert (neue Daten, Verstärkung in dB). Nur Rauschen wird nie verstärkt.
    Das Protokoll nennt nur Pegelwerte, nie Text.
    """
    import numpy as np
    spitze = float(np.max(np.abs(daten))) if daten.size else 0.0
    effektiv = float(np.sqrt(np.mean(daten ** 2))) if daten.size else 0.0
    block = round(0.020 * ABTASTRATE)
    laut = max((float(np.sqrt(np.mean(daten[i:i + block] ** 2)))
                for i in range(0, len(daten), block)), default=0.0)
    db = 0.0
    neu = daten
    if spitze > 0 and laut >= RAUSCH_EFFEKTIV and spitze < ANHEBEN_UNTER:
        faktor = min(ZIEL_SPITZE / spitze, 10 ** (MAX_VERSTAERKUNG_DB / 20))
        neu = np.clip(daten * faktor, -BEGRENZER, BEGRENZER).astype(np.float32)
        db = 20 * math.log10(faktor)
    elif spitze > 0 and laut < RAUSCH_EFFEKTIV:
        logger.info("Pegel: nur Rauschen (lautester Block %.5f), nicht verstärkt", laut)
    logger.info("Pegel: Spitze %.4f -> %.4f, Effektivwert %.5f -> %.5f, Verstärkung %.1f dB",
                spitze, float(np.max(np.abs(neu))) if neu.size else 0.0, effektiv,
                float(np.sqrt(np.mean(neu ** 2))) if neu.size else 0.0, db)
    return neu, db


def erkennen(pfad, modell=None, *, modellname=None, wortliste=None,
             einstellungen=None, anfang_verwerfen=0.0, vad_filter=False,
             mit_wortliste=True) -> str:
    """Parameter hat Vorrang vor Projekteinstellung; `modell` ist die Testattrappe."""
    protokoll_einrichten()
    modellname = (einstellungen_laden(einstellungen) if modellname is None
                  else modell_pruefen(modellname))
    hinweistext = (", ".join(woerter_laden(wortliste)) or None) if mit_wortliste else None
    daten = aufnahme_lesen(pfad, anfang_verwerfen=anfang_verwerfen)
    daten, _verstaerkung = pegel_normalisieren(daten)
    if modell is None:
        modell = modell_laden(modellname)
    beginn = time.monotonic()
    try:
        abschnitte, _info = modell.transcribe(daten, language="de", beam_size=BEAM_BREITE,
                                              vad_filter=vad_filter, initial_prompt=hinweistext)
        text = " ".join(a.text.strip() for a in abschnitte).strip()
    except Exception as fehler:
        logger.error("Erkennung fehlgeschlagen (%s)", type(fehler).__name__)
        raise ErkennungsFehler("Die Erkennung ist fehlgeschlagen.") from None
    finally:
        logger.info("Erkannt in %.2f s, Modell %s, %.1f s Audio",
                    time.monotonic() - beginn, modellname, len(daten) / ABTASTRATE)
    if not text:
        raise LeereAufnahme("Es wurde keine Sprache erkannt.")
    return text


def haupt(argumente=None) -> int:
    argumente = sys.argv[1:] if argumente is None else argumente
    protokoll_einrichten()
    parser = argparse.ArgumentParser(description="Lokale Spracherkennung ohne Fenster")
    parser.add_argument("datei")
    parser.add_argument("--modell", dest="modellname")
    parser.add_argument("--wortliste")
    parser.add_argument("--einstellungen")
    try:
        auswahl = parser.parse_args(argumente)
    except SystemExit as ende:
        return ende.code
    try:
        print(erkennen(auswahl.datei, modellname=auswahl.modellname,
                       wortliste=auswahl.wortliste, einstellungen=auswahl.einstellungen))
        return 0
    except ErkennungsFehler as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1
    except Exception:
        logger.exception("Unerwarteter Fehler")
        print("Fehler: unerwartet, Einzelheiten im Protokoll.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(haupt())
