"""Töne und Stille über einen dauerhaft laufenden pw-play oder paplay.

Der Wach-Strom spielt leise Stille über denselben Ausgang, solange der
Tonprozess läuft, damit der Ausgang nicht einschläft und den ersten Ton nach
einer Pause verschluckt. Alle Unterprozesse werden von eigenen Fäden
abgewartet (keine Zombies).
"""

import io
import logging
import os
import random
import re
import shutil
import struct
import subprocess
import threading
import time
import wave
from collections import deque

from .klang import ABTASTRATE, NACHLAUF, wav_kopf

logger = logging.getLogger("diktat2.ton.wiedergabe")

WERKZEUGE = ("pw-play", "paplay")
BLOCKDAUER = 0.010
STILLE_BLOCK = bytes(round(ABTASTRATE * BLOCKDAUER) * 2)
WACH_LAENGE = 0x7FFFFFF0                     # Obergrenze je Strom, danach neuer Strom
FRIST = 2.0
SPAET_MELDUNGEN = 20                         # So viele Verspätungen höchstens je Prozess ins Protokoll
RAUSCH_BLOECKE = 100                         # Eine Sekunde Wiederholungsmuster
# Gemessen am Monitor (Auftrag 6559, 5 Läufe je Stufe, ruhig und unter Last, ohne Aussetzer):
# 50 ms ergaben etwa 71 ms Verzug bis zum ersten Signal, 20 ms etwa 40 ms, 10 ms etwa 30 ms,
# 5 ms etwa 26 ms. 20 ms ist der vorsichtige Wert: Auftrag 6541 hatte bei 20 ms ein Zerfasern
# unter Last gemeldet (am Monitor nicht nachvollziehbar). DIKTAT2_TON_PUFFER_MS=10 zum Probieren.
AUSGANGSPUFFER = 0.020
NACHKLANG = 0.150                            # Player erst nach dem Ausklingen beenden
PUFFER_GRENZEN_MS = (5.0, 200.0)
ZIEL_MUSTER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/+-]{0,199}")
ZIEL_PRUEFINTERVALL = 1.0                    # so oft sieht der Strom nach dem Ausgabegerät


def puffer_aus_umgebung(umgebung=None):
    """Ausgangspuffer in Sekunden aus DIKTAT2_TON_PUFFER_MS (5 bis 200), sonst None."""
    roh = (os.environ if umgebung is None else umgebung).get("DIKTAT2_TON_PUFFER_MS")
    try:
        ms = float(str(roh).replace(",", ".")) if roh else None
    except ValueError:
        return None
    if ms is None or not PUFFER_GRENZEN_MS[0] <= ms <= PUFFER_GRENZEN_MS[1]:
        return None
    return ms / 1000


def ziel_pruefen(ziel):
    """Gerätename für die Töne; leer oder ungültig heißt „wie das System“ (None)."""
    ziel = (ziel or "").strip()
    return ziel if ZIEL_MUSTER.fullmatch(ziel) else None


def _rausch_bloecke():
    """Hauch von Rauschen (höchstens ±1 von 32768, etwa -90 dBFS) statt digitaler Stille.

    Manche Verstärker und Wandler schalten bei reiner Null stumm und brauchen beim
    nächsten Ton einen Moment zum Aufwachen; das zerfasert den ersten Ton nach einer Pause.
    """
    zufall = random.Random(1)
    anzahl = len(STILLE_BLOCK) // 2
    return tuple(struct.pack(f"<{anzahl}h", *(zufall.choice((-1, 0, 1)) for _ in range(anzahl)))
                 for _ in range(RAUSCH_BLOECKE))


def werkzeug_suchen(suche=shutil.which):
    for name in WERKZEUGE:
        if suche(name):
            return name
    return None


def befehl_fuer(werkzeug, kurz, ziel=None, puffer=None):
    """Befehl, der eine WAV-Datei von der Standardeingabe abspielt (Mono, 48 kHz, s16).

    Kanalzahl, Rate und Format stehen ausdrücklich im Befehl. Gemessen (Auftrag 6550):
    ohne `--channels 1` liest pw-play den Mono-Strom von stdin als Stereo, jeder Ton kommt
    mit doppelter Frequenz und halber Länge heraus. Das ist ein Fehler, keine Klangwahl,
    und muss bleiben. Kurze Puffer bei dauerhaftem Strom. `ziel` nennt ein Ausgabegerät
    nur für die Töne (Standard: das Systemgerät), `puffer` den Ausgangspuffer in Sekunden.
    """
    ms = (AUSGANGSPUFFER if puffer is None else puffer) * 1000
    ziel = ziel_pruefen(ziel)
    if werkzeug == "pw-play":
        return (["pw-play", "--latency", f"{ms:g}ms", "--channels", "1"]
                + (["--target", ziel] if ziel else []) + ["-"])
    return (["paplay", f"--latency-msec={ms:g}", "--channels=1",
             f"--rate={ABTASTRATE}", "--format=s16le"]   # ohne Datei: liest von stdin
            + ([f"--device={ziel}"] if ziel else []))


def _starten(popen, befehl):
    return popen(befehl, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL, bufsize=0)


def vollstaendig_schreiben(ziel, daten):
    """Auch kurze Pipe-Schreibvorgänge vollständig fortsetzen, ohne Bytes zu verlieren."""
    rest = memoryview(daten)
    while rest:
        try:
            anzahl = ziel.write(rest)
        except InterruptedError:
            continue
        if anzahl is None or anzahl <= 0 or anzahl > len(rest):
            raise OSError("Ton-Pipe nimmt keine vollständigen Daten an")
        rest = rest[anzahl:]


class WachStrom:
    """Ein laufender Player für Stille und Töne, ohne Prozessstart je Tastendruck."""

    def __init__(self, werkzeug, popen=subprocess.Popen, melden=None, uhr=time.monotonic,
                 wach=True, rauschen=False, nachlauf=False, puffer=None, ziel=None,
                 ziel_lesen=None):
        self._puffer = puffer if puffer is not None else (
            puffer_aus_umgebung() or AUSGANGSPUFFER)
        self._werkzeug = werkzeug
        self._ziel = ziel_pruefen(ziel)
        self._ziel_lesen = ziel_lesen    # liefert den aktuell gewählten Gerätenamen
        self._befehl = befehl_fuer(werkzeug, False, self._ziel, self._puffer)
        self._nachlauf = nachlauf
        self._popen = popen
        self._melden = melden or (lambda text: None)
        self._halt = threading.Event()
        self._faden = None
        self._prozess = None
        self._uhr = uhr
        self._sperre = threading.Condition()
        self._toene = deque()
        self._aktiv = False
        self._wach = wach
        self._rauschen = _rausch_bloecke() if rauschen else None
        self._rausch_nr = 0
        self._verspaetet = 0
        self._spielende = 0.0   # Uhrzeit, zu der alles Geschriebene aus dem Puffer gespielt ist
        self.fehlgeschlagen = False

    def _stille(self):
        """Der Füllblock des Wach-Stroms: Stille oder, wenn eingeschaltet, ein Hauch Rauschen."""
        if self._rauschen is None:
            return STILLE_BLOCK
        block = self._rauschen[self._rausch_nr]
        self._rausch_nr = (self._rausch_nr + 1) % len(self._rauschen)
        return block

    def _fehler(self, text):
        with self._sperre:
            erstmals = not self.fehlgeschlagen
            self.fehlgeschlagen = True
            self._sperre.notify_all()
        if erstmals:
            self._melden(text)

    def abspielen(self, wav, startzeit=None):
        """Nur vorbereitete PCM-Daten an den vorhandenen Schreibfaden übergeben."""
        try:
            with wave.open(io.BytesIO(wav), "rb") as datei:
                if (datei.getframerate(), datei.getnchannels(), datei.getsampwidth()) != (ABTASTRATE, 1, 2):
                    raise ValueError("Falsches Tonformat")
                anzahl = datei.getnframes()
                daten = datei.readframes(anzahl)
                if not anzahl or len(daten) != anzahl * 2:
                    raise ValueError("Unvollständige Tonproben")
            if self._nachlauf:
                # Option: hinter jedem Ton mindestens NACHLAUF digitale Stille im selben Block.
                vorhanden = (len(daten) - len(daten.rstrip(b"\0"))) // 2
                fehlt = max(0, round(ABTASTRATE * NACHLAUF) - vorhanden)
                daten += bytes(2 * fehlt)
            with self._sperre:
                if self.fehlgeschlagen or self._halt.is_set():
                    return False
                if len(self._toene) >= 16:
                    raise ValueError("Tonwarteschlange voll")
                self._toene.append((daten, startzeit))
                self._sperre.notify_all()
            return True
        except (ValueError, EOFError, wave.Error):
            logger.exception("Ton nicht übergebbar")
            self._fehler("Der Ton lässt sich nicht abspielen.")
            return False

    def warten(self, frist=3.0):
        """Letzten Klang vor dem Beenden vollständig an den Player übergeben."""
        with self._sperre:
            fertig = self._sperre.wait_for(
                lambda: self.fehlgeschlagen or (not self._toene and not self._aktiv), frist)
        if not fertig:
            logger.error("Tonwiedergabe überschreitet die Wartefrist")
            self._fehler("Der Ton wurde nicht rechtzeitig abgespielt.")
        # Entleeren (drain): erst beenden, wenn alles Geschriebene samt Ausgangspuffer
        # gespielt ist, nicht nur nach einer festen Wartezeit.
        rest = self._spielende + self._puffer + NACHKLANG - time.monotonic()
        self._halt.wait(max(self._puffer + BLOCKDAUER + NACHKLANG, rest))

    def starten(self):
        """True, wenn der Strom läuft; sonst kurze Meldung und False."""
        try:
            self._prozess = _starten(self._popen, self._befehl)
        except OSError:
            logger.exception("Wach-Strom nicht startbar")
            self._fehler("Der Ton lässt sich nicht starten.")
            return False
        self._faden = threading.Thread(target=self._lauf, args=(self._prozess,), daemon=True)
        self._faden.start()
        logger.info("Wach-Strom gestartet")
        return True

    def _lauf(self, prozess):
        daten = b""
        startzeit = None
        naechster = time.monotonic()
        pruefzeit = naechster + ZIEL_PRUEFINTERVALL
        while True:
            try:
                vollstaendig_schreiben(prozess.stdin, wav_kopf(WACH_LAENGE))
                gesendet = 0
                while not self._halt.is_set() and gesendet < WACH_LAENGE - len(STILLE_BLOCK):
                    if (self._ziel_lesen is not None and not daten
                            and time.monotonic() >= pruefzeit):
                        pruefzeit = time.monotonic() + ZIEL_PRUEFINTERVALL
                        if self._ziel_wechseln():
                            break   # Strom zwischen zwei Tönen auf das neue Gerät umstellen
                    with self._sperre:
                        if not self._wach and not self._toene:
                            self._sperre.wait_for(lambda: self._toene or self._halt.is_set())
                        if self._halt.is_set():
                            break
                        if (self._toene and gesendet
                                and gesendet + len(self._toene[0][0]) > WACH_LAENGE):
                            break  # Strom nur zwischen zwei vollständigen Tönen erneuern.
                        if not daten and self._toene:
                            daten, startzeit = self._toene.popleft()
                            self._aktiv = True
                    # Den ganzen Ton ohne künstliche Pausen oder Null-Auffüllung schreiben.
                    block, daten = (daten or self._stille()), b""
                    beginn = time.monotonic()
                    vollstaendig_schreiben(prozess.stdin, block)
                    if startzeit is not None:
                        logger.info("Ton nach %.1f ms (START-Eingang bis Player-Übergabe; "
                                    "Hardwarelatenz ungemessen)",
                                    max(0.0, self._uhr() - startzeit) * 1000)
                        startzeit = None
                    gesendet += len(block)
                    # Nur zwischen vollständigen Tönen takten. Ein Puffer bleibt als
                    # Reserve gegen Faden-Jitter; blockierende Pipe-Zeit zählt bereits.
                    naechster = max(naechster, beginn) + len(block) / (ABTASTRATE * 2)
                    self._spielende = naechster
                    self._halt.wait(max(0.0, naechster - self._puffer - time.monotonic()))
                    self._verspaetung_pruefen(naechster)
                    with self._sperre:
                        if not daten:
                            self._aktiv = False
                            self._sperre.notify_all()
            except (OSError, ValueError):
                if not self._halt.is_set():
                    logger.warning("Wach-Strom abgerissen")
                    self._fehler("Der Tonausgang ist abgerissen.")
                self._abschliessen(prozess)
                return
            if not self._halt.is_set():
                self._halt.wait(max(0.0, naechster - time.monotonic()) + self._puffer)
            self._abschliessen(prozess)
            if self._halt.is_set():
                return
            try:
                prozess = self._prozess = _starten(self._popen, self._befehl)
            except OSError:
                logger.exception("Wach-Strom nicht erneuerbar")
                self._fehler("Der Tonausgang lässt sich nicht erneuern.")
                return

    def _ziel_wechseln(self):
        """True, wenn die Einstellung ein anderes Ausgabegerät nennt und kein Ton ansteht."""
        try:
            neu = ziel_pruefen(self._ziel_lesen())
        except Exception:
            logger.exception("Ausgabegerät für die Töne nicht lesbar")
            return False
        with self._sperre:
            if neu == self._ziel or self._toene:
                return False
        logger.info("Tonausgabe wechselt auf %s", neu or "das Systemgerät")
        self._ziel = neu
        self._befehl = befehl_fuer(self._werkzeug, False, neu, self._puffer)
        return True

    def _verspaetung_pruefen(self, naechster):
        """Meldet, wenn der Schreibfaden den Player länger als seinen Puffer warten ließ."""
        zuspaet = time.monotonic() - (naechster - self._puffer)
        if zuspaet > self._puffer and self._verspaetet < SPAET_MELDUNGEN:
            self._verspaetet += 1
            logger.warning("Tonfaden %.0f ms zu spät, Ausgang kann ausgesetzt haben (Puffer %.0f ms)",
                           zuspaet * 1000, self._puffer * 1000)

    @staticmethod
    def _abschliessen(prozess):
        try:
            prozess.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            prozess.terminate()
        except OSError:
            pass
        try:
            prozess.wait(FRIST)
        except subprocess.TimeoutExpired:
            prozess.kill()
            prozess.wait()

    def beenden(self):
        """Strom sauber beenden; der Schreibfaden wartet den Prozess ab."""
        self._halt.set()
        with self._sperre:
            self._sperre.notify_all()
        prozess = self._prozess
        if prozess is not None:
            try:
                prozess.terminate()
            except OSError:
                pass
        if self._faden is not None:
            self._faden.join(FRIST * 2)
        logger.info("Wach-Strom beendet")
