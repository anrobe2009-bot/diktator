"""Zustandsmaschine für die Diktiertaste (Voreinstellung Strg+Umschalt), ohne Systemzugriff.

Die Zeit kommt über eine Uhr (Aufruf ohne Argumente, Sekunden als Zahl); Tests
tauschen sie aus. Die Maschine kennt nur Tastenarten, keine Tastennamen.
"""

import logging
import weakref

logger = logging.getLogger("diktat2.taste.zustand")

START = "START"
STOPP = "STOPP"
UMSCHALTEN = "UMSCHALTEN"

STRG = "strg"
UMSCHALT = "umschalt"
ANDERE = "andere"

HALTEN_AB = 0.25
DOPPELTIPP_FENSTER = 0.4

_LEER = "leer"
_WARTE = "warte"
_HALTEN = "halten"
_GESPERRT = "gesperrt"

# Namen im Protokoll: nur Zustände, nie Tastennamen oder Tastencodes.
_NAMEN = {_LEER: "bereit", _WARTE: "gedrückt (wartet)", _HALTEN: "gedrückt (hält)",
          _GESPERRT: "gesperrt"}
HAENGT_NACH = 10.0

_letzte = None


def aktueller_zustand():
    """Zustand der zuletzt angelegten Maschine als Text für den Herzschlag."""
    maschine = _letzte() if _letzte is not None else None
    if maschine is None:
        return "unbekannt"
    try:
        return maschine.beschreibung()
    except Exception:
        logger.exception("Zustand nicht lesbar")
        return "unbekannt"


def aktuelle_maschine():
    """Die zuletzt angelegte Maschine oder None."""
    return _letzte() if _letzte is not None else None


def haengen_pruefen():
    """Vom Herzschlag aufgerufen: meldet einen lange stehenden Zustand einmal."""
    maschine = _letzte() if _letzte is not None else None
    if maschine is not None:
        try:
            maschine.haengen_pruefen()
        except Exception:
            logger.exception("Hängeprüfung fehlgeschlagen")


class Tastenmaschine:
    """Meldet START, STOPP und UMSCHALTEN aus Tastenereignissen."""

    def __init__(self, uhr, halten_ab=HALTEN_AB, fenster=DOPPELTIPP_FENSTER,
                 kombination=(STRG, UMSCHALT)):
        global _letzte
        self._kombination = tuple(kombination)    # Arten, die zugleich gehalten sein müssen
        self._uhr = uhr
        self._halten_ab = halten_ab
        self._fenster = fenster
        self._gedrueckt = set()
        self._phase = _LEER
        self._beginn = 0.0
        self._tipp_ende = None
        self._regung = uhr()
        self._gewarnt = False
        _letzte = weakref.ref(self)

    def beschreibung(self):
        """Zustandsname und Anzahl gehaltener Tasten je Art, ohne Tastennamen."""
        anzahl = {art: sum(1 for eintrag in self._gedrueckt if eintrag[0] == art)
                  for art in (*self._kombination, ANDERE)}
        kombination = sum(anzahl[art] for art in self._kombination)
        return (f"{_NAMEN[self._phase]}, gehaltene Tasten der Kombination {kombination}, "
                f"andere Tasten {anzahl[ANDERE]}")

    def fremde_anzahl(self):
        """Anzahl der Tasten außerhalb der Kombination, die als gehalten gezählt werden."""
        return sum(1 for eintrag in self._gedrueckt if eintrag[0] == ANDERE)

    def abgleichen(self, wirkliche_tasten):
        """Fremde Tasten auf die Wirklichkeit begrenzen (Kennungen der wirklich gehaltenen Tasten).

        Ein verlorenes Loslass-Ereignis ließe sonst eine Taste für immer als gehalten
        zählen. Entfernt nur fremde Tasten, die in Wirklichkeit nicht mehr gehalten
        werden; gibt ihre Anzahl zurück. Im Protokoll steht nur die Zahl.
        """
        wirklich = set(wirkliche_tasten)
        haengend = [eintrag for eintrag in self._gedrueckt
                    if eintrag[0] == ANDERE and eintrag[1] not in wirklich]
        for eintrag in haengend:
            self._gedrueckt.discard(eintrag)
        if haengend:
            logger.info("Taste: Abgleich, %d hängende Tasten bereinigt", len(haengend))
        return len(haengend)

    def _wechsel(self, neu, grund):
        alt = self._phase
        self._phase = neu
        self._regung = self._uhr()
        self._gewarnt = False
        logger.info("Taste: %s -> %s, Grund: %s, t=%.3f",
                    _NAMEN[alt], _NAMEN[neu], grund, self._regung)

    def haengen_pruefen(self):
        """Steht der Zustand gedrückt oder gesperrt über HAENGT_NACH still, einmal warnen."""
        if self._phase == _LEER or self._gewarnt:
            return
        dauer = self._uhr() - self._regung
        if dauer > HAENGT_NACH:
            self._gewarnt = True
            logger.warning("Taste: Zustand %s seit %.1f s ohne Ereignis, %s",
                           _NAMEN[self._phase], dauer, self.beschreibung())

    def naechste_frist(self):
        """Sekunden bis zum nächsten zeitgesteuerten Ereignis, sonst None."""
        if self._phase != _WARTE:
            return None
        return max(0.0, self._beginn + self._halten_ab - self._uhr())

    def pruefen(self):
        """Zeitgesteuerte Ereignisse (START nach Haltezeit) liefern."""
        if self._phase == _WARTE and self._uhr() - self._beginn >= self._halten_ab:
            self._wechsel(_HALTEN, "Haltezeit erreicht, START")
            self._tipp_ende = None
            return [START]
        return []

    def taste(self, art, gedrueckt, kennung=None):
        """Ein Tastenereignis verarbeiten; gibt die dadurch fälligen Ereignisse zurück."""
        ereignisse = self.pruefen()
        self._regung = self._uhr()
        self._gewarnt = False
        schluessel = (art, art if kennung is None else kennung)
        if gedrueckt:
            if schluessel in self._gedrueckt:
                return ereignisse
            self._gedrueckt.add(schluessel)
        else:
            if schluessel not in self._gedrueckt:
                return ereignisse
            self._gedrueckt.discard(schluessel)
        ereignisse.extend(self._fortschreiben(self._uhr()))
        return ereignisse

    def _gibt(self, art):
        return any(eintrag[0] == art for eintrag in self._gedrueckt)

    def _fortschreiben(self, jetzt):
        kombi = all(self._gibt(art) for art in self._kombination)
        andere = self._gibt(ANDERE)
        if self._phase == _LEER:
            if kombi and andere:
                self._wechsel(_GESPERRT, "Kombination mit anderer Taste")
                self._tipp_ende = None
            elif kombi:
                self._wechsel(_WARTE, "Kombination gedrückt")
                self._beginn = jetzt
        elif self._phase == _WARTE:
            if not kombi:
                self._wechsel(_LEER, "Kombination vor der Haltezeit losgelassen")
                return self._tippen(jetzt)
            if andere:
                self._wechsel(_GESPERRT, "andere Taste vor der Haltezeit")
                self._tipp_ende = None
        elif self._phase == _HALTEN:
            if not kombi:
                self._wechsel(_LEER, "Kombination losgelassen, STOPP")
                return [STOPP]
            if andere:
                self._wechsel(_GESPERRT, "andere Taste, STOPP")
                return [STOPP]
        elif not kombi:
            self._wechsel(_LEER, "Kombination losgelassen")
        return []

    def _tippen(self, jetzt):
        """Ein kurzes Tippen ist zu Ende; zweites Tippen im Fenster gibt UMSCHALTEN."""
        if self._tipp_ende is not None and self._beginn - self._tipp_ende <= self._fenster:
            self._tipp_ende = None
            return [UMSCHALTEN]
        self._tipp_ende = jetzt
        return []
