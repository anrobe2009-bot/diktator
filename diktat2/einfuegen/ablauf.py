"""Einfügen über die Zwischenablage: sichern, setzen, Taste senden, zurücksetzen.

Alle Systemaufrufe laufen über einen austauschbaren Ausführer
`ausfuehrer(befehl, eingabe) -> (code, ausgabe)`. Im Protokoll steht nie der
Text, nur seine Länge.
"""

import logging
import re
import subprocess
import time

import plattform

logger = logging.getLogger("diktat2.einfuegen.ablauf")

# Sekunden zwischen Einfügetaste und Zurücksetzen. Das Zielprogramm holt die Ablage
# erst nach der Taste und ohne Rückmeldung; 0,15 s waren ein ungemessener Festwert.
WARTEZEIT = 0.5
FRIST = 3.0
LESEN = ["xclip", "-selection", "clipboard", "-o"]
SCHREIBEN = ["xclip", "-selection", "clipboard", "-i"]
ZIELE = LESEN + ["-t", "TARGETS"]
# Nur solche Formatnamen werden als Argument an xclip übergeben.
FORMATNAME = re.compile(r"[A-Za-z0-9.+_-]+/[A-Za-z0-9.+_-]+")
TASTE = ["xdotool", "key", "--clearmodifiers", "ctrl+v"]
TASTE_TERMINAL = ["xdotool", "key", "--clearmodifiers", "ctrl+shift+v"]


def system_ausfuehrer(befehl, eingabe=None):
    """Befehl wirklich starten; (Code, Ausgabe) zurück, Code -1 wenn nicht startbar."""
    try:
        if eingabe is None:
            fertig = subprocess.run(befehl, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, timeout=FRIST)
            return fertig.returncode, fertig.stdout
        # xclip -i bleibt im Hintergrund und hält die Ausgabe offen: nichts abfangen.
        fertig = subprocess.run(befehl, input=eingabe, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=FRIST)
        return fertig.returncode, b""
    except (OSError, subprocess.SubprocessError):
        logger.warning("Aufruf von %s gescheitert", befehl[0])
        return -1, b""


def _binaeres_ziel(ausgabe):
    """Bild oder Dateiliste unter den Formaten der Ablage wählen, sonst None.

    xclip bietet pro Aufruf nur ein Format an; mehrere Formate gleichzeitig
    wiederherzustellen ist damit nicht möglich. Bilder und Dateilisten gehen vor,
    weil sie als Text nicht zu sichern sind.
    """
    ziele = [zeile.strip() for zeile in ausgabe.decode("utf-8", "replace").splitlines()]
    ziele = [z for z in ziele if FORMATNAME.fullmatch(z)]
    if "image/png" in ziele:
        return "image/png"
    for ziel in ziele:
        if ziel.startswith("image/"):
            return ziel
    return "text/uri-list" if "text/uri-list" in ziele else None


def _sichern(ausfuehrer):
    """(Schreibbefehl, Daten) der aktuellen Ablage oder None, wenn nichts zu sichern ist."""
    code, ausgabe = ausfuehrer(ZIELE, None)
    ziel = _binaeres_ziel(ausgabe) if code == 0 else None
    if ziel:
        code, daten = ausfuehrer(LESEN + ["-t", ziel], None)
        if code == 0 and daten:
            logger.info("Zwischenablage gesichert als %s (%d Bytes)", ziel, len(daten))
            return SCHREIBEN + ["-t", ziel], daten
        logger.warning("Format %s der Zwischenablage nicht lesbar, es bleibt bei Text", ziel)
    code, daten = ausfuehrer(LESEN, None)
    if code != 0 or not daten:
        return None
    return SCHREIBEN, daten


def einfuegen(text, terminal=False, ausfuehrer=None, schlafen=time.sleep):
    """Text ins aktive Fenster einfügen; True bei Erfolg, sonst False."""
    if not text:
        logger.info("Leerer Text, nichts eingefügt")
        return False
    if ausfuehrer is None and plattform.ist_windows():
        from einfuegen import windows
        return windows.einfuegen(text, terminal=terminal, schlafen=schlafen)
    ausfuehrer = ausfuehrer or system_ausfuehrer
    logger.info("Einfügen von %d Zeichen (terminal=%s)", len(text), terminal)

    sicherung = _sichern(ausfuehrer)
    erfolg = False
    try:
        code, _ = ausfuehrer(SCHREIBEN, text.encode("utf-8"))
        if code != 0:
            logger.error("Zwischenablage nicht setzbar (Code %s)", code)
            return False
        code, _ = ausfuehrer(TASTE_TERMINAL if terminal else TASTE, None)
        if code != 0:
            logger.error("Einfügetaste nicht gesendet (Code %s)", code)
            return False
        erfolg = True
        schlafen(WARTEZEIT)
    except Exception:
        logger.exception("Einfügen gescheitert")
        return False
    finally:
        if sicherung:
            # Der Text ist schon eingefügt: ein Rücksetzfehler darf kein FEHLER
            # werden, sonst käme es zum Doppeldiktat. Er steht nur im Log.
            try:
                code, _ = ausfuehrer(*sicherung)
                if code != 0:
                    logger.error("Zwischenablage nicht zurückgesetzt (Code %s)", code)
            except Exception:
                logger.exception("Zwischenablage nicht zurückgesetzt")
    return erfolg
