"""Einstieg: python -m diktat2.ton (aus dem Ordner über diktat2), Zeilen auf der Standardeingabe."""

import logging
import sys
from pathlib import Path

logger = logging.getLogger("diktat2.ton.einstieg")

# Der Kern wird als Paket "kern" geladen, wie in __main__ des Tastenprozesses und in den Tests.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from ton.lauf import haupt
except ImportError:
    logger.exception("Tonprozess nicht ladbar")
    print("Fehler: Der Tonprozess lässt sich nicht laden.", file=sys.stderr)
    sys.exit(1)

sys.exit(haupt())
