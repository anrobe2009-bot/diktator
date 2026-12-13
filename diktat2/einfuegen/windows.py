"""Einfügen unter Windows: Zwischenablage per Win32 sichern, setzen, Strg+V senden, zurücksetzen.

Alle Formate der Zwischenablage, die als Speicherblock vorliegen (Text, HTML, Dateiliste,
Bild als DIB, eigene Formate), werden gesichert und danach wiederhergestellt. Nicht
sicherbar sind Formate, die nur als GDI-Handle existieren (CF_BITMAP, Metadateien, Paletten);
ein Bild kommt als CF_DIB/CF_DIBV5 mit zurück, daraus erzeugt Windows das Bitmap selbst.
Die Systemaufrufe liegen hinter `Win32` (austauschbar); Tests nutzen eine Attrappe.
Im Protokoll steht nie der Text, nur seine Länge.
"""

import logging
import time

logger = logging.getLogger("diktat2.einfuegen.windows")

CF_UNICODETEXT = 13
NICHT_SICHERBAR = frozenset({2, 3, 9, 14, 0x80})     # Bitmap, Metadatei, Palette, Owner-Display
GDI_BEREICH = range(0x300, 0x400)
WARTEZEIT = 0.5
OEFFNEN_VERSUCHE = 20
VK_STRG, VK_UMSCHALT, VK_ALT, VK_WIN, VK_V = 0x11, 0x10, 0x12, 0x5B, 0x56
MODIFIKATOREN = (VK_STRG, VK_UMSCHALT, VK_ALT, VK_WIN)


class Win32:
    """Echte Aufrufe über ctypes; nur unter Windows benutzbar."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.c = ctypes
        self.w = wintypes
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        u, k, vp = self.u, self.k, ctypes.c_void_p
        u.OpenClipboard.argtypes = [vp]
        u.OpenClipboard.restype = wintypes.BOOL
        u.CloseClipboard.restype = wintypes.BOOL
        u.EmptyClipboard.restype = wintypes.BOOL
        u.EnumClipboardFormats.argtypes = [wintypes.UINT]
        u.EnumClipboardFormats.restype = wintypes.UINT
        u.GetClipboardData.argtypes = [wintypes.UINT]
        u.GetClipboardData.restype = vp
        u.SetClipboardData.argtypes = [wintypes.UINT, vp]
        u.SetClipboardData.restype = vp
        u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        k.GlobalAlloc.restype = vp
        k.GlobalLock.argtypes = [vp]
        k.GlobalLock.restype = vp
        k.GlobalUnlock.argtypes = [vp]
        k.GlobalSize.argtypes = [vp]
        k.GlobalSize.restype = ctypes.c_size_t
        k.GlobalFree.argtypes = [vp]

    def oeffnen(self):
        return bool(self.u.OpenClipboard(None))

    def schliessen(self):
        self.u.CloseClipboard()

    def formate(self):
        liste, art = [], 0
        while True:
            art = self.u.EnumClipboardFormats(art)
            if not art:
                return liste
            liste.append(art)

    def lesen(self, art):
        handle = self.u.GetClipboardData(art)
        if not handle:
            return None
        groesse = self.k.GlobalSize(handle)
        zeiger = self.k.GlobalLock(handle)
        if not zeiger or not groesse:
            return None
        try:
            return self.c.string_at(zeiger, groesse)
        finally:
            self.k.GlobalUnlock(handle)

    def leeren(self):
        return bool(self.u.EmptyClipboard())

    def setzen(self, art, daten):
        handle = self.k.GlobalAlloc(0x0002, len(daten))      # GMEM_MOVEABLE
        if not handle:
            return False
        zeiger = self.k.GlobalLock(handle)
        if not zeiger:
            self.k.GlobalFree(handle)
            return False
        self.c.memmove(zeiger, daten, len(daten))
        self.k.GlobalUnlock(handle)
        if not self.u.SetClipboardData(art, handle):
            self.k.GlobalFree(handle)       # nur bei Misserfolg gehört der Block noch uns
            return False
        return True

    def gehalten(self, vk):
        return bool(self.u.GetAsyncKeyState(vk) & 0x8000)

    def tasten(self, ereignisse):
        """Sendet [(vk, gedrueckt)] mit SendInput als eine Folge."""
        c, w = self.c, self.w

        class MOUSEINPUT(c.Structure):
            _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD),
                        ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", c.c_size_t)]

        class KEYBDINPUT(c.Structure):
            _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD),
                        ("time", w.DWORD), ("dwExtraInfo", c.c_size_t)]

        class _Vereinigung(c.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

        class INPUT(c.Structure):
            _anonymous_ = ("u",)
            _fields_ = [("type", w.DWORD), ("u", _Vereinigung)]

        feld = (INPUT * len(ereignisse))()
        for nummer, (vk, unten) in enumerate(ereignisse):
            feld[nummer].type = 1
            feld[nummer].ki = KEYBDINPUT(vk, 0, 0 if unten else 0x0002, 0, 0)
        self.u.SendInput.argtypes = [w.UINT, c.POINTER(INPUT), c.c_int]
        self.u.SendInput.restype = w.UINT
        return self.u.SendInput(len(feld), feld, c.sizeof(INPUT)) == len(feld)


def _oeffnen(api, schlafen):
    for _ in range(OEFFNEN_VERSUCHE):
        if api.oeffnen():
            return True
        schlafen(0.05)
    return False


def sichern(api, schlafen=time.sleep):
    """Liste (Format, Bytes) aller sicherbaren Formate; leer, wenn nichts zu sichern ist.

    None heißt: Zwischenablage ließ sich nicht öffnen.
    """
    if not _oeffnen(api, schlafen):
        return None
    try:
        sicherung = []
        for art in api.formate():
            if art in NICHT_SICHERBAR or art in GDI_BEREICH:
                continue
            try:
                daten = api.lesen(art)
            except OSError:
                daten = None
            if daten:
                sicherung.append((art, daten))
        return sicherung
    finally:
        api.schliessen()


def wiederherstellen(api, sicherung, schlafen=time.sleep):
    if not sicherung:
        return True
    if not _oeffnen(api, schlafen):
        return False
    try:
        api.leeren()
        return all([api.setzen(art, daten) for art, daten in sicherung])
    finally:
        api.schliessen()


def text_setzen(api, text, schlafen=time.sleep):
    if not _oeffnen(api, schlafen):
        return False
    try:
        api.leeren()
        return api.setzen(CF_UNICODETEXT, text.encode("utf-16-le") + b"\0\0")
    finally:
        api.schliessen()


def einfuegetaste(api, terminal=False):
    """Strg+V (oder Strg+Umschalt+V im Terminal); gehaltene Modifikatoren werden vorher gelöst."""
    gehalten = [vk for vk in MODIFIKATOREN if api.gehalten(vk)]
    folge = [(vk, False) for vk in gehalten]
    folge.append((VK_STRG, True))
    if terminal:
        folge.append((VK_UMSCHALT, True))
    folge += [(VK_V, True), (VK_V, False)]
    if terminal:
        folge.append((VK_UMSCHALT, False))
    folge.append((VK_STRG, False))
    folge += [(vk, True) for vk in gehalten]
    return api.tasten(folge)


def einfuegen(text, terminal=False, api=None, schlafen=time.sleep):
    """Text ins aktive Fenster einfügen; True bei Erfolg, sonst False."""
    if not text:
        logger.info("Leerer Text, nichts eingefügt")
        return False
    api = api or Win32()
    logger.info("Einfügen von %d Zeichen (terminal=%s)", len(text), terminal)
    sicherung = sichern(api, schlafen)
    if sicherung is None:
        logger.error("Zwischenablage nicht zugreifbar")
        return False
    erfolg = False
    try:
        if not text_setzen(api, text, schlafen):
            logger.error("Zwischenablage nicht setzbar")
            return False
        if not einfuegetaste(api, terminal):
            logger.error("Einfügetaste nicht gesendet")
            return False
        erfolg = True
        schlafen(WARTEZEIT)
    except Exception:
        logger.exception("Einfügen gescheitert")
        return False
    finally:
        # Der Text ist schon eingefügt: ein Rücksetzfehler darf kein FEHLER werden.
        try:
            if sicherung and not wiederherstellen(api, sicherung, schlafen):
                logger.error("Zwischenablage nicht vollständig zurückgesetzt")
        except Exception:
            logger.exception("Zwischenablage nicht zurückgesetzt")
    return erfolg
