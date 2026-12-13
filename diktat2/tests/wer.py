"""Wortfehlerrate (WER) für die Genauigkeitsprüfung; reine Textlogik, kein Systemzugriff."""

import logging
import re
import unicodedata

logger = logging.getLogger("diktat2.test.wer")

# Zahlen schreibt Whisper als Ziffern. Die Vergleichstexte nennen deshalb die Ziffernform.
ZAHLEN = (
    ("dreißigsten", "30."), ("vierzehn Uhr fünfzehn", "14.15 Uhr"),
    ("zweitausenddreihundertachtundvierzig", "2348"),
    ("eins Punkt elf", "1.11"), ("siebzehnten", "17."),
    ("zweitausendsechsundzwanzig", "2026"),
)


def woerter(text):
    """Klein, ohne Satzzeichen, ß als ss, KI-Stammtisch wie KI Stammtisch."""
    text = unicodedata.normalize("NFC", text).casefold().replace("ß", "ss")
    return re.sub(r"[^\w\s]", " ", text).split()


def ziffernform(text):
    for wort, ziffer in ZAHLEN:
        text = text.replace(wort, ziffer)
    return text


def fehler(erwartet, erkannt):
    """Liefert (Wortfehler, Wortzahl der Vorlage) nach Levenshtein über Wörter."""
    vorlage, hypothese = woerter(erwartet), woerter(erkannt)
    zeile = list(range(len(hypothese) + 1))
    for nummer, wort in enumerate(vorlage, 1):
        vorher, zeile[0] = zeile[0], nummer
        for spalte, vergleich in enumerate(hypothese, 1):
            vorher, zeile[spalte] = zeile[spalte], min(
                zeile[spalte] + 1, zeile[spalte - 1] + 1, vorher + (wort != vergleich))
    return zeile[-1], len(vorlage)


def rate(paare):
    """WER in Prozent über viele (erwartet, erkannt)-Paare."""
    summe = anzahl = 0
    for erwartet, erkannt in paare:
        f, n = fehler(erwartet, erkannt)
        summe += f
        anzahl += n
    if not anzahl:
        logger.error("WER ohne Vergleichswörter")
        raise ValueError("keine Vergleichswörter")
    return 100.0 * summe / anzahl
