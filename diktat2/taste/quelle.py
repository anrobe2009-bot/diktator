"""Ereignisquellen: Attrappe für Tests und echte, nur lesende XInput2-Quelle.

Eine Quelle liefert mit `ereignis(frist)` ein Tripel (art, gedrueckt, kennung)
oder None, wenn `frist` Sekunden ohne Ereignis vergangen sind (None = warten).
Die echte Quelle liest nur rohe Tastenereignisse: keine Tastengriffe, kein
XTest, keine gesendeten Tasten.
"""

import logging
import os
import select
import struct
import time

from .zustand import (ANDERE, STRG, UMSCHALT, aktuelle_maschine, aktueller_zustand,
                      haengen_pruefen)

logger = logging.getLogger("diktat2.taste.quelle")

XI_TASTE_WIEDERHOLT = 1 << 16


class QuelleFehler(Exception):
    """Die Quelle ist nicht nutzbar; die Meldung ist für den Nutzer gedacht."""


class QuelleEnde(Exception):
    """Die Quelle hat nichts mehr zu liefern."""


class FesteUhr:
    """Uhr zum Vorstellen, für Tests und die Attrappe."""

    def __init__(self, jetzt=0.0):
        self.jetzt = jetzt

    def __call__(self):
        return self.jetzt


class AttrappenQuelle:
    """Spielt ein Skript aus (zeit, art, gedrueckt[, kennung]) und stellt die Uhr nach."""

    def __init__(self, uhr, skript):
        self._uhr = uhr
        self._skript = [(e + (None,))[:4] for e in skript]

    def ereignis(self, frist=None):
        if not self._skript:
            raise QuelleEnde()
        zeit, art, gedrueckt, kennung = self._skript[0]
        if frist is not None and zeit > self._uhr.jetzt + frist:
            self._uhr.jetzt += frist
            return None
        self._skript.pop(0)
        self._uhr.jetzt = max(self._uhr.jetzt, zeit)
        return art, gedrueckt, kennung

    def schliessen(self):
        self._skript = []


def roh_lesen(daten):
    """Taste und Flags aus den Daten eines XI-Rohereignisses holen (nach dem Kopf).

    Aufbau: deviceid(2) time(4) detail(4) sourceid(2) valuators_len(2) flags(4).
    Gibt (taste, wiederholt) zurück.
    """
    if len(daten) < 18:
        raise ValueError("Rohereignis zu kurz")
    taste = struct.unpack_from("=I", daten, 6)[0]
    flags = struct.unpack_from("=I", daten, 14)[0]
    return taste, bool(flags & XI_TASTE_WIEDERHOLT)


class Herzschlag:
    """Zählt ankommende Tastenereignisse und meldet sie im Protokoll, ohne Thread.

    Es wird nur gezählt, nie gemerkt, welche Taste. Pro Minute höchstens eine Zeile;
    bleibt alles gleich wie beim letzten Herzschlag, nur alle 10 Minuten. Fehler
    hier dürfen die Taste nie stören.
    """

    INTERVALL = 60.0
    RUHIG = 600.0
    PRUEFTAKT = 5.0

    def __init__(self, uhr=None, zustand=None, pruefen=None):
        self.uhr = uhr or time.monotonic
        self._zustand = zustand or aktueller_zustand
        self._pruefen = pruefen or haengen_pruefen
        self._anzahl = 0
        self._naechster = self.uhr() + self.INTERVALL
        self._letzter = None
        self._letzte_zeile = None

    def zaehlen(self):
        self._anzahl += 1

    def wartezeit(self):
        """Höchstdauer des nächsten Wartens: bis zum Herzschlag, höchstens PRUEFTAKT."""
        return max(0.0, min(self.PRUEFTAKT, self._naechster - self.uhr()))

    def takt(self):
        try:
            jetzt = self.uhr()
            self._pruefen()
            if jetzt < self._naechster:
                return
            stand = (self._anzahl, self._zustand())
            ruhig = (stand == self._letzter and self._letzte_zeile is not None
                     and jetzt - self._letzte_zeile < self.RUHIG)
            if not ruhig:
                logger.info("Tasten-Herzschlag: %d Ereignisse in %d s, Zustand=%s",
                            stand[0], int(self.INTERVALL), stand[1])
                self._letzte_zeile = jetzt
            self._letzter = stand
            self._anzahl = 0
            self._naechster = jetzt + self.INTERVALL
        except Exception:
            logger.exception("Tasten-Herzschlag fehlgeschlagen")
            self._naechster = self.uhr() + self.INTERVALL


def keymap_zu_kennungen(karte):
    """Bitvektor von query_keymap (32 Zahlen) in die Menge der gehaltenen Tastencodes."""
    return {nummer * 8 + bit for nummer, wert in enumerate(karte)
            for bit in range(8) if wert >> bit & 1}


class Abgleich:
    """Gleicht die gehaltenen fremden Tasten der Maschine mit dem echten Tastaturzustand ab.

    `abfrage` liefert die Menge der wirklich gehaltenen Tastencodes (echt: XQueryKeymap,
    in Tests eine Attrappe). Es wird nur abgefragt, wenn die Maschine fremde Tasten
    zählt. Fehler hier dürfen die Taste nie stören: einmal WARNING, dann weiter wie zuvor.
    """

    TAKT = 5.0

    def __init__(self, abfrage, maschine=None, uhr=None):
        self._abfrage = abfrage
        self._maschine = maschine
        self.uhr = uhr or time.monotonic
        self._letzter = None
        self._gewarnt = False

    def _maschine_holen(self):
        return self._maschine if self._maschine is not None else aktuelle_maschine()

    def _fremde(self):
        try:
            maschine = self._maschine_holen()
            return 0 if maschine is None else maschine.fremde_anzahl()
        except Exception:
            logger.exception("Abgleich: Zahl der fremden Tasten nicht lesbar")
            return 0

    def _abgleichen(self):
        self._letzter = self.uhr()
        try:
            self._maschine_holen().abgleichen(self._abfrage())
        except Exception as fehler:
            if not self._gewarnt:
                self._gewarnt = True
                logger.warning("Taste: Tastaturzustand nicht abfragbar, Abgleich übersprungen (%s)",
                               type(fehler).__name__)

    def vor_start(self):
        """Vor dem Verarbeiten einer Strg- oder Umschalt-Taste: erst die Wirklichkeit prüfen."""
        if self._fremde() > 0:
            self._abgleichen()

    def takt(self):
        """Periodisch aufrufen: gleicht ab, solange fremde Tasten gezählt werden."""
        if self._fremde() > 0 and (self._letzter is None
                                   or self.uhr() - self._letzter >= self.TAKT):
            self._abgleichen()

    def frist(self, frist):
        """Wartezeit für die Quelle, so begrenzt, dass der nächste Abgleich rechtzeitig kommt."""
        if self._fremde() <= 0:
            return frist
        rest = self.TAKT if self._letzter is None else max(
            0.0, self.TAKT - (self.uhr() - self._letzter))
        return rest if frist is None else min(frist, rest)


class AbgleichQuelle:
    """Umhüllt eine Quelle (`lesen(frist)`) und gleicht dabei fremde Tasten ab.

    Vor einer gedrückten Strg- oder Umschalt-Taste wird die Wirklichkeit geprüft, und
    solange fremde Tasten gezählt werden, wacht die Quelle höchstens alle
    `Abgleich.TAKT` Sekunden auf. Die Haltezeit der Taste bleibt unberührt.
    """

    def __init__(self, lesen, abgleich):
        self._lesen = lesen
        self._abgleich = abgleich

    def ereignis(self, frist=None):
        warte = self._abgleich.frist(frist)
        eintrag = self._lesen(warte)
        if eintrag is None:
            self._abgleich.takt()
            return None
        art, gedrueckt, _kennung = eintrag
        if gedrueckt and art in (STRG, UMSCHALT):
            self._abgleich.vor_start()
        return eintrag


class XInputQuelle:
    """Liest rohe Tastenereignisse vom X-Server (XI_RawKeyPress/-Release), nur lesend."""

    def __init__(self):
        if not os.environ.get("DISPLAY"):
            raise QuelleFehler("Kein Bildschirm gefunden (DISPLAY fehlt).")
        try:
            from Xlib import XK, display, error
            from Xlib.ext import xinput
        except ImportError as fehler:
            logger.error("python-xlib nicht ladbar: %s", fehler)
            raise QuelleFehler("Die Bibliothek python-xlib fehlt.") from fehler
        self._xk = XK
        self._xinput = xinput
        self._anzeige = None
        self._arten = {}
        self._herzschlag = Herzschlag()
        self._abgleichquelle = AbgleichQuelle(self._lesen, Abgleich(self.tastaturzustand))
        try:
            self._anzeige = display.Display()
            if not self._anzeige.has_extension("XInputExtension"):
                raise QuelleFehler("Der X-Server kennt XInput nicht.")
            if self._anzeige.xinput_query_version().major_version < 2:
                raise QuelleFehler("Der X-Server kann nur XInput 1.")
            wurzel = self._anzeige.screen().root
            wurzel.xinput_select_events([(
                xinput.AllMasterDevices,
                xinput.RawKeyPressMask | xinput.RawKeyReleaseMask)])
            self._anzeige.sync()
        except QuelleFehler:
            self.schliessen()
            raise
        except (error.DisplayError, error.XError, error.ConnectionClosedError,
                OSError) as fehler:
            logger.error("Bildschirm nicht nutzbar: %s", fehler)
            self.schliessen()
            raise QuelleFehler("Der Bildschirm lässt sich nicht öffnen.") from fehler

    def _art(self, tastencode):
        art = self._arten.get(tastencode)
        if art is None:
            symbol = self._anzeige.keycode_to_keysym(tastencode, 0)
            if symbol in (self._xk.XK_Control_L, self._xk.XK_Control_R):
                art = STRG
            elif symbol in (self._xk.XK_Shift_L, self._xk.XK_Shift_R):
                art = UMSCHALT
            else:
                art = ANDERE
            self._arten[tastencode] = art
        return art

    def ereignis(self, frist=None):
        return self._abgleichquelle.ereignis(frist)

    def _lesen(self, frist=None):
        from Xlib import error
        uhr = self._herzschlag.uhr
        ende = None if frist is None else uhr() + frist
        try:
            while True:
                self._herzschlag.takt()
                if not self._anzeige.pending_events():
                    warte = self._herzschlag.wartezeit()
                    if ende is not None:
                        warte = min(warte, max(0.0, ende - uhr()))
                    bereit, _, _ = select.select([self._anzeige.fileno()], [], [], warte)
                    if not bereit:
                        if ende is not None and uhr() >= ende:
                            return None
                        continue
                    if not self._anzeige.pending_events():
                        continue
                roh = self._anzeige.next_event()
                typ = getattr(roh, "evtype", None)
                if typ not in (self._xinput.RawKeyPress, self._xinput.RawKeyRelease):
                    continue
                self._herzschlag.zaehlen()
                taste, wiederholt = roh_lesen(bytes(roh.data))
                if wiederholt:
                    continue
                return (self._art(taste), typ == self._xinput.RawKeyPress, taste)
        except (error.ConnectionClosedError, OSError, ValueError) as fehler:
            logger.error("Verbindung zum Bildschirm verloren: %s", fehler)
            raise QuelleFehler("Die Verbindung zum Bildschirm ist abgebrochen.") from fehler

    def tastaturzustand(self):
        """Menge der Tastencodes, die der X-Server jetzt als gehalten meldet (nur lesend)."""
        if self._anzeige is None:
            raise QuelleFehler("Der Bildschirm ist geschlossen.")
        return keymap_zu_kennungen(self._anzeige.query_keymap())

    def schliessen(self):
        anzeige, self._anzeige = self._anzeige, None
        if anzeige is not None:
            try:
                anzeige.close()
            except OSError:
                logger.exception("Bildschirm ließ sich nicht schließen")
