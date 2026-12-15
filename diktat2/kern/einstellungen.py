"""Dateiformat für das Einstellungsmenü und sichere Vorgaben für den Betrieb."""

from dataclasses import asdict, dataclass, replace
import json
import logging
from pathlib import Path
import re
import tempfile

import plattform
from plattform import pfade
from kern import tastenbelegung

logger = logging.getLogger("diktat2.einstellungen")
DATEI = pfade.einstellungen_datei(Path(__file__).resolve().parents[1] / "einstellungen.json")
# Zusatzschlüssel außerhalb des Menüs, die beim Speichern erhalten bleiben (Typ je Schlüssel).
ZUSATZ = {"diagnose": bool, "autostart": bool, "mikrofon": str}
LOKALE_MODELLE = ("small", "medium")
ALTE_MODELLE = ("tiny", "base", "turbo")
OPENAI_MODELLE = ("gpt-transcribe", "gpt-4o-transcribe", "gpt-4o-mini-transcribe", "whisper-1")
STILE = ("roh", "normal", "perfekt", "hoeflich")
# Stufen der Tonlautstärke (Anteil der Vollaussteuerung). Die feste Pegelgrenze des
# Tonprozesses liegt bei 0,4; "laut" nutzt sie voll aus, "leise" ist der frühere Standard.
TONSTUFEN = {"leise": 0.1, "mittel": 0.25, "laut": 0.4}
STANDARD_TONSTUFE = "laut"
AUSGANG_MUSTER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/+-]{0,199}")   # Gerätename ohne Sonderzeichen


@dataclass(frozen=True)
class Einstellungen:
    motor: str = "lokal"
    modell: str = "small"
    openai_modell: str = OPENAI_MODELLE[0]
    stil: str = "normal"
    lautstaerke: float = TONSTUFEN[STANDARD_TONSTUFE]
    erkennung: str = "openrouter"
    fuellwoerter_entfernen: bool = True
    fuellwoerter_zusaetzlich: str = ""
    motor_ansagen: bool = False
    ton_ausgang: str = ""   # Gerätename nur für die Töne; leer = wie das System
    diktiertaste: str = tastenbelegung.STANDARD_WERT   # globale Diktiertaste, siehe tastenbelegung


STANDARD = Einstellungen()


def _lesen(pfad):
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8"))
        if isinstance(daten, dict):
            return daten
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        pass
    logger.warning("Einstellungen unlesbar. Standardwerte werden verwendet.")
    return {}


def _pruefen(daten):
    def wahl(name, werte):
        wert = daten.get(name, getattr(STANDARD, name))
        if wert in werte:
            return wert
        logger.warning("Ungültige Einstellung %s. Standardwert wird verwendet.", name)
        return getattr(STANDARD, name)

    laut = daten.get("lautstaerke", STANDARD.lautstaerke)
    if type(laut) not in (int, float) or not 0 <= laut <= 0.4:
        logger.warning("Ungültige Tonlautstärke. Standardwert wird verwendet.")
        laut = STANDARD.lautstaerke
    fuellwoerter_aktiv = daten.get("fuellwoerter_entfernen", STANDARD.fuellwoerter_entfernen)
    if type(fuellwoerter_aktiv) is not bool:
        logger.warning("Ungültige Füllworteinstellung. Standardwert wird verwendet.")
        fuellwoerter_aktiv = STANDARD.fuellwoerter_entfernen
    zusaetzlich = daten.get("fuellwoerter_zusaetzlich", STANDARD.fuellwoerter_zusaetzlich)
    if not isinstance(zusaetzlich, str):
        logger.warning("Ungültige zusätzliche Füllwörter. Standardwert wird verwendet.")
        zusaetzlich = STANDARD.fuellwoerter_zusaetzlich
    ansagen = daten.get("motor_ansagen", STANDARD.motor_ansagen)
    if type(ansagen) is not bool:
        logger.warning("Ungültige Motoransage. Standardwert wird verwendet.")
        ansagen = STANDARD.motor_ansagen
    erkennung = wahl("erkennung", ("openrouter", "bisher"))
    if "erkennung" not in daten and daten.get("motor") == "openai":
        # Alte Datei nur mit "motor": "openai" war eine bewusste Cloud-Wahl und soll nicht
        # von OpenRouter überholt werden. "lokal" war der alte Standard und bleibt wie
        # bisher (OpenRouter zuerst, lokal als Rückfall); das legt ein bestehender Test fest.
        erkennung = "bisher"
    ausgang = daten.get("ton_ausgang", STANDARD.ton_ausgang)
    if not isinstance(ausgang, str) or (ausgang and not AUSGANG_MUSTER.fullmatch(ausgang)):
        logger.warning("Ungültiger Ausgang für die Töne. Standardwert wird verwendet.")
        ausgang = STANDARD.ton_ausgang
    taste = daten.get("diktiertaste", STANDARD.diktiertaste)
    belegung, meldung = tastenbelegung.pruefen(taste)
    if belegung is None:
        logger.warning("Ungültige Diktiertaste (%s). Voreinstellung wird verwendet.", meldung)
        taste = STANDARD.diktiertaste
    else:
        taste = belegung.wert
    return Einstellungen(wahl("motor", ("lokal", "openai")),
                         wahl("modell", LOKALE_MODELLE + ALTE_MODELLE),
                         wahl("openai_modell", OPENAI_MODELLE),
                         wahl("stil", STILE), laut,
                         erkennung,
                         fuellwoerter_aktiv, zusaetzlich, ansagen, ausgang, taste)


# Eine Wahl für die Oberfläche. In motor.erkennen entscheidet "erkennung": "openrouter"
# fragt zuerst OpenRouter, "bisher" lässt "motor" (lokal oder openai) entscheiden.
WAHL_NAMEN = {"openrouter": "OpenRouter (KI)", "openai": "OpenAI (KI)",
              "lokal": "Lokal (Whisper)"}


def wahl_von(auswahl):
    """Die tatsächlich geltende erste Wahl: openrouter, openai oder lokal."""
    if auswahl.erkennung == "openrouter":
        return "openrouter"
    return auswahl.motor


def mit_wahl(auswahl, wahl):
    """Setzt eine Wahl so, dass der Ablauf genau das tut, was sie sagt."""
    if wahl == "openrouter":
        return replace(auswahl, erkennung="openrouter", motor="lokal")
    return replace(auswahl, erkennung="bisher", motor=wahl)


def rueckfall_text(auswahl):
    """Was bei Fehlern der ersten Wahl als Nächstes versucht wird."""
    lokal = f"Lokal Whisper {auswahl.modell}"
    wahl = wahl_von(auswahl)
    if wahl == "lokal":
        return "Kein Rückfall nötig."
    if wahl == "openrouter" and auswahl.motor == "openai":
        return f"Bei einem Fehler: OpenAI, danach {lokal}."
    return f"Bei einem Fehler: {lokal}."


def tonstufe_von(lautstaerke):
    """Name der Stufe, die einer gespeicherten Lautstärke am nächsten liegt."""
    return min(TONSTUFEN, key=lambda name: abs(TONSTUFEN[name] - lautstaerke))


def laden(pfad=None):
    return _pruefen(_lesen(Path(DATEI if pfad is None else pfad)))


def speichern(auswahl, pfad=None):
    pfad = Path(DATEI if pfad is None else pfad)
    daten = asdict(_pruefen(asdict(auswahl)))
    # Diagnose ist eine bestehende Einstellung außerhalb des Menüs.
    vorhanden = _lesen(pfad)
    for schluessel, typ in ZUSATZ.items():
        if type(vorhanden.get(schluessel)) is typ:
            daten[schluessel] = vorhanden[schluessel]
    datei = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=pfad.parent,
                                        prefix=".einstellungen-", delete=False)
    zwischen = Path(datei.name)
    try:
        with datei:
            json.dump(daten, datei, indent=2)
            datei.write("\n")
        zwischen.replace(pfad)
    finally:
        zwischen.unlink(missing_ok=True)
    logger.info("Einstellungen gespeichert. Motor %s, lokales Modell %s, "
                "OpenAI-Modell %s, Stil %s, Tonlautstärke %.2f.",
                daten["motor"], daten["modell"], daten["openai_modell"],
                daten["stil"], daten["lautstaerke"])


def lautstaerke_speichern(lautstaerke, pfad=None):
    """Nur die Tonlautstärke ändern; alle anderen Einstellungen bleiben, wie sie sind."""
    speichern(replace(laden(pfad), lautstaerke=lautstaerke), pfad)


def ton_ausgang_speichern(name, pfad=None):
    """Nur den Ausgang der Töne ändern; alle anderen Einstellungen bleiben, wie sie sind."""
    speichern(replace(laden(pfad), ton_ausgang=name), pfad)


def zusatz_lesen(name, standard, pfad=None):
    """Ein Zusatzwert (diagnose, autostart, mikrofon); bei falschem Typ der Standard."""
    wert = _lesen(Path(DATEI if pfad is None else pfad)).get(name, standard)
    return wert if type(wert) is ZUSATZ[name] else standard


def zusatz_speichern(name, wert, pfad=None):
    """Nur einen Zusatzwert ändern; alle anderen Einstellungen bleiben, wie sie sind."""
    if name not in ZUSATZ or type(wert) is not ZUSATZ[name]:
        raise ValueError("Unbekannter Zusatzwert")
    pfad = Path(DATEI if pfad is None else pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    auswahl = laden(pfad)
    speichern(auswahl, pfad)
    daten = _lesen(pfad)
    daten[name] = wert
    zwischen = pfad.with_name(pfad.name + ".neu")
    zwischen.write_text(json.dumps(daten, indent=2) + "\n", encoding="utf-8")
    zwischen.replace(pfad)
