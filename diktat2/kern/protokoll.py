"""Dateiprotokoll ohne Nebenwirkungen beim Import."""

import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path

from plattform import pfade, rechte


class _PrivaterRotierer(RotatingFileHandler):
    """Rotierende Logdatei, die auch nach dem Rotieren nur dem Besitzer gehört (600)."""

    def _open(self):
        fd = os.open(self.baseFilename, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.close(fd)
        rechte.pfad_privat(self.baseFilename)
        return super()._open()


def protokoll_einrichten() -> logging.Logger:
    """Den Anwendungslogger einrichten; wiederholte Aufrufe duplizieren nichts."""
    logger = logging.getLogger("diktat2")
    try:
        vorgabe = os.environ.get("DIKTAT2_LOG_DATEI")
        datei = (Path(vorgabe).expanduser() if vorgabe else pfade.protokoll_datei())
        datei = datei.absolute()
        for handler in logger.handlers:
            if handler.name == "diktat2.datei" and handler.baseFilename == str(datei):
                return logger
        if not datei.parent.exists():
            datei.parent.mkdir(parents=True, exist_ok=True)
            rechte.pfad_privat(datei.parent, ordner=True)
        handler = _PrivaterRotierer(datei, maxBytes=1_000_000, backupCount=3,
                                    encoding="utf-8")
        handler.name = "diktat2.datei"
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s"))
        for bisher in list(logger.handlers):
            if bisher.name == "diktat2.datei":
                logger.removeHandler(bisher)
                bisher.close()
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        return logger
    except (OSError, ValueError):
        logging.getLogger(__name__).exception("Protokoll konnte nicht eingerichtet werden")
        raise
