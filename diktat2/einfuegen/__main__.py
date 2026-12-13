"""Einstieg: python -m diktat2.einfuegen [--terminal], Text auf der Standardeingabe.

Bei Erfolg steht die Zeile FERTIG auf der Standardausgabe (Eingang für den
Tonprozess), sonst FEHLER. Der Text selbst wird nie ausgegeben oder protokolliert.
"""

import argparse
import logging
import sys
from pathlib import Path

logger = logging.getLogger("diktat2.einfuegen.einstieg")

# Der Kern wird als Paket "kern" geladen, wie in __main__ des Tonprozesses und in den Tests.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from kern.protokoll import protokoll_einrichten
    from einfuegen.ablauf import einfuegen
except ImportError:
    logger.exception("Einfügeprozess nicht ladbar")
    print("Fehler: Der Einfügeprozess lässt sich nicht laden.", file=sys.stderr)
    sys.exit(1)

ERFOLG = 0
FEHLER = 1


def haupt(argumente=None, eingang=None, ausgang=None, ausfuehrer=None):
    """Text lesen, einfügen, Ergebniszeile schreiben; Rückgabe ist der Exitcode."""
    eingang = eingang or sys.stdin
    ausgang = ausgang or sys.stdout
    parser = argparse.ArgumentParser(prog="diktat2.einfuegen")
    parser.add_argument("--terminal", action="store_true",
                        help="Im Terminal mit Strg+Umschalt+V einfügen")
    optionen = parser.parse_args(argumente)
    try:
        protokoll_einrichten()
        text = eingang.read().rstrip("\r\n")
        erfolg = einfuegen(text, terminal=optionen.terminal, ausfuehrer=ausfuehrer)
    except (OSError, ValueError):
        logger.exception("Einfügen nicht möglich")
        erfolg = False
    print("FERTIG" if erfolg else "FEHLER", file=ausgang, flush=True)
    return ERFOLG if erfolg else FEHLER


if __name__ == "__main__":
    sys.exit(haupt())
