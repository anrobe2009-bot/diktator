"""Kommandozeile des Kerns: aufnehmen, erkennen, diktieren.

Aufruf aus dem Projektordner: python -m diktat2 diktieren
Auf die Standardausgabe kommt nur das Ergebnis; Meldungen gehen ruhig und kurz
auf die Fehlerausgabe. Erkannter Text erscheint nie im Protokoll.
"""

import argparse
from dataclasses import replace
import logging
import math
import shutil
import sys
import threading
import time
from pathlib import Path

from kern import aufnahme, diagnose, einstellungen, erkennen, letzter_motor, motor
from kern.protokoll import protokoll_einrichten

logger = logging.getLogger("diktat2.befehl")

ERFOLG = 0
FEHLER = 1
FALSCHER_AUFRUF = 2
KEIN_MIKROFON = 3
MODELL_FEHLT = 4
LEERE_AUFNAHME = 5
KEIN_TEXT_NACH_FILTER = 6
ABGEBROCHEN = 130


def _sekunden(wert):
    try:
        zahl = float(wert)
    except ValueError:
        raise argparse.ArgumentTypeError("eine Zahl erwartet") from None
    if not 0 < zahl <= aufnahme.HOECHSTDAUER:
        raise argparse.ArgumentTypeError(
            f"größer als 0 und höchstens {aufnahme.HOECHSTDAUER:g} erwartet")
    return zahl


def _parser():
    parser = argparse.ArgumentParser(
        prog="python -m diktat2", description="Diktat2-Kern ohne Fenster")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    auf = befehle.add_parser("aufnehmen", help="feste Zeit vom Mikrofon aufnehmen")
    auf.add_argument("--sekunden", type=_sekunden, required=True)
    auf.add_argument("--ziel", type=Path, default=Path("aufnahme.wav"),
                     help="WAV-Datei, die neu angelegt wird (Vorgabe aufnahme.wav)")
    erk = befehle.add_parser("erkennen", help="WAV-Datei in Text umsetzen")
    erk.add_argument("datei", type=Path)
    erk.add_argument("--wortliste")
    dik = befehle.add_parser("diktieren", help="aufnehmen bis zur Stopp-Datei, dann erkennen")
    dik.add_argument("--stopp-datei", type=Path,
                     help="Datei, deren Entstehen die Aufnahme beendet "
                          "(Vorgabe: im eigenen temporären Ordner)")
    dik.add_argument("--hoechstens", type=_sekunden, default=aufnahme.HOECHSTDAUER)
    dik.add_argument("--wortliste")
    dik.add_argument("--anfang-verwerfen", type=_sekunden, default=0.0,
                     help="Startton samt Reserve vor der Erkennung entfernen (Sekunden)")
    dik.add_argument("--startton-zeit", type=_zeitpunkt,
                     help="Monotoner Sendezeitpunkt des Starttons; Startaufwand nicht abschneiden")
    befehle.add_parser("einstellungen", help="Einstellungsfenster öffnen")
    befehle.add_parser("starten", help="Diktator in einem Prozess starten (Windows)")
    befehle.add_parser("aus", help="Laufenden Diktator beenden (Windows)")
    return parser


def _zeitpunkt(wert):
    try:
        zahl = float(wert)
        if not math.isfinite(zahl) or zahl < 0:
            raise ValueError()
        return zahl
    except ValueError:
        raise argparse.ArgumentTypeError("gültigen monotonen Zeitpunkt erwartet") from None


def _erkennen(datei, modell, wortliste, anfang_verwerfen=0.0, auswahl=None):
    if auswahl is None:
        auswahl = einstellungen.laden(erkennen.EINSTELLUNGEN_DATEI)
    if modell is not None:
        auswahl = replace(auswahl, motor="lokal", erkennung="bisher")
    def lokal():
        return erkennen.erkennen(datei, modell=modell, modellname=auswahl.modell,
                                 wortliste=wortliste, anfang_verwerfen=anfang_verwerfen)

    def melden(meldung):
        print(meldung, file=sys.stderr, flush=True)

    text = motor.erkennen(datei, auswahl, lokal=lokal, melden=melden,
                          anfang_verwerfen=anfang_verwerfen)
    logger.info("Text erkannt: %d Zeichen", len(text))
    if auswahl.motor_ansagen:
        letzter_motor.ansagen(letzter_motor.ansage_text(letzter_motor.lesen()))
    diagnose.sichern(datei, text, erkennen.EINSTELLUNGEN_DATEI)
    return text


def _vorladen(modellname):
    """Modell schon während der Aufnahme laden; Fehler meldet später erkennen()."""
    try:
        erkennen.modell_laden(modellname)
    except erkennen.ErkennungsFehler:
        pass


def _aufnehmen(auswahl, prozess_fabrik, werkzeug):
    ziel = auswahl.ziel
    if ziel.exists():
        logger.error("Ziel gibt es schon: %s", ziel)
        raise aufnahme.AufnahmeFehler(f"{ziel} gibt es schon, bitte ein anderes Ziel wählen.")
    frist = time.monotonic() + auswahl.sekunden
    with aufnahme.Arbeitsordner() as ordner:
        wav = aufnahme.aufnehmen(ordner.datei("aufnahme.wav"),
                                 lambda: time.monotonic() >= frist,
                                 prozess_fabrik=prozess_fabrik, werkzeug=werkzeug)
        shutil.move(str(wav), str(ziel))
    print(ziel.resolve())


def _diktieren(auswahl, modell, prozess_fabrik, werkzeug):
    fremde_stopp_datei = auswahl.stopp_datei is not None
    if fremde_stopp_datei and auswahl.stopp_datei.exists():
        logger.error("Stopp-Datei gibt es schon: %s", auswahl.stopp_datei)
        raise aufnahme.AufnahmeFehler("Die Stopp-Datei gibt es schon, bitte erst entfernen.")
    vorladen = None
    einstellung = einstellungen.laden(erkennen.EINSTELLUNGEN_DATEI)
    if modell is None and einstellung.erkennung == "bisher" and einstellung.motor == "lokal":
        vorladen = threading.Thread(target=_vorladen, args=(einstellung.modell,),
                                    name="diktat2-vorladen", daemon=True)
        vorladen.start()
    with aufnahme.Arbeitsordner() as ordner:
        stopp = auswahl.stopp_datei if fremde_stopp_datei else ordner.datei("stopp")
        print(f"Aufnahme läuft. Zum Beenden die Datei anlegen: {stopp}",
              file=sys.stderr, flush=True)
        aufnahmestart = []
        wav = aufnahme.aufnehmen(ordner.datei("aufnahme.wav"), stopp.exists,
                                 hoechstens=auswahl.hoechstens,
                                 prozess_fabrik=prozess_fabrik, werkzeug=werkzeug,
                                 beginn_melden=aufnahmestart.append)
        if vorladen is not None:
            vorladen.join()
        verwerfen = auswahl.anfang_verwerfen
        if auswahl.startton_zeit is not None:
            # Der Ton wird vor dem Kernstart gesendet. Bereits vergangene Tonzeit
            # liegt vor der WAV-Datei und darf keine Sprachproben mehr kosten.
            vergangen = max(0.0, aufnahmestart[0] - auswahl.startton_zeit)
            verwerfen = max(0.0, verwerfen - vergangen)
            logger.info("Startton: %.3f s vor Aufnahmebeginn, verbleibender Schnitt %.3f s",
                        vergangen, verwerfen)
        text = _erkennen(wav, modell, auswahl.wortliste, verwerfen, einstellung)
        if not text.strip():
            logger.info("Kein Text nach der Nachbearbeitung; nichts eingefügt")
            return KEIN_TEXT_NACH_FILTER
        print(text)
        return ERFOLG


def haupt(argumente=None, *, modell=None, prozess_fabrik=None, werkzeug=None) -> int:
    """`modell`, `prozess_fabrik` und `werkzeug` sind Testattrappen."""
    argumente = sys.argv[1:] if argumente is None else argumente
    try:
        protokoll_einrichten()
    except (OSError, ValueError):
        print("Fehler: Das Protokoll lässt sich nicht anlegen.", file=sys.stderr)
        return FEHLER
    try:
        auswahl = _parser().parse_args(argumente)
    except SystemExit as ende:
        return ende.code
    logger.info("Befehl %s", auswahl.befehl)
    try:
        if auswahl.befehl == "aufnehmen":
            _aufnehmen(auswahl, prozess_fabrik, werkzeug)
        elif auswahl.befehl == "erkennen":
            print(_erkennen(auswahl.datei, modell, auswahl.wortliste))
        elif auswahl.befehl in ("starten", "aus"):
            from steuern import einprozess

            return einprozess.starten() if auswahl.befehl == "starten" else einprozess.aus()
        elif auswahl.befehl == "einstellungen":
            try:
                from diktat2.einstellungsmenue import oeffnen
            except ImportError:     # gepacktes Windows-Paket ohne Paket "diktat2"
                from einstellungsmenue import oeffnen

            return oeffnen()
        else:
            return _diktieren(auswahl, modell, prozess_fabrik, werkzeug)
        return ERFOLG
    except (aufnahme.KeinMikrofon, erkennen.ModellFehlt,
            aufnahme.LeereAufnahme, erkennen.LeereAufnahme) as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return {aufnahme.KeinMikrofon: KEIN_MIKROFON, erkennen.ModellFehlt: MODELL_FEHLT
                }.get(type(fehler), LEERE_AUFNAHME)
    except (aufnahme.AufnahmeFehler, erkennen.ErkennungsFehler) as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return FEHLER
    except KeyboardInterrupt:
        logger.info("Abgebrochen")
        print("Abgebrochen.", file=sys.stderr)
        return ABGEBROCHEN
    except Exception:
        logger.exception("Unerwarteter Fehler")
        print("Fehler: unerwartet, Einzelheiten im Protokoll.", file=sys.stderr)
        return FEHLER
