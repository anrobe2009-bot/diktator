"""Einstieg: python -m diktat2.steuern."""

import logging
import sys
from pathlib import Path

logger = logging.getLogger("diktat2.steuern.einstieg")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from steuern.lauf import haupt
except ImportError:
    logger.error("Steuerprozess nicht ladbar")
    print("Fehler: Der Steuerprozess lässt sich nicht laden.", file=sys.stderr)
    sys.exit(1)

sys.exit(haupt())
