"""Schlüsselablage unter Windows mit DPAPI (CryptProtectData), ohne zusätzliche Bibliothek.

Entscheidung: DPAPI statt Klartextdatei mit ACL. Der Schlüssel ist an das Windows-Konto
gebunden; eine kopierte Datei ist auf anderen Konten oder Rechnern wertlos, und es braucht
keine Verwaltungsrechte. Die ACL (icacls) kommt zusätzlich auf die Datei.
Die API-Aufrufe sind austauschbar (`api`), damit Tests ohne Windows laufen.
"""

import ctypes
import logging
import os
from pathlib import Path
import tempfile

from . import pfade, rechte

logger = logging.getLogger("diktat2.plattform.dpapi")
ENTROPIE = b"diktator-schluessel-v1"
NAME_ERLAUBT = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")


class _Blob(ctypes.Structure):
    _fields_ = [("laenge", ctypes.c_uint32), ("daten", ctypes.POINTER(ctypes.c_char))]


def _blob(daten):
    puffer = ctypes.create_string_buffer(daten, len(daten))
    return _Blob(len(daten), ctypes.cast(puffer, ctypes.POINTER(ctypes.c_char))), puffer


def _echte_api():
    """(schuetzen, entschuetzen) über crypt32; nur unter Windows aufrufbar."""
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    def umwandeln(funktion, daten):
        eingang, _halter = _blob(daten)
        entropie, _halter2 = _blob(ENTROPIE)
        ausgang = _Blob()
        if not funktion(ctypes.byref(eingang), None, ctypes.byref(entropie), None, None,
                        0x1, ctypes.byref(ausgang)):
            raise OSError("DPAPI-Aufruf gescheitert")
        try:
            return ctypes.string_at(ausgang.daten, ausgang.laenge)
        finally:
            kernel32.LocalFree(ausgang.daten)

    return (lambda d: umwandeln(crypt32.CryptProtectData, d),
            lambda d: umwandeln(crypt32.CryptUnprotectData, d))


def _datei(name, ordner):
    if not name or any(z not in NAME_ERLAUBT for z in name):
        raise ValueError("Ungültiger Name der Schlüsseldatei")
    return Path(ordner) / f"{name}.dpapi"


def speichern(wert, name="schluessel", ordner=None, api=None):
    schuetzen, _ = api or _echte_api()
    ordner = Path(pfade.konfig_ordner() if ordner is None else ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    rechte.pfad_privat(ordner, ordner=True)
    ziel = _datei(name, ordner)
    zwischen = None
    try:
        with tempfile.NamedTemporaryFile(dir=ordner, delete=False) as datei:
            zwischen = Path(datei.name)
            datei.write(schuetzen(wert.strip().encode("utf-8")))
        rechte.pfad_privat(zwischen)
        os.replace(zwischen, ziel)
        zwischen = None
    finally:
        if zwischen is not None:
            zwischen.unlink(missing_ok=True)


def lesen(name="schluessel", ordner=None, api=None, warnen=True):
    """Klartext des Schlüssels oder leerer Text. Fehler nennen nie den Inhalt."""
    ordner = Path(pfade.konfig_ordner() if ordner is None else ordner)
    try:
        ziel = _datei(name, ordner)
        roh = ziel.read_bytes()
    except FileNotFoundError:
        return ""
    except (OSError, ValueError):
        if warnen:
            logger.warning("Schlüsselablage konnte nicht gelesen werden.")
        return ""
    try:
        _, entschuetzen = api or _echte_api()
        return entschuetzen(roh).decode("utf-8").strip()
    except (OSError, UnicodeError, AttributeError):
        if warnen:
            logger.warning("Schlüssel lässt sich mit diesem Windows-Konto nicht entschlüsseln.")
        return ""


def loeschen(name="schluessel", ordner=None):
    ordner = Path(pfade.konfig_ordner() if ordner is None else ordner)
    _datei(name, ordner).unlink(missing_ok=True)
