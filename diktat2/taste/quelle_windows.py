"""Globale Taste unter Windows: Low-Level-Tastaturhaken (WH_KEYBOARD_LL) über ctypes.

Entscheidungen:
- Keine zusätzliche Abhängigkeit, kein Administratorrecht: WH_KEYBOARD_LL gilt für den
  eigenen Benutzer und braucht nur eine Nachrichtenschleife im Haken-Thread.
- Der Haken verschluckt NIE eine Taste: die Rückruffunktion gibt jedes Ereignis mit
  CallNextHookEx weiter. NVDA, JAWS und der Tastaturwechsel bleiben ungestört.
- Der Rückruf tut nur das Nötigste (Ereignis in eine Warteschlange). Windows entfernt einen
  trägen Haken stillschweigend; deshalb läuft alles Weitere im Hauptfaden.
- Eingeschleuste Tasten (LLKHF_INJECTED, etwa die eigene Einfügetaste Strg+V) zählen nicht.
- Fällt der Haken aus oder lässt er sich nicht setzen, meldet die Quelle einen QuelleFehler
  mit deutscher Meldung; der Aufrufer macht ihn hörbar.
Die Haken-Aufrufe liegen hinter `LLHaken`; Tests setzen eine Attrappe ein.
"""

import logging
import queue
import threading
import time

from kern import tastenbelegung

from .quelle import Abgleich, AbgleichQuelle, Herzschlag, QuelleFehler
from .zustand import ANDERE, STRG, UMSCHALT

logger = logging.getLogger("diktat2.taste.quelle_windows")

WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
LLKHF_INJECTED = 0x10
VK_STRG = frozenset({0x11, 0xA2, 0xA3})
VK_UMSCHALT = frozenset({0x10, 0xA0, 0xA1})
WARTESCHLANGE = 256


def art_von(vk, belegung=None):
    """Art einer Taste: Teil der Kombination (Voreinstellung Strg und Umschalt) oder fremd."""
    if belegung is None:
        if vk in VK_STRG:
            return STRG
        if vk in VK_UMSCHALT:
            return UMSCHALT
        return ANDERE
    return belegung.art_von(tastenbelegung.name_von_vk(vk))


def ereignis_aus_hook(nachricht, flags, vk, belegung=None):
    """(art, gedrueckt, kennung) oder None für eingeschleuste und fremde Nachrichten."""
    if flags & LLKHF_INJECTED:
        return None
    if nachricht in (WM_KEYDOWN, WM_SYSKEYDOWN):
        return art_von(vk, belegung), True, vk
    if nachricht in (WM_KEYUP, WM_SYSKEYUP):
        return art_von(vk, belegung), False, vk
    return None


class LLHaken:
    """Der echte Haken. Nur unter Windows benutzbar."""

    def __init__(self):
        self._faden = None
        self._thread_id = None
        self._fehler = None
        self._bereit = threading.Event()
        self._api = None

    def _klassen(self):
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        lresult = ctypes.c_ssize_t

        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                        ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                        ("dwExtraInfo", ctypes.c_size_t)]

        proc = ctypes.WINFUNCTYPE(lresult, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, proc, wintypes.HINSTANCE,
                                             wintypes.DWORD]
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM,
                                          wintypes.LPARAM]
        user32.CallNextHookEx.restype = lresult
        user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                       wintypes.UINT, wintypes.UINT]
        user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT,
                                              wintypes.WPARAM, wintypes.LPARAM]
        user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
        self._api = (ctypes, wintypes, user32, kernel32, KBDLLHOOKSTRUCT, proc)
        return self._api

    def starten(self, rueckruf):
        """Haken im eigenen Faden setzen; wirft QuelleFehler, wenn das nicht klappt."""
        ctypes, wintypes, user32, kernel32, struktur, proc = self._klassen()

        def haken_proc(code, wparam, lparam):
            try:
                if code == 0:
                    daten = ctypes.cast(lparam, ctypes.POINTER(struktur)).contents
                    rueckruf(int(wparam), int(daten.flags), int(daten.vkCode))
            except Exception:           # nie den Haken stören
                pass
            return user32.CallNextHookEx(None, code, wparam, lparam)

        self._proc = proc(haken_proc)    # am Leben halten

        def lauf():
            self._thread_id = kernel32.GetCurrentThreadId()
            haken = user32.SetWindowsHookExW(13, self._proc, kernel32.GetModuleHandleW(None), 0)
            if not haken:
                self._fehler = ctypes.get_last_error()
                self._bereit.set()
                return
            self._bereit.set()
            nachricht = wintypes.MSG()
            try:
                while user32.GetMessageW(ctypes.byref(nachricht), None, 0, 0) > 0:
                    pass
            finally:
                user32.UnhookWindowsHookEx(haken)

        self._faden = threading.Thread(target=lauf, name="diktat2-tastenhaken", daemon=True)
        self._faden.start()
        if not self._bereit.wait(5.0) or self._fehler is not None:
            raise QuelleFehler("Der Tastaturhaken von Windows ließ sich nicht setzen. "
                               "Die Diktiertaste funktioniert nicht.")

    def lebt(self):
        return self._faden is not None and self._faden.is_alive()

    def tastenzustand(self):
        _, _, user32, _, _, _ = self._api or self._klassen()
        return {vk for vk in range(8, 255) if user32.GetAsyncKeyState(vk) & 0x8000}

    def schliessen(self):
        if self._api is not None and self._thread_id is not None and self.lebt():
            user32 = self._api[2]
            user32.PostThreadMessageW(self._thread_id, 0x12, 0, 0)   # WM_QUIT
            self._faden.join(2.0)


class WindowsQuelle:
    """Quelle für Tastenereignisse unter Windows; gleiche Schnittstelle wie XInputQuelle."""

    def __init__(self, haken=None, uhr=time.monotonic, belegung=None):
        self._belegung = belegung or tastenbelegung.standard()
        self._haken = haken or LLHaken()
        self._uhr = uhr
        self._warteschlange = queue.Queue(maxsize=WARTESCHLANGE)
        self._herzschlag = Herzschlag(uhr=uhr)
        self._abgleichquelle = AbgleichQuelle(self._lesen, Abgleich(self.tastaturzustand, uhr=uhr))
        self._haken.starten(self._rueckruf)

    def _rueckruf(self, nachricht, flags, vk):
        eintrag = ereignis_aus_hook(nachricht, flags, vk, self._belegung)
        if eintrag is None:
            return
        try:
            self._warteschlange.put_nowait(eintrag)
        except queue.Full:
            logger.error("Tastenereignisse laufen über; eines wurde verworfen")

    def ereignis(self, frist=None):
        return self._abgleichquelle.ereignis(frist)

    def _lesen(self, frist=None):
        ende = None if frist is None else self._uhr() + frist
        while True:
            self._herzschlag.takt()
            if not self._haken.lebt() and self._warteschlange.empty():
                logger.error("Tastaturhaken ist nicht mehr aktiv")
                raise QuelleFehler("Der Tastaturhaken von Windows ist ausgefallen.")
            warte = min(self._herzschlag.wartezeit(), 1.0)
            if ende is not None:
                warte = min(warte, max(0.0, ende - self._uhr()))
            try:
                eintrag = self._warteschlange.get(timeout=warte)
            except queue.Empty:
                if ende is not None and self._uhr() >= ende:
                    return None
                continue
            self._herzschlag.zaehlen()
            return eintrag

    def tastaturzustand(self):
        return self._haken.tastenzustand()

    def schliessen(self):
        try:
            self._haken.schliessen()
        except Exception:
            logger.exception("Tastaturhaken ließ sich nicht schließen")
