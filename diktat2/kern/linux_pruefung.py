"""Abhängigkeitsprüfung des gepackten Linux-Programms mit hörbarem Klartext.

Geprüft werden die Systemprogramme, die das Paket nicht mitliefert: xclip und xdotool
(Einfügen), ein Abspieler für die Töne (pw-play oder paplay) und ein Aufnahmewerkzeug.
Fehlt etwas, wirft `pruefen` einen `PaketFehler` mit einem ansagbaren Satz, der auch den
Installationsbefehl nennt. Ein fehlendes Mikrofon und eine Wayland-Sitzung sind Hinweise,
die der Start ansagt, ohne ihn zu verhindern. Kein Qt, kein Netz.
"""

import logging
import os
import shutil
import subprocess

from kern.paketpruefung import PaketFehler

logger = logging.getLogger("diktat2.linux_pruefung")
# (Programmnamen, Debian-Paket, wofür). Mehrere Namen: einer genügt.
ANFORDERUNGEN = (
    (("xclip",), "xclip", "zum Einfügen von Text"),
    (("xdotool",), "xdotool", "zum Einfügen von Text"),
    (("pw-play", "paplay"), "pipewire-bin oder pulseaudio-utils", "für die Töne"),
    (("pw-record", "parecord", "arecord"), "pipewire-bin, pulseaudio-utils oder alsa-utils",
     "für die Aufnahme"),
)
PAKETNAMEN = {"xclip": "xclip", "xdotool": "xdotool", "pw-play": "pipewire-bin",
              "pw-record": "pipewire-bin"}


def fehlende(suche=shutil.which):
    """Liste (Namen, Paket, wofür) der fehlenden Systemprogramme."""
    return [(" oder ".join(namen), paket, wofuer)
            for namen, paket, wofuer in ANFORDERUNGEN if not any(suche(n) for n in namen)]


def fehlertext(fehlt):
    """Ansagbarer Satz mit Installationsbefehl; leer, wenn nichts fehlt."""
    if not fehlt:
        return ""
    namen = ", ".join(name for name, _paket, _wofuer in fehlt)
    pakete = []
    for name, paket, _wofuer in fehlt:
        wahl = PAKETNAMEN.get(name.split(" oder ")[0], paket)
        if wahl not in pakete:
            pakete.append(wahl)
    return (f"Diktator kann nicht starten. Es fehlt: {namen}. "
            f"Bitte im Terminal eingeben: sudo apt install {' '.join(pakete)}.")


def sitzung_hinweis(umgebung=None):
    """Hinweistext, wenn die Tastenüberwachung voraussichtlich nicht greift; sonst leer."""
    umgebung = os.environ if umgebung is None else umgebung
    if not umgebung.get("DISPLAY"):
        return ("Es gibt keine grafische X-Sitzung. Der Diktator kann die Tasten nicht "
                "überwachen. Bitte bei der Anmeldung eine Sitzung mit Xorg wählen.")
    if umgebung.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        return ("Diese Sitzung läuft unter Wayland. Strg und Umschalt werden dort nicht in "
                "allen Fenstern erkannt. Für sicheres Diktieren bei der Anmeldung Xorg wählen.")
    return ""


def mikrofon_hinweis(suche=shutil.which, ausfuehren=subprocess.run):
    """Hinweistext, wenn pactl sicher kein Mikrofon meldet; bei Zweifel leer (kein Fehlalarm)."""
    if not suche("pactl"):
        return ""
    try:
        ergebnis = ausfuehren(["pactl", "list", "short", "sources"], capture_output=True,
                              text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        logger.warning("Mikrofonabfrage nicht möglich")
        return ""
    if ergebnis.returncode != 0:
        return ""
    zeilen = [z.split("\t") for z in ergebnis.stdout.splitlines() if z.strip()]
    eingaben = [z for z in zeilen if len(z) > 1 and not z[1].endswith(".monitor")]
    if eingaben:
        return ""
    logger.warning("Kein Mikrofon gemeldet")
    return "Es wurde kein Mikrofon gefunden. Bitte ein Mikrofon anschließen."


def pruefen(ansage, suche=shutil.which, umgebung=None, ausfuehren=subprocess.run):
    """Wirft PaketFehler bei fehlenden Programmen; sagt Hinweise an. Gibt die Hinweise zurück."""
    fehlt = fehlende(suche)
    if fehlt:
        for name, paket, wofuer in fehlt:
            logger.error("Es fehlt %s (%s), Paket %s", name, wofuer, paket)
        raise PaketFehler(fehlertext(fehlt))
    hinweise = [h for h in (sitzung_hinweis(umgebung), mikrofon_hinweis(suche, ausfuehren)) if h]
    for text in hinweise:
        logger.warning("Hinweis: %s", text)
        ansage(text)
    return hinweise
