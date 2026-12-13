"""Doppelstart-Schutz per benanntem Mutex (Windows).

`api` ist austauschbar: (erzeugen(name) -> (handle, existierte_schon), schliessen(handle)).
Gehalten wird der Mutex, solange das Objekt lebt (bis `freigeben`).
"""

import logging

logger = logging.getLogger("diktat2.plattform.einzelstart")
NAME = "Local\\Diktator-Einzelstart"
FEHLER_BEREITS_VORHANDEN = 183


def _echte_api():
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

    def erzeugen(name):
        handle = kernel32.CreateMutexW(None, False, name)
        if not handle:
            raise OSError("Mutex nicht anlegbar")
        return handle, ctypes.get_last_error() == FEHLER_BEREITS_VORHANDEN

    return erzeugen, kernel32.CloseHandle


class Einzelstart:
    def __init__(self, name=NAME, api=None):
        self._name = name
        self._api = api
        self._handle = None
        self.schon_aktiv = False

    def belegen(self):
        """True, wenn dies die einzige Instanz ist. Bei Fehlern False und protokolliert."""
        try:
            erzeugen, _ = self._api or _echte_api()
            self._handle, vorhanden = erzeugen(self._name)
        except (OSError, AttributeError, ImportError):
            logger.exception("Doppelstart-Schutz nicht möglich")
            self.schon_aktiv = False
            return False
        self.schon_aktiv = vorhanden
        if vorhanden:
            self.freigeben()
            return False
        return True

    def freigeben(self):
        handle, self._handle = self._handle, None
        if handle is not None:
            try:
                (self._api or _echte_api())[1](handle)
            except (OSError, AttributeError):
                logger.exception("Mutex nicht freigegeben")
