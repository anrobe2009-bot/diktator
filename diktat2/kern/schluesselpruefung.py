"""Ein Feld für beliebige API-Schlüssel: erkennen, prüfen, testen, sicher ablegen.

Schlüssel gehen nur über stdin an curl und nur an den Host des erkannten
Anbieters. Sie stehen nie im Protokoll, in Meldungen oder in Fehlertexten.
"""

import io
import logging
import math
import os
import re
import struct
import subprocess
import wave
from typing import NamedTuple, Optional

import plattform
from kern import http_windows
from kern import schluessel as ablage
from kern import schluesselmuster as muster

logger = logging.getLogger("diktat2.schluesselpruefung")

FRIST = 10
# Erkennungstest: Pfad, Modell und Sprachfeld je genutztem Anbieter.
ERKENNUNG = {
    "openrouter": ("/api/v1/audio/transcriptions", "microsoft/mai-transcribe-2", "language"),
    "openai": ("/v1/audio/transcriptions", "gpt-4o-mini-transcribe", "language"),
}

# Ergebnisstufen
FUNKTIONIERT = "funktioniert"
OHNE_GUTHABEN = "ohne_guthaben"
UNGUELTIG = "ungueltig"
NETZ = "netz"
NICHT_GENUTZT = "nicht_genutzt"
FORMAT = "format"
GUTE_STUFEN = (FUNKTIONIERT, OHNE_GUTHABEN, NICHT_GENUTZT)


class Ergebnis(NamedTuple):
    stufe: str
    satz: str
    anbieter: Optional[str] = None
    gespeichert: bool = False
    ersetzen_noetig: bool = False
    schluessel: str = ""  # nur intern für „Ersetzen“, nie anzeigen

    @property
    def gut(self):
        return self.stufe in GUTE_STUFEN


def teilen(text):
    """Zerlegt eingefügten Text in einzelne Schlüssel (Leerraum, Komma, Semikolon)."""
    ergebnis = []
    for teil in re.split(r"[\s,;]+", text or ""):
        teil = teil.strip("\"'`<>()[]{}")
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.+", teil):
            teil = teil.split("=", 1)[1].strip("\"'`")
        if teil.lower() == "bearer" or not teil:
            continue
        if teil not in ergebnis:
            ergebnis.append(teil)
    return ergebnis


def endung(schluessel):
    return schluessel[-4:]


def _kopf(anbieter, schluessel):
    art = anbieter.kopf
    if art == "bearer":
        return [f"Authorization: Bearer {schluessel}"]
    if art == "anthropic":
        return [f"x-api-key: {schluessel}", "anthropic-version: 2023-06-01"]
    if art == "google":
        return [f"x-goog-api-key: {schluessel}"]
    return [f"xi-api-key: {schluessel}" if anbieter.kennung == "elevenlabs"
            else f"x-api-key: {schluessel}"]


def _http(anbieter, schluessel, pfad, formular, daten):
    """Windows: Status oder None, ohne curl; der Schlüssel bleibt im Kopf der Anfrage."""
    kopf = dict(zeile.split(": ", 1) for zeile in _kopf(anbieter, schluessel))
    typ = koerper = None
    if daten is not None:
        typ, koerper = http_windows.formular(
            [feld.split("=", 1) for feld in formular],
            ("file", "test.wav", "audio/wav", daten))
    try:
        status, _antwort = http_windows.senden(anbieter.host, pfad, kopf, typ, koerper, FRIST)
    except OSError:
        logger.warning("Schlüsselabfrage bei %s ohne Antwort.", anbieter.name)
        return None
    return status or None


def _curl(anbieter, schluessel, pfad, *, formular=(), datei=None, daten=None):
    """Liefert den HTTP-Status oder None bei Netzfehlern. Ziel ist immer anbieter.host."""
    if not muster.PLAUSIBEL.fullmatch(schluessel):
        return None
    if plattform.ist_windows():
        return _http(anbieter, schluessel, pfad, formular, daten)
    url = f"https://{anbieter.host}{pfad}"
    befehl = ["curl", "--disable", "--config", "-", "--silent", "--proto", "=https",
              "--max-time", str(FRIST), "--max-filesize", "4000000",
              "--output", "/dev/null", "--write-out", "%{http_code}"]
    for feld in formular:
        befehl += ["--form", feld]
    pass_fds = ()
    if datei is not None:
        befehl += ["--form", f"file=@/proc/self/fd/{datei.fileno()};"
                             "filename=test.wav;type=audio/wav"]
        pass_fds = (datei.fileno(),)
    befehl.append(url)
    konfig = "".join(f'header = "{zeile}"\n' for zeile in _kopf(anbieter, schluessel))
    try:
        antwort = subprocess.run(befehl, input=konfig.encode("ascii"),
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 pass_fds=pass_fds, timeout=FRIST + 2, check=False)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        logger.error("Schlüsselabfrage bei %s technisch gescheitert.", anbieter.name)
        return None
    status = antwort.stdout.strip()
    if antwort.returncode or not status.isdigit() or int(status) == 0:
        logger.warning("Schlüsselabfrage bei %s ohne Antwort.", anbieter.name)
        return None
    return int(status)


def _gueltig(anbieter, schluessel):
    """Gültigkeit mit der kostenlosen Abfrage: GUT, UNGUELTIG oder NETZ, dazu Limit."""
    status = _curl(anbieter, schluessel, anbieter.pfad)
    logger.info("Schlüsselprüfung %s: HTTP %s.", anbieter.name, status)
    if status is None or status >= 500:
        return NETZ
    if 200 <= status < 300:
        return FUNKTIONIERT
    if status == 429:
        return OHNE_GUTHABEN
    return UNGUELTIG


def testaufnahme():
    """Eine halbe Sekunde leiser Ton, 16 kHz mono, erzeugt ohne Mikrofon."""
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"".join(
            struct.pack("<h", int(2000 * math.sin(2 * math.pi * 220 * i / 16000)))
            for i in range(8000)))
    return puffer.getvalue()


def _erkennungstest(anbieter, schluessel):
    pfad, modell, sprache = ERKENNUNG[anbieter.kennung]
    if plattform.ist_windows():
        status = _curl(anbieter, schluessel, pfad, daten=testaufnahme(),
                       formular=(f"model={modell}", f"{sprache}=de", "response_format=json"))
        return _erkennungsstufe(anbieter, status)
    with os.fdopen(os.memfd_create("diktator-test"), "wb") as audio:
        audio.write(testaufnahme())
        audio.flush()
        audio.seek(0)
        status = _curl(anbieter, schluessel, pfad, datei=audio,
                       formular=(f"model={modell}", f"{sprache}=de",
                                 "response_format=json"))
    return _erkennungsstufe(anbieter, status)


def _erkennungsstufe(anbieter, status):
    logger.info("Erkennungstest %s: HTTP %s.", anbieter.name, status)
    if status is None or status >= 500:
        return NETZ
    if 200 <= status < 300:
        return FUNKTIONIERT
    if status == 401:
        return UNGUELTIG
    return OHNE_GUTHABEN


def _satz(anbieter, stufe, schluessel, gespeichert=True):
    name, ende = anbieter.name, endung(schluessel)
    if stufe == FUNKTIONIERT and anbieter.genutzt:
        satz = f"{name}, Endung {ende}: gültig und funktioniert."
    elif stufe == OHNE_GUTHABEN:
        satz = f"{name}, Endung {ende}: gültig, aber ohne Guthaben oder Rechte."
    elif stufe == NICHT_GENUTZT:
        satz = (f"Erkannt: {name}, Endung {ende}, gültig, "
                "wird vom Diktator nicht genutzt.")
    elif stufe == UNGUELTIG:
        return f"{name}, Endung {ende}: ungültig. Nicht abgelegt."
    elif stufe == NETZ:
        return f"{name}, Endung {ende}: Netz nicht erreichbar. Nicht abgelegt."
    else:
        satz = f"{name}, Endung {ende}: gültig."
    return satz + (" Sicher abgelegt." if gespeichert else "")


def _ablegen(anbieter, schluessel, ersetzen):
    """Gibt (gespeichert, ersetzen_noetig, Zusatzsatz) zurück."""
    try:
        vorhanden = ablage.lesen_von(anbieter.ablage)
        if vorhanden == schluessel:
            return True, False, " Schon abgelegt."
        if vorhanden and not ersetzen:
            return False, True, (f" Für {anbieter.name} liegt schon ein Schlüssel mit "
                                 f"Endung {endung(vorhanden)}. Zum Ersetzen bitte "
                                 "Ersetzen bestätigen wählen.")
        ablage.speichern(schluessel, anbieter.ablage)
    except (OSError, RuntimeError, UnicodeError):
        logger.error("Schlüssel für %s konnte nicht abgelegt werden.", anbieter.name)
        return False, False, " Ablegen fehlgeschlagen."
    logger.info("Schlüssel für %s abgelegt.", anbieter.name)
    return True, False, ""


def _anbieter_finden(schluessel):
    """(Anbieter, Stufe) oder (None, Stufe) für unklare Schlüssel."""
    anbieter = muster.erkennen(schluessel)
    if anbieter is not None:
        return anbieter, _gueltig(anbieter, schluessel)
    if not muster.UNKLAR.fullmatch(schluessel):
        return None, FORMAT
    netz = False
    for kandidat in muster.genutzte():
        stufe = _gueltig(kandidat, schluessel)
        if stufe in (FUNKTIONIERT, OHNE_GUTHABEN):
            return kandidat, stufe
        netz = netz or stufe == NETZ
    return None, NETZ if netz else UNGUELTIG


def pruefen(schluessel, *, testen=True, ersetzen=False):
    """Erkennt, prüft, testet und legt einen einzelnen Schlüssel ab."""
    if not muster.PLAUSIBEL.fullmatch(schluessel):
        return Ergebnis(FORMAT, "Das ist kein Schlüssel: Länge oder Zeichen passen nicht.")
    anbieter, stufe = _anbieter_finden(schluessel)
    if anbieter is None:
        if stufe == NETZ:
            return Ergebnis(NETZ, "Netz nicht erreichbar. Nicht abgelegt.")
        if stufe == UNGUELTIG:
            return Ergebnis(UNGUELTIG, f"Endung {endung(schluessel)}: Anbieter nicht "
                                       "erkannt oder ungültig. Nicht abgelegt.")
        return Ergebnis(FORMAT, f"Endung {endung(schluessel)}: Format nicht erkannt.")
    if stufe in (NETZ, UNGUELTIG):
        return Ergebnis(stufe, _satz(anbieter, stufe, schluessel), anbieter.kennung)
    zusatz_test = ""
    if not anbieter.genutzt:
        stufe = NICHT_GENUTZT
    elif testen and stufe == FUNKTIONIERT:
        stufe = _erkennungstest(anbieter, schluessel)
        if stufe == UNGUELTIG:
            return Ergebnis(stufe, _satz(anbieter, stufe, schluessel), anbieter.kennung)
        if stufe == NETZ:
            stufe = FUNKTIONIERT
            zusatz_test = " Der Erkennungstest war nicht möglich."
    gespeichert, noetig, zusatz = _ablegen(anbieter, schluessel, ersetzen)
    satz = _satz(anbieter, stufe, schluessel, gespeichert and not zusatz) + zusatz_test + zusatz
    return Ergebnis(stufe, satz, anbieter.kennung, gespeichert, noetig,
                    schluessel if noetig else "")


def eintragen(text, *, testen=True):
    """Alle eingefügten Schlüssel nacheinander verarbeiten."""
    teile = teilen(text)
    if not teile:
        return [Ergebnis(FORMAT, "Kein Schlüssel eingefügt.")]
    return [pruefen(teil, testen=testen) for teil in teile]


def ersetzen_bestaetigt(ergebnisse):
    """Legt die zurückgestellten Schlüssel nach Bestätigung ab."""
    return [pruefen(e.schluessel, testen=False, ersetzen=True)
            for e in ergebnisse if e.ersetzen_noetig]


def funktion_testen():
    """Erkennungstest für die abgelegten Schlüssel der genutzten Anbieter."""
    ergebnisse = []
    for anbieter in muster.genutzte():
        try:
            schluessel = ablage.lesen_von(anbieter.ablage)
        except (OSError, RuntimeError):
            schluessel = ""
        if not schluessel:
            ergebnisse.append(Ergebnis(FORMAT, f"{anbieter.name}: kein Schlüssel abgelegt.",
                                       anbieter.kennung))
            continue
        stufe = _gueltig(anbieter, schluessel)
        if stufe == FUNKTIONIERT:
            stufe = _erkennungstest(anbieter, schluessel)
        satz = _satz(anbieter, stufe, schluessel, gespeichert=False)
        ergebnisse.append(Ergebnis(stufe, satz.replace(" Nicht abgelegt.", ""),
                                   anbieter.kennung))
    return ergebnisse
