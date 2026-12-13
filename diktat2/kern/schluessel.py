"""Private OpenAI-Schlüsselablage für Diktator 2."""

import logging
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile

import plattform
from plattform import dpapi

logger = logging.getLogger("diktat2.schluessel")
PROJEKT = Path(__file__).resolve().parents[2]


def _datei(*, anlegen=False, name="schluessel"):
    ordner = Path.home() / ".config" / "diktator"
    if ordner.resolve().is_relative_to(PROJEKT):
        raise PermissionError("Schlüsselablage liegt im Projekt")
    if anlegen:
        ordner.mkdir(mode=0o700, parents=True, exist_ok=True)
    stand = ordner.lstat()
    if not stat.S_ISDIR(stand.st_mode) or stand.st_uid != os.getuid() or (
        stat.S_IMODE(stand.st_mode) != 0o700
    ):
        raise PermissionError("Schlüsselordner muss privat sein (700)")
    return ordner / name


def _privat_lesen(name="schluessel", *, warnen=True):
    if plattform.ist_windows():
        return dpapi.lesen(name, warnen=warnen)   # DPAPI, an das Windows-Konto gebunden
    try:
        datei = _datei(name=name)
        fd = os.open(datei, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, encoding="utf-8") as quelle:
            stand = os.fstat(quelle.fileno())
            if not stat.S_ISREG(stand.st_mode) or stand.st_uid != os.getuid() or (
                stat.S_IMODE(stand.st_mode) != 0o600
            ):
                raise PermissionError("Schlüsseldatei muss privat sein (600)")
            return quelle.read().strip()
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeError, RuntimeError):
        if warnen:
            logger.warning("Schlüsselablage konnte nicht gelesen werden.")
        return ""


def lesen():
    return _privat_lesen()


def openrouter_lesen():
    wert = _privat_lesen("openrouter.key", warnen=False)
    if wert:
        return wert
    bisher = _privat_lesen(warnen=False)
    return bisher if bisher.startswith("sk-or-") else ""


def lesen_von(name):
    return _privat_lesen(name, warnen=False)


def speichern(wert, name="schluessel"):
    if plattform.ist_windows():
        dpapi.speichern(wert, name)
        return
    datei = _datei(anlegen=True, name=name)
    temporaer = None
    try:
        with NamedTemporaryFile(dir=datei.parent, mode="w", encoding="utf-8",
                                delete=False) as ziel:
            temporaer = Path(ziel.name)
            os.fchmod(ziel.fileno(), 0o600)
            ziel.write(wert.strip())
        temporaer.replace(datei)
    finally:
        if temporaer is not None:
            temporaer.unlink(missing_ok=True)


def loeschen():
    if plattform.ist_windows():
        dpapi.loeschen()
        return
    try:
        _datei().unlink(missing_ok=True)
    except FileNotFoundError:
        pass


def status():
    return "hinterlegt" if lesen() else "nicht hinterlegt"
