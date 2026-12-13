#!/bin/sh
""":"
d=$(dirname "$0")/..
if [ -x "$d/.venv/bin/python3" ]; then exec "$d/.venv/bin/python3" "$0" "$@"; fi
exec python3 "$0" "$@"
":"""
"""Shell-Einstieg mit flock, Prozessprüfung und Fehlern über Python-logging.

Testbetrieb verlangt gemeinsam DIKTATOR_TEST_LAUFZEITORDNER und
DIKTATOR_TEST_BEFEHL (Pfad eines ausführbaren Ersatzprogramms ohne Argumente).
"""

import collections
import fcntl
import importlib.util
import json
import logging
import os
from pathlib import Path
import select
import shutil
import signal
import stat
import subprocess
import sys
import time


logger = logging.getLogger("diktator.start_stopp")
SKRIPT = Path(__file__).resolve()
PROJEKT = SKRIPT.parent.parent


def laufzeitordner():
    ersatz = os.environ.get("DIKTATOR_TEST_BEFEHL")
    testordner = os.environ.get("DIKTATOR_TEST_LAUFZEITORDNER")
    if bool(ersatz) != bool(testordner):
        raise ValueError("Testbefehl und Testlaufzeitordner nur gemeinsam verwenden")
    if testordner:
        ordner = Path(testordner)
        if not ordner.is_absolute():
            raise ValueError("Testlaufzeitordner muss absolut sein")
    else:
        basis = os.environ.get("XDG_RUNTIME_DIR")
        ordner = Path(basis) / "diktator" if basis else Path("/tmp") / f"diktator-{os.getuid()}"
    ordner.mkdir(mode=0o700, parents=False, exist_ok=True)
    stand = ordner.lstat()
    if not stat.S_ISDIR(stand.st_mode) or stand.st_uid != os.getuid() or stand.st_mode & 0o077:
        raise ValueError("Laufzeitordner ist nicht privat oder gehört einem anderen Benutzer")
    return ordner.resolve()


def rueckmeldung(text):
    print(text, file=sys.stderr, flush=True)
    if os.environ.get("DIKTATOR_TEST_LAUFZEITORDNER"):
        return
    befehl = None
    if shutil.which("spd-say"):
        befehl = ["spd-say", "--", text]
    else:
        ton = Path("/usr/share/sounds/freedesktop/stereo/complete.oga")
        for spieler in ("pw-play", "paplay"):
            if shutil.which(spieler) and ton.is_file():
                befehl = [spieler, str(ton)]
                break
    if befehl:
        try:
            subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
        except OSError:
            logger.exception("Hörbare Rückmeldung konnte nicht gestartet werden")


PROGRAMME = (
    ("xclip", "xclip", "zum Einfügen von Text"),
    ("xdotool", "xdotool", "zum Einfügen von Text"),
    ("pw-play", "pipewire-bin oder pipewire-audio-client-libraries", "für die Töne"),
)
AUFNAHME = ("pw-record", "parecord", "arecord")
MODULE = (
    ("PySide6", "PySide6 (pip install PySide6)", "für das Einstellungsfenster"),
    ("faster_whisper", "faster-whisper (pip install faster-whisper)", "für die Spracherkennung"),
    ("numpy", "numpy (pip install numpy)", "für die Spracherkennung"),
    ("Xlib", "python-xlib (pip install python-xlib)", "für die Tastenüberwachung"),
)


def fehlende_abhaengigkeiten(suche=shutil.which, modul=importlib.util.find_spec):
    """Liste (Name, Paket, wofür) der fehlenden Programme und Python-Module."""
    fehlt = [(name, paket, wofuer) for name, paket, wofuer in PROGRAMME if not suche(name)]
    if not any(suche(name) for name in AUFNAHME):
        fehlt.append(("pw-record, parecord oder arecord", "pipewire-bin oder alsa-utils",
                      "für die Aufnahme"))
    for name, paket, wofuer in MODULE:
        try:
            gefunden = modul(name) is not None
        except (ImportError, ValueError):
            gefunden = False
        if not gefunden:
            fehlt.append((name, paket, wofuer))
    return fehlt


def abhaengigkeiten_pruefen():
    """Wahr, wenn alles da ist; sonst Klartext hörbar und auf der Fehlerausgabe."""
    fehlt = fehlende_abhaengigkeiten()
    if not fehlt:
        return True
    for name, paket, wofuer in fehlt:
        print(f"Es fehlt {name} ({wofuer}). Installieren: {paket}", file=sys.stderr)
    namen = ", ".join(name for name, _paket, _wofuer in fehlt)
    rueckmeldung(f"Diktator kann nicht starten. Es fehlt: {namen}. "
                 "Die Einzelheiten stehen im Terminal und in der README.")
    return False


def erststart_marke():
    basis = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(basis) / "diktat2" / "erststart.erledigt"


def bereit_melden():
    """Beim ersten Start mit Bedienhinweis, danach kurz; im Testbetrieb immer kurz."""
    marke = erststart_marke()
    if os.environ.get("DIKTATOR_TEST_LAUFZEITORDNER") or marke.exists():
        rueckmeldung("Diktator gestartet")
        return
    rueckmeldung("Diktator ist bereit, mit Strg und Umschalt halten und sprechen")
    try:
        marke.parent.mkdir(parents=True, exist_ok=True)
        marke.write_text("1\n", encoding="ascii")
    except OSError:
        logger.exception("Erststart-Marke konnte nicht geschrieben werden")


def endton_melden():
    """Nach dem Ausschalten der vorhandene Endton; im Testbetrieb nur über DIKTATOR_TEST_PFAD."""
    suchpfad = os.environ.get("DIKTATOR_TEST_PFAD", "") if os.environ.get(
        "DIKTATOR_TEST_LAUFZEITORDNER") else None
    try:
        sys.path.insert(0, str(PROJEKT / "diktat2"))
        from steuern import aus
        aus.endton_spielen(suche=lambda name: shutil.which(name, path=suchpfad))
    except Exception:
        logger.exception("Endton beim Ausschalten nicht abspielbar")


def ausfall_melden(text):
    """Ausfall ins Log und, nur mit spd-say, hörbar; im Testbetrieb nur über DIKTATOR_TEST_PFAD."""
    logger.error(text)
    suchpfad = os.environ.get("DIKTATOR_TEST_PFAD", "") if os.environ.get(
        "DIKTATOR_TEST_LAUFZEITORDNER") else None
    programm = shutil.which("spd-say", path=suchpfad)
    if programm:
        try:
            subprocess.Popen([programm, "--", text], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True, close_fds=True)
        except OSError:
            logger.exception("Hörbare Ausfallmeldung konnte nicht gestartet werden")


def prozessdaten(pid, mit_befehl=False):
    """Startzeit schützt vor PID-Wiederverwendung; Zombies sind beendet."""
    try:
        prozess = Path("/proc") / str(pid)
        if prozess.stat().st_uid != os.getuid():
            return None
        felder = (prozess / "stat").read_text().rsplit(")", 1)[1].split()
        if felder[0] == "Z":
            return None
        return (int(felder[2]), int(felder[3]), felder[19],
                (prozess / "cmdline").read_bytes().split(b"\0")[:-1] if mit_befehl else [])
    except (OSError, ValueError, IndexError):
        return None


def identitaet(pid, ordner):
    daten = prozessdaten(pid, mit_befehl=True)
    erwartet = [os.fsencode(sys.executable), os.fsencode(SKRIPT), b"--kette",
                os.fsencode(ordner)]
    return daten if (daten and daten[:2] == (pid, pid) and daten[3] == erwartet) else None


def lesen(ordner):
    try:
        daten = json.loads((ordner / "kette.pid").read_text())
        pid = daten["pid"]
        if type(pid) is not int or pid <= 1:
            return None
        stand = identitaet(pid, ordner)
        if stand and stand[2] == daten["startzeit"]:
            return daten
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError):
        logger.warning("Ungültige PID-Datei; kein fremder Prozess wird beendet", exc_info=True)
    return None


def entfernen(ordner, pid=None):
    datei = ordner / "kette.pid"
    try:
        if pid is None or json.loads(datei.read_text()).get("pid") == pid:
            datei.unlink(missing_ok=True)
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError):
        logger.exception("PID-Datei konnte nicht entfernt werden")


def gruppenmitglieder(pid):
    for eintrag in Path("/proc").iterdir():
        if eintrag.name.isdecimal():
            nummer = int(eintrag.name)
            daten = prozessdaten(nummer)
            if daten and daten[0] == pid:
                yield nummer


def gruppe_beenden(daten, ordner):
    pid = daten["pid"]
    stand = identitaet(pid, ordner)
    if not stand or stand[2] != daten["startzeit"]:
        return
    try:
        os.killpg(pid, signal.SIGTERM)
        frist = time.monotonic() + 5
        while any(gruppenmitglieder(pid)) and time.monotonic() < frist:
            time.sleep(0.05)
        if any(gruppenmitglieder(pid)):
            stand = identitaet(pid, ordner)
            if not stand or stand[2] != daten["startzeit"]:
                raise RuntimeError("Prozessidentität geändert; Neustart wird abgebrochen")
            os.killpg(pid, signal.SIGKILL)
            frist = time.monotonic() + 2
            while any(gruppenmitglieder(pid)) and time.monotonic() < frist:
                time.sleep(0.02)
            if any(gruppenmitglieder(pid)):
                raise RuntimeError("Prozessgruppe konnte nicht vollständig beendet werden")
    except ProcessLookupError:
        pass


def stoppen(ordner):
    daten = lesen(ordner)
    if not daten:
        entfernen(ordner)
        return False
    gruppe_beenden(daten, ordner)
    entfernen(ordner)
    return True


NEUSTART_MAXIMUM = 5
NEUSTART_FENSTER = 600


def neustart_pause():
    try:
        return max(0.0, float(os.environ.get("DIKTATOR_NEUSTART_PAUSE", "2")))
    except ValueError:
        logger.warning("Ungültige DIKTATOR_NEUSTART_PAUSE, 2 s werden verwendet")
        return 2.0


def starten():
    """Die Kindprozesse der Kette starten; die Kette selbst bleibt Gruppenführer."""
    kinder = []
    ersatz = os.environ.get("DIKTATOR_TEST_BEFEHL")
    if ersatz:
        kinder.append(subprocess.Popen([ersatz], close_fds=True))
        return kinder
    vorher = None
    for modul in ("taste", "steuern", "ton"):
        kind = subprocess.Popen(
            [sys.executable, "-m", f"diktat2.{modul}"], cwd=PROJEKT,
            stdin=vorher, stdout=subprocess.PIPE if modul != "ton" else None,
            close_fds=True)
        kinder.append(kind)
        if vorher is not None:
            vorher.close()
        vorher = kind.stdout
    return kinder


def abbauen(kinder):
    """Alle übrigen Prozesse der Gruppe beenden, ohne die Kette selbst zu treffen."""
    eigene = os.getpid()
    for nummer in list(gruppenmitglieder(eigene)):
        if nummer != eigene:
            try:
                os.kill(nummer, signal.SIGTERM)
            except ProcessLookupError:
                pass
    frist = time.monotonic() + 5
    while any(n != eigene for n in gruppenmitglieder(eigene)) and time.monotonic() < frist:
        time.sleep(0.05)
    for nummer in list(gruppenmitglieder(eigene)):
        if nummer != eigene:
            try:
                os.kill(nummer, signal.SIGKILL)
            except ProcessLookupError:
                pass
    for kind in kinder:
        kind.wait()
        if kind.stdout and not kind.stdout.closed:
            kind.stdout.close()


def kette(ordner):
    """Gruppenführer bleibt bis zum Ende aller Kinder überprüfbar erhalten."""
    kinder = []
    beendet = False

    def signal_empfangen(_nummer, _rahmen):
        nonlocal beendet
        if not beendet:
            beendet = True
            os.killpg(os.getpgrp(), signal.SIGTERM)

    signal.signal(signal.SIGTERM, signal_empfangen)
    signal.signal(signal.SIGINT, signal_empfangen)
    bereit = int(os.environ.pop("DIKTATOR_BEREIT_FD"))
    try:
        stand = prozessdaten(os.getpid())
        (ordner / "kette.pid").write_text(json.dumps(
            {"pid": os.getpid(), "startzeit": stand[2]}), encoding="utf-8")
        if beendet:
            raise RuntimeError("Start wurde abgebrochen")
        starts = collections.deque()
        while True:
            kinder[:] = starten()
            if beendet:
                raise RuntimeError("Start wurde abgebrochen")
            if bereit is not None:
                os.write(bereit, b"1")
                os.close(bereit)
                bereit = None
            while not any(kind.poll() is not None for kind in kinder) and not beendet:
                time.sleep(0.05)
            if beendet:
                return 0
            codes = [kind.returncode for kind in kinder]
            logger.error("Ausfall eines Kindprozesses der Kette, Rückgabewerte %s", codes)
            abbauen(kinder)
            jetzt = time.monotonic()
            while starts and jetzt - starts[0] > NEUSTART_FENSTER:
                starts.popleft()
            if len(starts) >= NEUSTART_MAXIMUM:
                ausfall_melden("Diktator gestoppt")
                logger.error("Zu viele Neustarts, die Kette wird beendet")
                return 1
            starts.append(jetzt)
            ausfall_melden("Diktator ist ausgefallen, startet neu")
            frist = time.monotonic() + neustart_pause()
            while time.monotonic() < frist and not beendet:
                time.sleep(0.05)
            if beendet:
                return 0
            logger.warning("Neustart der Kette (%d von %d im Zeitfenster)",
                           len(starts), NEUSTART_MAXIMUM)
    finally:
        if bereit is not None:
            os.close(bereit)
        os.killpg(os.getpgrp(), signal.SIGTERM)
        for kind in kinder:
            kind.wait()
        # Auch Enkel benötigen bis zu ihrem Ende einen überprüfbaren Gruppenführer.
        while any(pid != os.getpid() for pid in gruppenmitglieder(os.getpid())):
            time.sleep(0.05)
        entfernen(ordner, os.getpid())


def haupt():
    if sys.argv[1:] == ["--pruefen"]:
        print("Diktator-Start und Stopp geladen; kein Programmstart.")
        return 0
    if sys.argv[1:] == ["--abhaengigkeiten"]:
        return 0 if abhaengigkeiten_pruefen() else 1
    if len(sys.argv) == 3 and sys.argv[1] == "--kette":
        ordner = laufzeitordner()
        if str(ordner) != sys.argv[2] or os.getsid(0) != os.getpid():
            raise ValueError("Ungültiger Gruppenstart")
        return kette(ordner)
    if sys.argv[1:] not in ([], ["--stopp"], ["--falls-aus"]):
        raise ValueError("Aufruf: diktator_start.sh [--falls-aus] oder diktator_stop.sh")
    ordner = laufzeitordner()
    sperrfd = os.open(ordner / "steuerung.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(sperrfd, "w") as sperre:
        fcntl.flock(sperre, fcntl.LOCK_EX)
        if sys.argv[1:] == ["--falls-aus"] and lesen(ordner):
            rueckmeldung("Diktator läuft schon")
            return 0
        if (sys.argv[1:] != ["--stopp"] and not os.environ.get("DIKTATOR_TEST_LAUFZEITORDNER")
                and not abhaengigkeiten_pruefen()):
            return 1
        lief = stoppen(ordner)
        if sys.argv[1:] == ["--stopp"]:
            if lief:
                endton_melden()     # erst der Ton, dann die Ansage
            rueckmeldung("Diktator beendet" if lief else "Diktator war nicht gestartet")
            return 0
        if lief:
            rueckmeldung("Diktator lief schon und startet neu")
        lesen_fd, schreiben_fd = os.pipe()
        try:
            umgebung = os.environ.copy()
            umgebung["DIKTATOR_BEREIT_FD"] = str(schreiben_fd)
            # Abgekoppelte Kette darf keine Ausgabe-Pipe des Aufrufers offen halten.
            with (ordner / "kette.log").open("a", encoding="utf-8") as protokoll:
                kind = subprocess.Popen(
                    [sys.executable, str(SKRIPT), "--kette", str(ordner)], cwd=PROJEKT,
                    env=umgebung, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=protokoll, start_new_session=True, pass_fds=(schreiben_fd,))
            os.close(schreiben_fd)
            schreiben_fd = None
            bereit = select.select([lesen_fd], [], [], 5)[0]
            if not bereit or os.read(lesen_fd, 1) != b"1" or not lesen(ordner):
                stand = identitaet(kind.pid, ordner)
                if kind.poll() is None and stand:
                    gruppe_beenden({"pid": kind.pid, "startzeit": stand[2]}, ordner)
                entfernen(ordner, kind.pid)
                raise RuntimeError("Diktator konnte nicht gestartet werden")
        finally:
            os.close(lesen_fd)
            if schreiben_fd is not None:
                os.close(schreiben_fd)
        bereit_melden()
        return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s: %(message)s")
    try:
        sys.exit(haupt())
    except Exception:
        logger.exception("Fehler beim Starten oder Beenden des Diktators")
        rueckmeldung("Fehler beim Starten oder Beenden des Diktators")
        sys.exit(1)
