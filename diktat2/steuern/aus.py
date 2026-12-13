"""Hörbarer Abschluss beim Ausschalten: der vorhandene Endton (784 Hz) über die Tonausgabe.

Es werden keine neuen Töne erzeugt. `klang.werte_fertig` und `wiedergabe.befehl_fuer`
bleiben unverändert; hier werden sie nur für einen einzelnen, abgekoppelten Aufruf benutzt.
Fehler stoppen nie das Ausschalten, sie landen im Protokoll.
"""

import logging
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

logger = logging.getLogger("diktat2.steuern.aus")
KERN_ORDNER = Path(__file__).resolve().parents[1]


def endton_spielen(suche=shutil.which, popen=subprocess.Popen):
    """Spielt den Endton einmal ab; True, wenn der Player gestartet wurde."""
    try:
        if str(KERN_ORDNER) not in sys.path:
            sys.path.insert(0, str(KERN_ORDNER))
        from kern import einstellungen
        from ton import klang, wiedergabe
        werkzeug = wiedergabe.werkzeug_suchen(suche)
        if werkzeug is None:
            logger.warning("Kein Wiedergabewerkzeug für den Endton gefunden.")
            return False
        werte = klang.werte_fertig(klang.lautstaerke_lesen()) + klang.stille(klang.NACHLAUF)
        ziel = einstellungen.laden().ton_ausgang
        befehl = wiedergabe.befehl_fuer(werkzeug, False, ziel)
        befehl[0] = suche(werkzeug) or befehl[0]    # genau der gefundene Player, nie ein anderer
        with tempfile.TemporaryFile() as datei:
            datei.write(klang.wav_aus(werte))
            datei.flush()
            datei.seek(0)
            popen(befehl, stdin=datei, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                  start_new_session=True, close_fds=True)
        return True
    except (ImportError, OSError, ValueError, subprocess.SubprocessError):
        logger.exception("Endton beim Ausschalten nicht abspielbar.")
        return False
