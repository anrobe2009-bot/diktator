"""Einstieg: python -m diktat2 (aus dem Ordner über diktat2)."""

import logging
import sys
from pathlib import Path

logger = logging.getLogger("diktat2.einstieg")

# Der Kern wird als Paket "kern" geladen, wie in den Tests.
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from kern.befehl import haupt
except ImportError:
    logger.exception("Kern nicht ladbar")
    print("Fehler: Der Kern von Diktat2 lässt sich nicht laden.", file=sys.stderr)
    sys.exit(1)

sys.exit(haupt())
