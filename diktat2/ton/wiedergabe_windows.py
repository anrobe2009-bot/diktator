"""Tonausgabe unter Windows über winsound (Standardbibliothek, keine zusätzliche Datei).

Die Töne selbst bleiben unverändert (Start 988 Hz, Ende 784 Hz, je 0,2 s), sie werden wie
unter Linux von `ton.klang` erzeugt. Hier werden die fertigen WAV-Bytes nur abgespielt, einer
nach dem anderen in einem eigenen Faden. Der Wach-Strom aus Stille entfällt: Windows hält das
Standardgerät beim Abspielen aus dem Speicher von selbst offen. Ob der erste Ton auf manchen
Bluetooth-Geräten verschluckt wird, ist nur am echten Gerät prüfbar.
Die Schnittstelle gleicht der von `wiedergabe.WachStrom` (abspielen, warten, beenden,
fehlgeschlagen), damit `ton.lauf.laufen` für beide gilt.
"""

import logging
import threading
from collections import deque

logger = logging.getLogger("diktat2.ton.wiedergabe_windows")
MAX_WARTESCHLANGE = 16


def _winsound_spieler():
    import winsound

    def spielen(wav):
        winsound.PlaySound(wav, winsound.SND_MEMORY)     # blockiert bis zum Ende des Tons
    return spielen


class WindowsTon:
    def __init__(self, melden=None, spieler=None):
        self._melden = melden or (lambda text: None)
        self._spieler = spieler
        self._sperre = threading.Condition()
        self._toene = deque()
        self._aktiv = False
        self._halt = False
        self._faden = None
        self.fehlgeschlagen = False

    def starten(self):
        try:
            self._spieler = self._spieler or _winsound_spieler()
        except ImportError:
            logger.exception("winsound nicht ladbar")
            self._fehler("Die Tonausgabe von Windows ist nicht verfügbar.")
            return False
        self._faden = threading.Thread(target=self._lauf, name="diktat2-ton", daemon=True)
        self._faden.start()
        return True

    def _fehler(self, text):
        with self._sperre:
            erstmals = not self.fehlgeschlagen
            self.fehlgeschlagen = True
            self._sperre.notify_all()
        if erstmals:
            self._melden(text)

    def abspielen(self, wav, startzeit=None):
        with self._sperre:
            if self.fehlgeschlagen or self._halt:
                return False
            if len(self._toene) >= MAX_WARTESCHLANGE:
                logger.error("Tonwarteschlange voll")
                return False
            self._toene.append(bytes(wav))
            self._sperre.notify_all()
        return True

    def _lauf(self):
        while True:
            with self._sperre:
                self._sperre.wait_for(lambda: self._toene or self._halt)
                if not self._toene:
                    return
                wav = self._toene.popleft()
                self._aktiv = True
            try:
                self._spieler(wav)
            except Exception:       # RuntimeError von winsound, nie den Ablauf stören
                logger.exception("Ton nicht abspielbar")
                self._fehler("Der Ton lässt sich nicht abspielen.")
            finally:
                with self._sperre:
                    self._aktiv = False
                    self._sperre.notify_all()

    def warten(self, frist=3.0):
        with self._sperre:
            fertig = self._sperre.wait_for(
                lambda: self.fehlgeschlagen or (not self._toene and not self._aktiv), frist)
        if not fertig:
            logger.error("Tonwiedergabe überschreitet die Wartefrist")

    def beenden(self):
        with self._sperre:
            self._halt = True
            self._sperre.notify_all()
        if self._faden is not None:
            self._faden.join(2.0)
