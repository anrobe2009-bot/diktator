"""Bauhilfe für das Linux-Paket (PyInstaller onedir, daraus .deb und .tar.gz).

Unterbefehle (alle außer `bauen`-Schritten mit Fremdprogrammen laufen ohne Netz):
  trockenlauf                    prüft, ob alle benötigten Dateien und Vorgaben benannt sind
  modell-kopieren QUELLE ZIEL    kopiert Whisper small (feste Revision) aus einem Ordner
                                 (z. B. einem Hugging-Face-Snapshot), prüft Größe und SHA-256
                                 und schreibt PRUEFSUMMEN.txt
  modell-holen ZIEL              lädt dasselbe aus dem Netz (nur im Workflow)
  dokumente ORDNER               legt Lizenz und Dokumente neben die Programmdatei
  paket-pruefen ORDNER           prüft den fertigen Programmordner (Programm, Modell, Größe)
  deb ORDNER AUSGABE             baut das .deb aus dem Programmordner (dpkg-deb)
  tar ORDNER AUSGABE             baut das .tar.gz mit Installationsskript (ohne Root)
  summen DATEI...                schreibt je Datei eine .sha256-Datei
  deb-pruefen DATEI              liest das .deb mit dpkg-deb und prüft Inhalt und Steuerdaten

Die Spec `diktator-linux.spec` liest ihre Listen aus diesem Modul. Fehler gehen über das Modul
logging und als Klartext auf die Fehlerausgabe; der Rückgabewert ist 0 nur bei Erfolg.
"""

import argparse
import gzip
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import windows_bau  # noqa: E402
from kern import paketpruefung  # noqa: E402
from steuern import VERSION  # noqa: E402

logger = logging.getLogger("diktat2.linux_bau")

PAKETE = windows_bau.PAKETE
EINZELMODULE = windows_bau.EINZELMODULE
EINSTIEG = windows_bau.EINSTIEG
PROGRAMM = "Diktator"
DATEN = windows_bau.DATEN
DOKUMENTE = windows_bau.DOKUMENTE
SAMMELN = ("numpy", "faster_whisper", "ctranslate2", "onnxruntime", "av", "tokenizers", "Xlib")
# sounddevice und PortAudio braucht nur Windows; Linux nutzt pw-record, pw-play und xclip.
AUSSCHLUSS = windows_bau.AUSSCHLUSS + ("sounddevice", "_sounddevice_data")
PAKETORDNER = WURZEL / "linux_paket"
WORKFLOW = WURZEL.parent / ".github" / "workflows" / "diktator-linux-paket.yml"
DEB_ZIEL = "/opt/diktator"
BIN_ZIEL = "/usr/bin"
BEFEHLE = (("diktator", "starten"), ("diktator-aus", "aus"),
           ("diktator-einstellungen", "einstellungen"))
ANWENDUNGEN = ("diktator.desktop", "diktator-aus.desktop", "diktator-einstellungen.desktop")
SYMBOLE = ("diktator.svg", "diktator-aus.svg")
# Systempakete: Programme, die der Code aufruft (belegt in einfuegen/ablauf.py, ton/wiedergabe.py,
# kern/aufnahme.py) und Bibliotheken, die Qt (xcb-Plugin) und die gebündelten Programme laden.
DEB_ABHAENGIGKEITEN = (
    "libc6 (>= 2.35)", "xclip", "xdotool", "pipewire-bin | pulseaudio-utils",
    "libxcb-cursor0", "libxcb-icccm4", "libxcb-image0", "libxcb-keysyms1", "libxcb-randr0",
    "libxcb-render-util0", "libxcb-shape0", "libxcb-xkb1", "libxkbcommon-x11-0",
    "libxkbcommon0", "libgl1", "libegl1", "libfontconfig1", "libdbus-1-3", "libglib2.0-0",
    "libwayland-client0", "libwayland-cursor0", "libwayland-egl1",
)
DEB_EMPFOHLEN = ("speech-dispatcher",)
DEB_BESCHREIBUNG = (
    "Sprache zu Text für blinde Nutzer",
    "Strg und Umschalt halten und sprechen, loslassen, der erkannte Text steht am Cursor.\n"
    "Gebaut für Orca und reine Tastaturbedienung: jede Meldung wird angesagt.\n"
    "Enthält das Spracherkennungsmodell Whisper small, läuft ohne Schlüssel lokal.\n"
    "Nach der Installation im Anwendungsmenü Diktator wählen oder im Terminal diktator.")
WARN_GRENZE = 1_500_000_000
SCHAETZUNG = "rund 1,3 GB entpackt (Modell 0,48 GB), .deb und .tar.gz etwas darunter"


def modul_namen():
    """Alle Python-Module der Pakete als punktgetrennte Namen (für hiddenimports)."""
    return windows_bau.modul_namen()


def startskript(ziel, befehl):
    """Text eines Startskripts, das `ziel`/Diktator mit dem Befehl aufruft."""
    vorlage = (PAKETORDNER / "startskript.vorlage").read_text(encoding="utf-8")
    return vorlage.replace("@ZIEL@", ziel).replace("@BEFEHL@", befehl)


def trockenlauf():
    """Liefert die Liste der Mängel (leer = vollständig)."""
    maengel = []
    for name in (EINSTIEG, "diktator-linux.spec", "requirements-linux.txt", "woerter.txt",
                 "einstellungen.qss", "haken.svg", "ton/klaenge/start.wav",
                 "ton/klaenge/fertig.wav", "kern/paketpruefung.py", "kern/trockenlauf.py",
                 "kern/linux_pruefung.py", "plattform/linux_umgebung.py"):
        if not (WURZEL / name).is_file():
            maengel.append(f"Datei fehlt: {name}")
    for quelle, _ziel in DATEN:
        if not (WURZEL / quelle).exists():
            maengel.append(f"Datenquelle fehlt: {quelle}")
    for name in ("startskript.vorlage", "installieren.sh", "prerm", "postrm",
                 *ANWENDUNGEN, *SYMBOLE):
        if not (PAKETORDNER / name).is_file():
            maengel.append(f"Paketdatei fehlt: linux_paket/{name}")
    anforderungen = (WURZEL / "requirements-linux.txt").read_text(encoding="utf-8").lower()
    for name in ("faster-whisper", "numpy", "PySide6-Essentials", "python-xlib"):
        if not re.search(rf"^{re.escape(name.lower())}==", anforderungen, re.M):
            maengel.append(f"Abhängigkeit nicht festgelegt: {name}")
    if "sounddevice" in anforderungen:
        maengel.append("requirements-linux.txt nennt sounddevice (nur Windows)")
    bau = WURZEL / "requirements-bau.txt"
    if not bau.is_file() or "pyinstaller==" not in bau.read_text(encoding="utf-8").lower():
        maengel.append("requirements-bau.txt nennt PyInstaller nicht")
    spec = WURZEL / "diktator-linux.spec"
    if spec.is_file() and "linux_bau" not in spec.read_text(encoding="utf-8"):
        maengel.append("diktator-linux.spec ohne linux_bau")
    for name in ("LICENSE", "DRITTLIZENZEN.md"):
        if windows_bau.dokument_pfad(name) is None:
            maengel.append(f"Dokument fehlt: {name}")
    if WORKFLOW.is_file():
        text = WORKFLOW.read_text(encoding="utf-8")
        for stichwort in ("workflow_dispatch", "ubuntu-22.04", "linux_bau.py", "deb-pruefen"):
            if stichwort not in text:
                maengel.append(f"Workflow ohne {stichwort}")
    return maengel


def sha256(pfad):
    return windows_bau.sha256(pfad)


def modell_kopieren(quelle, ziel):
    """Kopiert die vier Modelldateien aus `quelle` nach ziel/faster-whisper-small, prüft sie."""
    ordner = Path(ziel) / f"faster-whisper-{paketpruefung.MODELL_NAME}"
    ordner.mkdir(parents=True, exist_ok=True)
    for name in paketpruefung.MODELL_DATEIEN:
        datei = Path(quelle) / name
        if not datei.is_file():
            raise paketpruefung.PaketFehler(f"Modelldatei fehlt: {name}")
        shutil.copyfile(datei, ordner / name)
    return windows_bau.summen_schreiben(ziel)


def dokumente_kopieren(ordner):
    return windows_bau.dokumente_kopieren(ordner)


def paket_pruefen(ordner):
    """Prüft den Programmordner; Rückgabe (Mängel, Größe in Byte)."""
    ordner = Path(ordner)
    maengel = []
    programm = ordner / PROGRAMM
    if not programm.is_file():
        maengel.append(f"{PROGRAMM} fehlt")
    elif not os.access(programm, os.X_OK):
        maengel.append(f"{PROGRAMM} ist nicht ausführbar")
    try:
        paketpruefung.pruefen(basis=ordner / "modelle")
    except paketpruefung.PaketFehler as fehler:
        maengel.append(f"Modell: {fehler}")
    for name in ("LICENSE", "DRITTLIZENZEN.md"):
        if not (ordner / name).is_file():
            maengel.append(f"{name} fehlt im Paket")
    groesse = windows_bau.ordner_groesse(ordner) if ordner.is_dir() else 0
    return maengel, groesse


def feste_pfade_suchen(ordner, muster=(b"/home/" + b"robert", b"/mnt/" + b"daten")):
    """Textdateien im Paket, die feste Pfade des Entwicklungsrechners enthalten (ohne Modell)."""
    treffer = []
    for datei in sorted(Path(ordner).rglob("*")):
        if not datei.is_file() or datei.is_symlink() or "modelle" in datei.parts:
            continue
        try:
            if datei.stat().st_size > 50_000_000:
                continue
            daten = datei.read_bytes()
        except OSError:
            logger.warning("Nicht lesbar: %s", datei.name)
            continue
        for eintrag in muster:
            if eintrag in daten:
                treffer.append((str(datei.relative_to(ordner)), eintrag.decode()))
    return treffer


def _kopieren(quelle, ziel):
    """Kopiert einen Ordnerbaum; Hardlinks, wenn möglich (spart Platz und Zeit)."""
    def kopie(von, nach):
        try:
            os.link(von, nach)
        except OSError:
            shutil.copy2(von, nach)
    shutil.copytree(quelle, ziel, symlinks=True, copy_function=kopie)


def kontrolldatei(version, groesse_kb, architektur="amd64"):
    """Inhalt von DEBIAN/control."""
    kurz, lang = DEB_BESCHREIBUNG
    langzeilen = "\n".join(f" {z}" if z.strip() else " ." for z in lang.splitlines())
    return (f"Package: diktator\nVersion: {version}\nSection: sound\nPriority: optional\n"
            f"Architecture: {architektur}\nInstalled-Size: {groesse_kb}\n"
            "Maintainer: Diktator-Gemeinschaft <diktator@invalid.example>\n"
            f"Depends: {', '.join(DEB_ABHAENGIGKEITEN)}\n"
            f"Recommends: {', '.join(DEB_EMPFOHLEN)}\n"
            f"Description: {kurz}\n{langzeilen}\n")


def deb_baum(ordner, wurzel, version=VERSION):
    """Legt den Dateibaum des .deb unter `wurzel` an (ohne dpkg-deb). Gibt die Größe in KiB."""
    ordner, wurzel = Path(ordner), Path(wurzel)
    programm = wurzel / DEB_ZIEL.lstrip("/")
    programm.parent.mkdir(parents=True, exist_ok=True)
    _kopieren(ordner, programm)
    binordner = wurzel / BIN_ZIEL.lstrip("/")
    binordner.mkdir(parents=True, exist_ok=True)
    for name, befehl in BEFEHLE:
        skript = binordner / name
        skript.write_text(startskript(DEB_ZIEL, befehl), encoding="utf-8")
        skript.chmod(0o755)
    menue = wurzel / "usr/share/applications"
    menue.mkdir(parents=True, exist_ok=True)
    for name in ANWENDUNGEN:
        shutil.copyfile(PAKETORDNER / name, menue / name)
    symbole = wurzel / "usr/share/icons/hicolor/scalable/apps"
    symbole.mkdir(parents=True, exist_ok=True)
    for name in SYMBOLE:
        shutil.copyfile(PAKETORDNER / name, symbole / name)
    doku = wurzel / "usr/share/doc/diktator"
    doku.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(windows_bau.dokument_pfad("LICENSE"), doku / "copyright")
    for name in ("README.md", "DRITTLIZENZEN.md"):
        quelle = windows_bau.dokument_pfad(name)
        if quelle is not None:
            shutil.copyfile(quelle, doku / name)
    protokoll = windows_bau.dokument_pfad("CHANGELOG.md")
    if protokoll is not None:
        with open(protokoll, "rb") as ein, gzip.GzipFile(doku / "changelog.gz", "wb",
                                                         mtime=0) as aus:
            shutil.copyfileobj(ein, aus)
    debian = wurzel / "DEBIAN"
    debian.mkdir(parents=True, exist_ok=True)
    for name in ("prerm", "postrm"):
        shutil.copyfile(PAKETORDNER / name, debian / name)
        (debian / name).chmod(0o755)
    groesse_kb = sum(p.stat().st_size for p in wurzel.rglob("*")
                     if p.is_file() and "DEBIAN" not in p.parts) // 1024
    (debian / "control").write_text(kontrolldatei(version, groesse_kb), encoding="utf-8")
    pruefsummen = []
    for datei in sorted(wurzel.rglob("*")):
        if datei.is_file() and not datei.is_symlink() and "DEBIAN" not in datei.parts:
            summe = _md5(datei)
            pruefsummen.append(f"{summe}  {datei.relative_to(wurzel).as_posix()}")
    (debian / "md5sums").write_text("\n".join(pruefsummen) + "\n", encoding="utf-8")
    for pfad in [wurzel, *wurzel.rglob("*")]:
        if pfad.is_symlink():
            continue
        if pfad.is_dir():
            pfad.chmod(0o755)
        elif pfad.is_file() and "DEBIAN" not in pfad.parts and not os.access(pfad, os.X_OK):
            pfad.chmod(0o644)
    return groesse_kb


def _md5(datei):
    import hashlib
    summe = hashlib.md5(usedforsecurity=False)
    with open(datei, "rb") as handle:
        for stueck in iter(lambda: handle.read(paketpruefung.BLOCK), b""):
            summe.update(stueck)
    return summe.hexdigest()


def deb_bauen(ordner, ausgabe, version=VERSION, arbeit=None):
    """Baut `ausgabe` (.deb) aus dem Programmordner mit dpkg-deb."""
    if shutil.which("dpkg-deb") is None:
        raise OSError("dpkg-deb fehlt (Paket dpkg)")
    with tempfile.TemporaryDirectory(prefix="linux-bau-", dir=arbeit) as zwischen:
        wurzel = Path(zwischen) / "wurzel"
        deb_baum(ordner, wurzel, version)
        Path(ausgabe).parent.mkdir(parents=True, exist_ok=True)
        ergebnis = subprocess.run(
            ["dpkg-deb", "--root-owner-group", "-Zxz", "-z6", "--build", str(wurzel),
             str(ausgabe)], capture_output=True, text=True, check=False)
        if ergebnis.returncode != 0:
            logger.error("dpkg-deb: %s", ergebnis.stderr.strip())
            raise OSError(f"dpkg-deb fehlgeschlagen: {ergebnis.stderr.strip()}")
    return Path(ausgabe)


def tar_bauen(ordner, ausgabe, version=VERSION, arbeit=None):
    """Baut das .tar.gz: Diktator/ (Programm), anwendungen/, installieren.sh, Dokumente."""
    ordner = Path(ordner)
    name = f"Diktator-Linux-{version}"
    with tempfile.TemporaryDirectory(prefix="linux-bau-", dir=arbeit) as zwischen:
        wurzel = Path(zwischen) / name
        wurzel.mkdir()
        _kopieren(ordner, wurzel / "Diktator")
        anwendungen = wurzel / "anwendungen"
        anwendungen.mkdir()
        for datei in (*ANWENDUNGEN, *SYMBOLE):
            shutil.copyfile(PAKETORDNER / datei, anwendungen / datei)
        shutil.copyfile(PAKETORDNER / "installieren.sh", wurzel / "installieren.sh")
        (wurzel / "installieren.sh").chmod(0o755)
        for dokument in ("README.md", "LICENSE", "DRITTLIZENZEN.md", "CHANGELOG.md"):
            quelle = windows_bau.dokument_pfad(dokument)
            if quelle is not None:
                shutil.copyfile(quelle, wurzel / dokument)

        def eigner(info):
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            return info

        Path(ausgabe).parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(ausgabe, "w:gz", compresslevel=6) as archiv:
            archiv.add(wurzel, arcname=name, filter=eigner)
    return Path(ausgabe)


def summen_dateien(dateien):
    """Schreibt neben jede Datei `<name>.sha256` im Format von sha256sum."""
    for datei in map(Path, dateien):
        Path(f"{datei}.sha256").write_text(f"{sha256(datei)}  {datei.name}\n", encoding="ascii")


def deb_pruefen(datei):
    """Prüft ein .deb mit dpkg-deb; Rückgabe Liste der Mängel."""
    maengel = []

    def ausgabe(*argumente):
        ergebnis = subprocess.run(["dpkg-deb", *argumente, str(datei)], capture_output=True,
                                  text=True, check=False)
        if ergebnis.returncode != 0:
            maengel.append(f"dpkg-deb {argumente[0]}: {ergebnis.stderr.strip()}")
        return ergebnis.stdout

    kopf = ausgabe("-I")
    inhalt = ausgabe("-c")
    for stichwort in ("Package: diktator", "Architecture: amd64", "Depends:", "xclip", "xdotool"):
        if stichwort not in kopf:
            maengel.append(f"Steuerdaten ohne {stichwort}")
    for pfad in ("./opt/diktator/Diktator", "./opt/diktator/modelle/PRUEFSUMMEN.txt",
                 "./opt/diktator/modelle/faster-whisper-small/model.bin",
                 "./usr/bin/diktator", "./usr/bin/diktator-aus",
                 "./usr/bin/diktator-einstellungen", "./usr/share/applications/diktator.desktop",
                 "./usr/share/icons/hicolor/scalable/apps/diktator.svg"):
        if not any(zeile.split()[-1] == pfad for zeile in inhalt.splitlines() if zeile.strip()):
            maengel.append(f"Im Paket fehlt {pfad}")
    for zeile in inhalt.splitlines():
        if "/home/" in zeile or "/mnt/" in zeile:
            maengel.append(f"Fester Pfad im Paket: {zeile.split()[-1]}")
        if "autostart" in zeile.lower():
            maengel.append(f"Autostart-Datei im Paket: {zeile.split()[-1]}")
    return maengel


def haupt(argumente=None):
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    unter = parser.add_subparsers(dest="befehl", required=True)
    unter.add_parser("trockenlauf")
    kopie = unter.add_parser("modell-kopieren")
    kopie.add_argument("quelle", type=Path)
    kopie.add_argument("ziel", type=Path)
    for name in ("modell-holen", "dokumente", "paket-pruefen"):
        unter.add_parser(name).add_argument("ziel", type=Path)
    for name in ("deb", "tar"):
        zweig = unter.add_parser(name)
        zweig.add_argument("ordner", type=Path)
        zweig.add_argument("ausgabe", type=Path)
        zweig.add_argument("--version", default=VERSION)
        zweig.add_argument("--arbeit", type=Path, default=None,
                           help="Ordner für Zwischendateien (Vorgabe: temporärer Ordner)")
    unter.add_parser("summen").add_argument("dateien", type=Path, nargs="+")
    unter.add_parser("deb-pruefen").add_argument("datei", type=Path)
    auswahl = parser.parse_args(argumente)
    try:
        if auswahl.befehl == "trockenlauf":
            maengel = trockenlauf()
            for zeile in maengel:
                print(f"Mangel: {zeile}", file=sys.stderr)
            print(f"Trockenlauf: {len(modul_namen())} Module benannt, "
                  f"{'vollständig' if not maengel else str(len(maengel)) + ' Mängel'}.")
            return 1 if maengel else 0
        if auswahl.befehl == "modell-kopieren":
            modell_kopieren(auswahl.quelle, auswahl.ziel)
        elif auswahl.befehl == "modell-holen":
            windows_bau.modell_holen(auswahl.ziel)
        elif auswahl.befehl == "dokumente":
            dokumente_kopieren(auswahl.ziel)
        elif auswahl.befehl == "paket-pruefen":
            maengel, groesse = paket_pruefen(auswahl.ziel)
            print(f"Paketgröße: {windows_bau.groesse_text(groesse)} (Schätzung: {SCHAETZUNG})")
            if groesse >= WARN_GRENZE:
                print(f"::warning::Das Paket ist mit {windows_bau.groesse_text(groesse)} "
                      "größer als 1,5 GB.")
            treffer = feste_pfade_suchen(auswahl.ziel)
            for datei, muster in treffer:
                maengel.append(f"Fester Pfad {muster} in {datei}")
            for zeile in maengel:
                print(f"Mangel: {zeile}", file=sys.stderr)
            return 1 if maengel else 0
        elif auswahl.befehl == "deb":
            print(deb_bauen(auswahl.ordner, auswahl.ausgabe, auswahl.version, auswahl.arbeit))
        elif auswahl.befehl == "tar":
            print(tar_bauen(auswahl.ordner, auswahl.ausgabe, auswahl.version, auswahl.arbeit))
        elif auswahl.befehl == "summen":
            summen_dateien(auswahl.dateien)
        elif auswahl.befehl == "deb-pruefen":
            maengel = deb_pruefen(auswahl.datei)
            for zeile in maengel:
                print(f"Mangel: {zeile}", file=sys.stderr)
            print("Paketprüfung: " + ("bestanden" if not maengel else f"{len(maengel)} Mängel"))
            return 1 if maengel else 0
        return 0
    except (OSError, ValueError, paketpruefung.PaketFehler, ImportError) as fehler:
        logger.exception("Befehl %s fehlgeschlagen", auswahl.befehl)
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(haupt())
