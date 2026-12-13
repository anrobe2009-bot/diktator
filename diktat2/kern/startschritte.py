"""Startschritte mit Zeitgrenze und hörbarer Ansage (nie stilles Warten).

Jeder Schritt läuft in einem eigenen Faden. Dauert er länger als seine Frist (oder als
der Rest der Gesamtfrist von 60 s), wird der Fehlertext angesagt und `StartFehler` geworfen.
Dauert er länger als `hinweis_nach`, wird einmal angesagt, dass der Start noch läuft.
Ausnahmen des Schritts selbst gehen unverändert an den Aufrufer, der sie ansagt.
"""

import logging
import threading
import time

logger = logging.getLogger("diktat2.startschritte")

GESAMTFRIST = 60.0
HINWEIS_NACH = 4.0
HINWEIS_TEXT = "Diktator startet. Bitte einen Moment warten."


class StartFehler(Exception):
    """Ein Startschritt hat seine Frist überschritten; die Ansage ist schon erfolgt."""


class Startablauf:
    def __init__(self, ansage, gesamtfrist=GESAMTFRIST, hinweis_nach=HINWEIS_NACH,
                 uhr=time.monotonic):
        self.ansage, self.uhr = ansage, uhr
        self.hinweis_nach = hinweis_nach
        self.ende = uhr() + gesamtfrist
        self.beginn = uhr()
        self.hinweis_gegeben = False

    def rest(self):
        return max(0.0, self.ende - self.uhr())

    def dauer(self):
        return self.uhr() - self.beginn

    def ausfuehren(self, name, funktion, frist, fehlertext):
        """Führt `funktion(abbruch)` aus; `abbruch` ist ein Event, das bei Ablauf gesetzt wird."""
        abbruch = threading.Event()
        ergebnis = {}

        def lauf():
            try:
                ergebnis["wert"] = funktion(abbruch.is_set)
            except BaseException as fehler:   # an den Aufrufer weiterreichen
                ergebnis["fehler"] = fehler

        grenze = min(frist, self.rest())
        faden = threading.Thread(target=lauf, name=f"diktat2-start-{name}", daemon=True)
        faden.start()
        erste = min(grenze, self.hinweis_nach) if not self.hinweis_gegeben else grenze
        faden.join(erste)
        if faden.is_alive() and not self.hinweis_gegeben and grenze > erste:
            self.hinweis_gegeben = True
            self.ansage(HINWEIS_TEXT)
            faden.join(grenze - erste)
        if faden.is_alive():
            abbruch.set()
            logger.error("Startschritt %s dauert zu lange (Frist %.0f s)", name, grenze)
            self.ansage(fehlertext)
            raise StartFehler(name)
        if "fehler" in ergebnis:
            raise ergebnis["fehler"]
        return ergebnis.get("wert")
