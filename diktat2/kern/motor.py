"""Motorwahl und Dateitranskription ohne GUI-Abhängigkeiten."""

import http.client
import io
import json
import logging
import os
import time
import wave
from uuid import uuid4

import plattform
from kern import erkennen as whisper, fuellwoerter, letzter_motor, openrouter
from kern import schluessel as schluesselablage

logger = logging.getLogger("diktat2.motor")
SCHLUESSEL_VARIABLE = "OPENAI_API_KEY"
RUECKFALL = "Diktator: Lokales Whisper übernimmt."
RUECKFALL_MELDUNGEN = (
    f"{RUECKFALL} OpenAI-Schlüssel fehlt.",
    f"{RUECKFALL} OpenAI-Erkennung fehlgeschlagen.",
)


def schluessel_lesen():
    return os.environ.get(SCHLUESSEL_VARIABLE, "").strip() or schluesselablage.lesen()


def _wav_daten(pfad, anfang_verwerfen):
    with wave.open(str(pfad), "rb") as quelle:
        quelle.setpos(min(quelle.getnframes(), round(anfang_verwerfen * quelle.getframerate())))
        daten = quelle.readframes(quelle.getnframes())
        puffer = io.BytesIO()
        with wave.open(puffer, "wb") as ziel:
            ziel.setparams(quelle.getparams())
            ziel.writeframes(daten)
    if not daten or puffer.tell() >= 25_000_000:
        raise ValueError("Unzulässige Audiogröße")
    return puffer.getvalue()


def openai_erkennen(pfad, modell, schluessel, anfang_verwerfen):
    grenze = uuid4().hex
    wav = _wav_daten(pfad, anfang_verwerfen)
    sprachfeld = "languages[]" if modell == "gpt-transcribe" else "language"
    teile = []
    for name, wert in (("model", modell), (sprachfeld, "de")):
        teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="{name}"'
                     f'\r\n\r\n{wert}\r\n'.encode("ascii"))
    teile.extend((f'--{grenze}\r\nContent-Disposition: form-data; name="file"; '
                  'filename="aufnahme.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode("ascii"),
                  wav, f"\r\n--{grenze}--\r\n".encode("ascii")))
    # Fester HTTPS-Endpunkt ohne Redirects oder Ausgabe von Anbieter-Fehlertexten.
    verbindung = http.client.HTTPSConnection("api.openai.com", timeout=30)
    verbindung.set_debuglevel(0)
    try:
        verbindung.request("POST", "/v1/audio/transcriptions", body=b"".join(teile),
                           headers={"Authorization": f"Bearer {schluessel}",
                                    "Content-Type": f"multipart/form-data; boundary={grenze}"})
        with verbindung.getresponse() as antwort:
            if antwort.status != 200:
                raise ValueError("OpenAI-Anfrage gescheitert")
            return json.loads(antwort.read(4_000_000))["text"]
    finally:
        verbindung.close()


def erkennen(pfad, auswahl, *, lokal, melden=lambda meldung: None, anfang_verwerfen=0.0):
    beginn = time.monotonic()
    anbieter = "keiner"
    modell = ""
    gruende = []
    cloud_gewollt = auswahl.erkennung == "openrouter" or auswahl.motor == "openai"

    def nachbearbeiten(text):
        if not auswahl.fuellwoerter_entfernen or not isinstance(text, str):
            return text
        return fuellwoerter.entfernen(text, auswahl.fuellwoerter_zusaetzlich)

    try:
        if auswahl.erkennung == "openrouter":
            try:
                schluessel = openrouter.schluessel_lesen()
                if not schluessel:
                    raise openrouter.SchluesselFehlt
                whisper.aufnahme_lesen(pfad, anfang_verwerfen=anfang_verwerfen)
                wav = _wav_daten(pfad, anfang_verwerfen)
                text = openrouter.transkribieren(wav, schluessel)
            except whisper.LeereAufnahme:
                raise
            except Exception as fehler:
                ursache = type(fehler).__name__
                if isinstance(fehler, openrouter.HTTPFehler):
                    ursache += f", HTTP {fehler.status}"
                    gruende.append(f"OpenRouter meldet Fehler {fehler.status}")
                elif isinstance(fehler, openrouter.SchluesselFehlt):
                    ursache += ", OpenRouter-Schlüssel fehlt"
                    gruende.append("OpenRouter-Schlüssel fehlt")
                elif isinstance(fehler, (TimeoutError, openrouter.TransportFehler)):
                    gruende.append("Netz nicht erreichbar")
                else:
                    gruende.append("OpenRouter-Erkennung fehlgeschlagen")
                logger.warning("OpenRouter-Rückfall auf bisherige Erkennung (%s).", ursache)
            else:
                anbieter = "openrouter"
                modell = openrouter.MODELL
                return nachbearbeiten(text)

        if auswahl.motor == "openai":
            schluessel = schluessel_lesen()
            meldung = RUECKFALL_MELDUNGEN[0]
            if not schluessel:
                gruende.append("OpenAI-Schlüssel fehlt")
            else:
                logger.info("OpenAI-Anfrage gestartet. Die Aufnahme wird zur Transkription übertragen.")
                try:
                    text = openai_erkennen(pfad, auswahl.openai_modell, schluessel, anfang_verwerfen)
                    if not isinstance(text, str) or not text.strip() or schluessel in text:
                        raise ValueError("Unbrauchbare Antwort")
                except Exception:
                    meldung = RUECKFALL_MELDUNGEN[1]
                    gruende.append("OpenAI-Erkennung fehlgeschlagen")
                else:
                    anbieter = "openai"
                    modell = auswahl.openai_modell
                    logger.info("OpenAI-Erkennung erfolgreich, Modell %s.", auswahl.openai_modell)
                    return nachbearbeiten(text.strip())
            logger.warning("%s", meldung)
            melden(meldung)
        if plattform.ist_windows() and not whisper.modell_vorhanden(auswahl.modell):
            grund = f" ({gruende[-1]})" if gruende else ""
            raise whisper.ModellFehlt(
                f"Die Online-Erkennung hat nicht geklappt{grund}, und es ist kein lokales "
                "Modell installiert." if cloud_gewollt else
                "Es ist kein lokales Modell installiert. Bitte Online-Erkennung wählen.")
        anbieter = "whisper-lokal"
        modell = auswahl.modell
        return nachbearbeiten(lokal())
    finally:
        if anbieter != "keiner":
            grund = ""
            if anbieter == "whisper-lokal" and cloud_gewollt and gruende:
                grund = gruende[-1]
            letzter_motor.schreiben(anbieter, modell, grund)
        logger.info("erkennung_ms=%d anbieter=%s", round((time.monotonic() - beginn) * 1000),
                    anbieter)
