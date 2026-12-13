"""Autostart unter Windows: Eintrag im Run-Schlüssel des Benutzers (HKCU), Standard AUS.

Der Run-Schlüssel braucht keine Administratorrechte. `registry` ist austauschbar
(Objekt mit `lesen(name)`, `schreiben(name, wert)`, `loeschen(name)`).
"""

import logging
import subprocess

from . import programm_befehl

logger = logging.getLogger("diktat2.plattform.autostart")
SCHLUESSEL = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Diktator"


def befehl_text(exe=None, argumente=("starten",)):
    """Befehlszeile für den Run-Eintrag; Pfade in Anführungszeichen."""
    return subprocess.list2cmdline(
        [str(exe), *argumente] if exe else programm_befehl(*argumente))


class Registrierung:
    def __init__(self):
        import winreg
        self._w = winreg

    def _oeffnen(self, recht):
        return self._w.OpenKey(self._w.HKEY_CURRENT_USER, SCHLUESSEL, 0, recht)

    def lesen(self, name):
        try:
            with self._oeffnen(self._w.KEY_READ) as schluessel:
                return self._w.QueryValueEx(schluessel, name)[0]
        except FileNotFoundError:
            return None

    def schreiben(self, name, wert):
        with self._oeffnen(self._w.KEY_SET_VALUE) as schluessel:
            self._w.SetValueEx(schluessel, name, 0, self._w.REG_SZ, wert)

    def loeschen(self, name):
        try:
            with self._oeffnen(self._w.KEY_SET_VALUE) as schluessel:
                self._w.DeleteValue(schluessel, name)
        except FileNotFoundError:
            pass


def ist_an(registry=None):
    try:
        return (registry or Registrierung()).lesen(NAME) is not None
    except (OSError, ImportError):
        logger.exception("Autostart-Zustand nicht lesbar")
        return False


def setzen(an, registry=None, befehl=None):
    """Ein- oder ausschalten; True bei Erfolg."""
    try:
        registry = registry or Registrierung()
        if an:
            registry.schreiben(NAME, befehl or befehl_text())
        else:
            registry.loeschen(NAME)
        return True
    except (OSError, ImportError):
        logger.exception("Autostart nicht änderbar")
        return False
