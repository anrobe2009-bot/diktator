"""Desktopzugriffe verhindern, bevor getestete Module importiert werden."""

import atexit
import logging
import os
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["NO_AT_BRIDGE"] = "1"
os.environ["QT_ACCESSIBILITY"] = "0"
os.environ.pop("DISPLAY", None)
os.environ.pop("WAYLAND_DISPLAY", None)

try:
    _temporaer = tempfile.TemporaryDirectory(prefix="diktat2-test-")
    os.environ["DIKTAT2_LOG_DATEI"] = str(Path(_temporaer.name) / "diktat2.log")
    os.environ["DIKTAT2_MOTOR_DATEI"] = str(Path(_temporaer.name) / "letzter_motor.json")
    os.environ["DIKTAT2_HILFE_DATEI"] = str(Path(_temporaer.name) / "hilfe_gesehen")
    # Hilfe gilt als schon angesagt: Tests, die das Fenster öffnen, sprechen nie.
    Path(os.environ["DIKTAT2_HILFE_DATEI"]).write_text("1\n", encoding="utf-8")
except OSError:
    logging.getLogger(__name__).exception("Stille Testumgebung konnte nicht angelegt werden")
    raise


def _aufraeumen() -> None:
    logging.shutdown()
    try:
        _temporaer.cleanup()
    except OSError:
        logging.getLogger(__name__).exception("Testverzeichnis konnte nicht entfernt werden")


atexit.register(_aufraeumen)
