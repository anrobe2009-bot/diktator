"""Einstieg: python -m diktat2.taste (aus dem Ordner über diktat2)."""

import logging
import sys
from pathlib import Path

logger = logging.getLogger("diktat2.taste.einstieg")

# Der Kern wird als Paket "kern" geladen, wie in __main__ des Kerns und in den Tests.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from kern import tastenbelegung
    from taste.lauf import haupt
except ImportError:
    logger.exception("Tastenprozess nicht ladbar")
    print("Fehler: Der Tastenprozess lässt sich nicht laden.", file=sys.stderr)
    sys.exit(1)

sys.exit(haupt(belegung=tastenbelegung.aus_einstellungen()))
