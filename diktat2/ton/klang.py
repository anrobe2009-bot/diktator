"""Zustandsteil: Zeile zu Ton, Töne als WAV im Speicher. Kein Systemzugriff.

Start und Fertig sind kurze synthetische Signale ohne stille Vorlaufzeit.
Reiner Sinus mit weichen Kosinuskanten, 16 Bit, mono, 48000 Hz. Die Lautstärke
(Anteil der Vollaussteuerung) kommt aus den Einstellungen (Stufen leise, mittel, laut)
und wird bei jeder Änderung der Einstellungsdatei ohne Neustart übernommen;
DIKTAT2_TON_LAUTSTAERKE hat als feste Umgebungsoption Vorrang.
"""

import io
import logging
import math
import os
import struct
import wave
from pathlib import Path

from kern import einstellungen

logger = logging.getLogger("diktat2.ton.klang")

ABTASTRATE = 48000
STANDARD_LAUTSTAERKE = einstellungen.STANDARD.lautstaerke
DATEI_BEZUGSLAUTSTAERKE = 0.8  # Vorhandene WAV-Dateien wurden hierfür erzeugt.
START_RESERVE = 0.0  # Keine Sprachproben direkt nach dem Ton abschneiden.
MIN_LAUTSTAERKE, MAX_LAUTSTAERKE = 0.1, 1.0
VORLAUF = 0.030      # Stille vor dem Sinus
EINSCHWINGEN = 0.015  # Kosinuskante an beiden Enden, auch im ersten 5-ms-Fenster weich
ABKLINGEN = 5.0       # Stärke des exponentiellen Abklingens über den Rest des Tons
AUSKLINGEN = 0.050    # Nur Option (DIKTAT2_TON_AUSKLANG=1): Hann-Ausblendung am Ende

NACHLAUF = 0.300      # Stille nach dem Ton, damit der Strom nicht mitten im Ton endet

# Startton: gleiche Erzeugung, Rampen und Länge wie der Endton, aber höher. 1070 Hz und
# 0,12 s klangen leise und unsauber; 988 Hz (B5) und 0,2 s sind nach A-Bewertung mindestens
# so laut wie der Endton bei gleicher, fest begrenzter Spitze.
START_HZ, START_DAUER = 988.0, 0.200
# Endton: tiefer als der Startton, aber hoch genug für kleine Lautsprecher und lang genug,
# um mit den weichen Kanten voll zu klingen (523 Hz und 80 ms klangen leise und dünn).
FERTIG_HZ, FERTIG_DAUER = 784.0, 0.200
DOPPEL_HZ, DOPPEL_DAUER, DOPPEL_PAUSE = 523.0, 0.200, 0.080
FERTIG_FAKTOR = 0.79
FERTIG_PAUSE = 0.120
FEHLER_HZ, FEHLER_DAUER = 330.0, 0.350

# Start und Fertig verwenden start.wav; die Synthese oben ist der Rückfall.
KLANG_ORDNER = Path(__file__).resolve().parent / "klaenge"
START_DATEI, FERTIG_DATEI = "start.wav", "fertig.wav"

# Zeile -> Klangname; None heißt bekannt, aber still (nur Log).
ZUORDNUNG = {
    "START": "start",
    "STOPP": "doppel",
    "FERTIG": "doppel",
    "FEHLER": "fehler",
    "UMSCHALTEN": None,
}


def stille(dauer):
    return [0] * round(ABTASTRATE * dauer)


def umgebung_lautstaerke():
    """Gültiger Umgebungswert, None wenn nicht gesetzt; ungültig ergibt den Standard."""
    roh = os.environ.get("DIKTAT2_TON_LAUTSTAERKE")
    if roh is None or not roh.strip():
        return None
    try:
        wert = float(roh.strip().replace(",", "."))
        if not MIN_LAUTSTAERKE <= wert <= MAX_LAUTSTAERKE:
            raise ValueError("außerhalb von 0,1 bis 1,0")
        return wert
    except ValueError:
        logger.warning("DIKTAT2_TON_LAUTSTAERKE ungültig, Standard %s", STANDARD_LAUTSTAERKE)
        return STANDARD_LAUTSTAERKE


def lautstaerke_lesen(pfad=None):
    """Umgebungswert hat Vorrang, danach gilt die gespeicherte Lautstärke."""
    wert = umgebung_lautstaerke()
    return einstellungen.laden(pfad).lautstaerke if wert is None else wert


def ausklang_aktiv(umgebung=None):
    """Option (Standard AUS): längeres Ausklingen und Nachlauf-Stille, `DIKTAT2_TON_AUSKLANG=1`."""
    return (os.environ if umgebung is None else umgebung).get("DIKTAT2_TON_AUSKLANG") == "1"


def sinus(frequenz, dauer, lautstaerke=STANDARD_LAUTSTAERKE, lang_ausklingen=None):
    """Reiner Sinus mit Kosinus-Ein-/Ausblenden und höchstens 0,4 Vollaussteuerung.

    Standard (Klang nach Auftrag 6549, abgenommen): beide Kanten 15 ms.
    Option `lang_ausklingen` (oder DIKTAT2_TON_AUSKLANG=1): hinten 50 ms Hann, gleiche
    Gesamtlänge. Erster und letzter Wert sind genau 0; die Spitze liegt nie über
    Lautstärke * 32767.
    """
    if lang_ausklingen is None:
        lang_ausklingen = ausklang_aktiv()
    anzahl = round(ABTASTRATE * dauer)
    ein = min(round(ABTASTRATE * EINSCHWINGEN), anzahl // 2)
    aus = min(round(ABTASTRATE * (AUSKLINGEN if lang_ausklingen else EINSCHWINGEN)),
              anzahl - ein)
    lautstaerke = min(0.4, max(0.0, lautstaerke))
    werte = []
    for i in range(anzahl):
        hinten = anzahl - 1 - i
        huelle = 1.0
        if i < ein:
            huelle = 0.5 - 0.5 * math.cos(math.pi * i / ein)
        if hinten < aus:
            huelle = min(huelle, 0.5 - 0.5 * math.cos(math.pi * hinten / aus))
        probe = math.sin(2 * math.pi * frequenz * i / ABTASTRATE)
        werte.append(int(32767 * lautstaerke * huelle * probe))
    return werte


def wav_aus(werte):
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as datei:
        datei.setnchannels(1)
        datei.setsampwidth(2)
        datei.setframerate(ABTASTRATE)
        datei.writeframes(struct.pack(f"<{len(werte)}h", *werte))
    return puffer.getvalue()


def wav_kopf(datenlaenge):
    """WAV-Kopf für einen Strom bekannter Obergrenze (für den Wach-Strom)."""
    return (b"RIFF" + struct.pack("<I", 36 + datenlaenge) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, ABTASTRATE, ABTASTRATE * 2, 2, 16)
            + b"data" + struct.pack("<I", datenlaenge))


def datei_werte(name):
    """Abtastwerte einer Klangdatei (16 Bit, mono, 48000 Hz) oder None, wenn sie fehlt/unlesbar ist."""
    pfad = KLANG_ORDNER / name
    try:
        with wave.open(str(pfad), "rb") as datei:
            format_ = (datei.getframerate(), datei.getnchannels(), datei.getsampwidth())
            if format_ != (ABTASTRATE, 1, 2):
                logger.warning("Klangdatei %s hat das Format %s statt %s, Synthese statt Datei",
                               pfad, format_, (ABTASTRATE, 1, 2))
                return None
            anzahl = datei.getnframes()
            roh = datei.readframes(anzahl)
        if len(roh) != 2 * anzahl or not anzahl:
            raise ValueError("Daten unvollständig oder leer")
        return list(struct.unpack(f"<{anzahl}h", roh))
    except (OSError, EOFError, wave.Error, ValueError, struct.error) as fehler:
        logger.warning("Klangdatei %s nicht nutzbar (%s), Synthese statt Datei", pfad, fehler)
        return None


def skaliert(werte, lautstaerke):
    """Dateiwerte gegen ihren festen Aufnahmepegel skalieren, auf 16 Bit begrenzen."""
    faktor = lautstaerke / DATEI_BEZUGSLAUTSTAERKE
    return [max(-32768, min(32767, int(w * faktor))) for w in werte]


def werte_start(lautstaerke=STANDARD_LAUTSTAERKE):
    return sinus(START_HZ, START_DAUER, lautstaerke)


def start_sperrdauer():
    """Aus denselben Abtastwerten wie die Wiedergabe, Reserve höchstens 30 ms."""
    return len(werte_start()) / ABTASTRATE + min(0.030, max(0.0, START_RESERVE))


def tiefer(werte):
    """Linear langsamer abtasten; Spitzenwert und weiche Klangkanten erhalten."""
    anzahl = math.ceil((len(werte) - 1) / FERTIG_FAKTOR) + 1
    proben = []
    for i in range(anzahl):
        stelle = min(i * FERTIG_FAKTOR, len(werte) - 1)
        links = int(stelle)
        anteil = stelle - links
        rechts = min(links + 1, len(werte) - 1)
        proben.append(werte[links] * (1 - anteil) + werte[rechts] * anteil)
    spitze = max(map(abs, proben))
    faktor = max(map(abs, werte)) / spitze if spitze else 1.0
    return [max(-32768, min(32767, round(wert * faktor))) for wert in proben]


def werte_fertig(lautstaerke=STANDARD_LAUTSTAERKE):
    """Fertig-/Stopp-Ton: ein kurzer, tieferer Klang mit weichen Kanten."""
    return sinus(FERTIG_HZ, FERTIG_DAUER, lautstaerke)


def werte_doppel(lautstaerke=STANDARD_LAUTSTAERKE):
    """Bisheriger Funktionsname für den Fertig-/Stopp-Ton."""
    return werte_fertig(lautstaerke)


def werte_fehler(lautstaerke=STANDARD_LAUTSTAERKE):
    return stille(VORLAUF) + sinus(FEHLER_HZ, FEHLER_DAUER, lautstaerke) + stille(NACHLAUF)


def proben_pruefen(name, proben):
    """Vor der Wiedergabe Pegel, Sample-Sprünge und beide Klangkanten prüfen."""
    spitze = max(map(abs, proben), default=0)
    sprung = max((abs(b - a) for a, b in zip(proben, proben[1:])), default=0)
    if (not proben or spitze > 0.4 * 32767 or sprung > 1966
            or abs(proben[0]) > 1 or abs(proben[-1]) > 1):
        logger.error("Unsichere Tonproben %s: Spitze %d, Sprung %d", name, spitze, sprung)
        raise ValueError("Tonproben überschreiten die Pegel- oder Kantengrenze")
    logger.info("Ton %s: %d Samples, %d Hz, Spitze %d, größter Schritt %d",
                name, len(proben), ABTASTRATE, spitze, sprung)


def erzeugen(laut):
    """Alle Töne einer Lautstärke als WAV; unsichere Proben werden abgewiesen."""
    wav = {}
    for name, erzeuger in (("start", werte_start), ("doppel", werte_fertig),
                           ("fehler", werte_fehler)):
        proben = erzeuger(laut)
        proben_pruefen(name, proben)
        wav[name] = wav_aus(proben)
    return wav


class Klaenge:
    """Alle Töne einmal erzeugt und im Speicher gehalten.

    Jede Stufe der Tonlautstärke ist vorab erzeugt. Ändert sich die Einstellungsdatei,
    wechselt `fuer` beim nächsten Aufruf ohne Neustart und ohne Wartezeit auf die
    neue Lautstärke. Eine feste Umgebungslautstärke bleibt unverändert.
    """

    def __init__(self, pfad=None):
        self._pfad = Path(einstellungen.DATEI if pfad is None else pfad)
        self._fest = umgebung_lautstaerke()
        self._stand = self._datei_stand()
        self.lautstaerke = self._fest if self._fest is not None else lautstaerke_lesen(self._pfad)
        self._saetze = {}
        self.wav = self._satz(self.lautstaerke)
        if self._fest is None:
            for stufe in einstellungen.TONSTUFEN.values():
                self._satz(stufe)

    def _satz(self, laut):
        if laut not in self._saetze:
            self._saetze[laut] = erzeugen(laut)
        return self._saetze[laut]

    def _datei_stand(self):
        try:
            stand = self._pfad.stat()
            return stand.st_mtime_ns, stand.st_ino, stand.st_size
        except OSError:
            return None

    def _nachladen(self):
        """Lautstärke neu lesen, wenn sich die Einstellungsdatei geändert hat."""
        if self._fest is not None:
            return
        stand = self._datei_stand()
        if stand == self._stand:
            return
        self._stand = stand
        try:
            laut = einstellungen.laden(self._pfad).lautstaerke
            if laut != self.lautstaerke:
                self.wav = self._satz(laut)
                self.lautstaerke = laut
                logger.info("Tonlautstärke geändert: Stufe %s",
                            einstellungen.tonstufe_von(laut))
        except (OSError, ValueError):
            logger.exception("Neue Tonlautstärke nicht übernommen, die bisherige bleibt")

    def fuer(self, zeile):
        """(bekannt, wav): bekannt ist False bei unbekannter Zeile, wav None bei Stille."""
        if zeile not in ZUORDNUNG:
            return False, None
        self._nachladen()
        name = ZUORDNUNG[zeile]
        return True, (self.wav[name] if name else None)
