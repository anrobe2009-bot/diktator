"""Deutsche WAV-Transkription über OpenRouter mit fester Netzfrist."""

import json
import os
import re
import subprocess
from pathlib import Path

import plattform
from kern import http_windows
from kern import schluessel as schluesselablage

MODELL = "microsoft/mai-transcribe-2"
FRIST = 8
URL = "https://openrouter.ai/api/v1/audio/transcriptions"


class HTTPFehler(Exception):
    def __init__(self, status):
        self.status = status


class SchluesselFehlt(Exception):
    pass


class LeereAntwort(Exception):
    pass


class TransportFehler(Exception):
    pass


def schluessel_lesen():
    return (schluesselablage.openrouter_lesen()
            or _cwb_schluessel_lesen())


def _cwb_schluessel_lesen():
    try:
        return (Path.home() / ".config" / "CWB" / "openrouter.key").read_text(
            encoding="utf-8").strip()
    except (OSError, UnicodeError, RuntimeError):
        return ""


def schluesselstatus():
    return "Schlüssel vorhanden" if schluessel_lesen() else "Schlüssel nicht vorhanden"


def _transkribieren_http(wav, schluessel):
    """Windows: dieselbe Anfrage ohne curl und memfd, mit denselben Fehlerklassen."""
    typ, koerper = http_windows.formular(
        [("model", MODELL), ("language", "de"), ("response_format", "json")],
        ("file", "aufnahme.wav", "audio/wav", wav))
    try:
        status, inhalt = http_windows.senden(
            "openrouter.ai", "/api/v1/audio/transcriptions",
            {"Authorization": f"Bearer {schluessel}"}, typ, koerper, FRIST)
    except TimeoutError:
        raise
    except OSError:
        raise TransportFehler from None
    if status >= 300:
        raise HTTPFehler(status)
    return inhalt


def transkribieren(wav, schluessel):
    if not re.fullmatch(r"[a-zA-Z0-9._~-]+", schluessel):
        raise ValueError("Ungültiges Schlüsselformat")
    if plattform.ist_windows():
        return _antwort_lesen(_transkribieren_http(wav, schluessel), schluessel)
    # Der Schlüssel geht über stdin, die Aufnahme über einen anonymen Dateideskriptor.
    # curl begrenzt die gesamte Übertragung, einschließlich DNS und Antwort.
    with os.fdopen(os.memfd_create("diktator-wav"), "wb") as audio:
        audio.write(wav)
        audio.flush()
        audio.seek(0)
        antwort = subprocess.run(
            ["curl", "--disable", "--config", "-", "--silent", "--proto", "=https",
             "--max-time", str(FRIST),
             "--max-filesize", "4000000", "--write-out", "\n%{http_code}",
             "--form", f"file=@/proc/self/fd/{audio.fileno()};filename=aufnahme.wav;type=audio/wav",
             "--form", f"model={MODELL}", "--form", "language=de",
             "--form", "response_format=json", URL],
            input=f'header = "Authorization: Bearer {schluessel}"\n'.encode("ascii"),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, pass_fds=(audio.fileno(),),
            timeout=FRIST, check=False)
    if antwort.returncode == 28:
        raise TimeoutError
    inhalt, _, status = antwort.stdout.rpartition(b"\n")
    if status.isdigit() and int(status) >= 300:
        raise HTTPFehler(int(status))
    if antwort.returncode or status != b"200":
        raise TransportFehler
    return _antwort_lesen(inhalt, schluessel)


def _antwort_lesen(inhalt, schluessel):
    if not inhalt.strip():
        raise LeereAntwort
    daten = json.loads(inhalt)
    text = daten.get("text") if isinstance(daten, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise LeereAntwort
    if schluessel in text:
        raise ValueError("Unbrauchbare Antwort")
    return text.strip()
