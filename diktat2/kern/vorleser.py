"""Liest Textstücke nacheinander über die vorhandene Sprachausgabe (spd-say, sonst espeak-ng).

Ohne Qt: Die Oberfläche ruft `schritt()` regelmäßig auf. `stoppen()` hält sofort an.
Die Stücke sind feste Programmtexte, nie Eingaben oder Schlüssel.
"""

import logging
import shutil
import subprocess

import plattform
from plattform import ansage

logger = logging.getLogger("diktat2.vorleser")
WERKZEUGE = ("spd-say", "espeak-ng") + (("powershell",) if plattform.ist_windows() else ())


class Vorleser:
    def __init__(self, stuecke, suche=shutil.which, popen=subprocess.Popen):
        self._stuecke = list(stuecke)
        self._suche, self._popen = suche, popen
        self._werkzeug = next((n for n in WERKZEUGE if suche(n)), None)
        self._nummer = 0
        self._prozess = None
        self.laeuft = False

    @property
    def verfuegbar(self):
        return self._werkzeug is not None

    def _befehl(self, text):
        if self._werkzeug == "spd-say":
            return ["spd-say", "-w", "--", text]    # -w: erst zurückkehren, wenn gesprochen
        if self._werkzeug == "powershell":
            return ansage.sapi_befehl(text)       # Text nur als Base64 im Befehl
        return ["espeak-ng", "-v", "de", "--", text]

    def starten(self):
        if not self.verfuegbar or not self._stuecke:
            logger.warning("Kein Sprachwerkzeug für das Vorlesen gefunden.")
            return False
        self._nummer, self.laeuft = 0, True
        self._naechstes()
        return self.laeuft

    def _naechstes(self):
        if self._nummer >= len(self._stuecke):
            self.laeuft = False
            self._prozess = None
            return
        text = self._stuecke[self._nummer]
        self._nummer += 1
        try:
            self._prozess = self._popen(self._befehl(text), stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            logger.exception("Vorlesen fehlgeschlagen.")
            self.laeuft, self._prozess = False, None

    def schritt(self):
        """Wechselt zum nächsten Stück, wenn das aktuelle fertig gesprochen ist."""
        if self.laeuft and (self._prozess is None or self._prozess.poll() is not None):
            self._naechstes()
        return self.laeuft

    def stoppen(self):
        """Hält an; gibt True zurück, wenn gerade gelesen wurde."""
        war = self.laeuft
        self.laeuft = False
        prozess, self._prozess = self._prozess, None
        if prozess is not None and prozess.poll() is None:
            try:
                prozess.terminate()
            except OSError:
                logger.exception("Sprachausgabe ließ sich nicht anhalten.")
        if war and self._werkzeug == "spd-say":
            try:   # Laufende Ansagen dieses Clients abbrechen
                self._popen(["spd-say", "-C"], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                logger.exception("Abbruch der Sprachausgabe fehlgeschlagen.")
        return war
