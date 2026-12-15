"""Einstieg des gepackten Programms ohne Konsolenfenster (Windows und Linux, PyInstaller).

Ohne Argument startet der Diktator; `einstellungen` und `aus` öffnen das Fenster
beziehungsweise beenden den laufenden Diktator.
"""

import logging
from pathlib import Path
import sys

logger = logging.getLogger("diktat2.diktator_pyw")

# Gleiche Pfadregel wie `python -m diktat2`: Kern, Taste, Ton ... liegen als Pakete neben dieser Datei.
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parent.parent))


def _linux_gepackt():
    return sys.platform.startswith("linux") and bool(getattr(sys, "frozen", False))


def _sprechen(text):
    from plattform import ansage
    return (ansage.linux_sprechen if _linux_gepackt() else ansage.sprechen)(text)


def _nicht_ladbar_ansagen():
    """Ohne Fenster und Konsole muss ein Blinder den Fehler hören, nie stilles Scheitern."""
    try:
        _sprechen("Diktator lässt sich nicht starten. Bitte Diktator neu installieren.")
    except Exception:
        logger.exception("Auch die Ansage ist nicht möglich")


def haupt():
    if sys.platform.startswith("linux"):
        from plattform import linux_umgebung     # vor allen anderen Modulen (Popen-Vorgabewerte)
        linux_umgebung.installieren()
    try:
        from kern.befehl import haupt as kern_haupt
    except ImportError:
        logger.exception("Kern nicht ladbar")
        _nicht_ladbar_ansagen()
        return 1
    argumente = sys.argv[1:] or ["starten"]
    if argumente[0] in ("--version", "--trockenlauf", "installiert"):
        return _hilfsbefehl(argumente)
    return kern_haupt(argumente)


def _hilfsbefehl(argumente):
    """Befehle für Installation und Bau; ohne Fenster und ohne Mikrofon."""
    ausgabe = argumente[argumente.index("--ausgabe") + 1] if "--ausgabe" in argumente[1:] else None
    if argumente[0] == "installiert":
        # Ansage nach der Installation (MSI): ohne Bildschirm muss man hören, wie man startet.
        ort = "im Anwendungsmenü" if _linux_gepackt() else "im Startmenü"
        _sprechen(f"Diktator ist installiert. Zum Starten {ort} Diktator wählen. "
                  "Danach mit Strg und Umschalt halten und sprechen.")
        return 0
    from kern import trockenlauf
    if argumente[0] == "--version":
        from steuern import VERSION_TEXT
        if ausgabe:
            Path(ausgabe).write_text(VERSION_TEXT + "\n", encoding="utf-8")
        else:
            print(VERSION_TEXT)
        return 0
    return trockenlauf.ausfuehren(ausgabe)


if __name__ == "__main__":
    sys.exit(haupt())
