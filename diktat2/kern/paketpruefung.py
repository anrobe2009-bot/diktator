"""Prüfung des mitgelieferten Spracherkennungsmodells (Windows-Paket).

Das Paket liefert `modelle/faster-whisper-small/` neben der Programmdatei und
`modelle/PRUEFSUMMEN.txt` mit Größe und SHA-256 jeder Datei. Beim Start wird beides geprüft;
bei einem Fehler gibt es einen Klartextsatz, den der Aufrufer ansagt. Kein Qt, kein Netz.

Zeilenformat der Prüfsummendatei: `<sha256>  <Größe>  <Pfad relativ zu modelle/>`;
Zeilen mit `#` sind Kommentare.
"""

import hashlib
import logging
import os
from pathlib import Path
import sys

logger = logging.getLogger("diktat2.paketpruefung")

PRUEFSUMMEN_NAME = "PRUEFSUMMEN.txt"
MODELL_NAME = "small"
MODELL_REPO = "Systran/faster-whisper-small"
# Feste Revision und feste Soll-Werte des Pakets (Lizenz des Modells: MIT).
# Der Bau lädt genau diese Revision und bricht bei jeder Abweichung ab.
MODELL_REVISION = "536b0662742c02347bc0e980a01041f333bce120"
MODELL_DATEIEN = {
    "config.json": (2370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
    "model.bin": (483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
    "tokenizer.json": (2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
    "vocabulary.txt": (459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
}
BLOCK = 1024 * 1024

TEXT_FEHLT = "Das Spracherkennungsmodell fehlt. Bitte Diktator neu installieren."
TEXT_DEFEKT = "Das Spracherkennungsmodell ist beschädigt. Bitte Diktator neu installieren."
TEXT_SUMMEN = ("Die Prüfsummen des Spracherkennungsmodells fehlen oder sind unlesbar. "
               "Bitte Diktator neu installieren.")


class PaketFehler(Exception):
    """Die Meldung ist ein ruhiger deutscher Satz, der direkt angesagt werden kann."""


def ist_gepackt():
    return bool(getattr(sys, "frozen", False))


def paket_basis():
    """Ordner der Programmdatei (gepackt) oder des Projekts (Quelltext)."""
    if ist_gepackt():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def modelle_ordner():
    vorgabe = os.environ.get("DIKTAT2_MODELL_ORDNER", "").strip()
    return Path(vorgabe) if vorgabe else paket_basis() / "modelle"


def modell_unterordner(modellname):
    """`modelle/<name>` hat Vorrang, dann der Paketname `modelle/faster-whisper-<name>`."""
    basis = modelle_ordner()
    for name in (modellname, f"faster-whisper-{modellname}"):
        if (basis / name / "model.bin").is_file():
            return basis / name
    return None


def ist_paket():
    """Wahr, wenn dieses Programm als Paket mit Modell geliefert wurde und es prüfen muss."""
    return ist_gepackt() or (modelle_ordner() / PRUEFSUMMEN_NAME).is_file()


def sha256_datei(pfad, abbruch=None):
    summe = hashlib.sha256()
    with open(pfad, "rb") as datei:
        while True:
            if abbruch is not None and abbruch():
                raise PaketFehler(TEXT_DEFEKT)
            stueck = datei.read(BLOCK)
            if not stueck:
                return summe.hexdigest()
            summe.update(stueck)


def summen_lesen(pfad):
    """Liest die Prüfsummendatei als {relativer Pfad: (Größe, sha256)}."""
    try:
        zeilen = Path(pfad).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        logger.error("Prüfsummendatei nicht lesbar")
        raise PaketFehler(TEXT_SUMMEN) from None
    ergebnis = {}
    for zeile in zeilen:
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#"):
            continue
        teile = zeile.split(None, 2)
        try:
            summe, groesse, name = teile[0].lower(), int(teile[1]), teile[2].strip()
            if len(summe) != 64 or any(z not in "0123456789abcdef" for z in summe):
                raise ValueError("keine SHA-256")
            if groesse < 0 or ".." in Path(name).parts or Path(name).is_absolute():
                raise ValueError("ungültig")
        except (IndexError, ValueError):
            logger.error("Prüfsummendatei hat eine ungültige Zeile")
            raise PaketFehler(TEXT_SUMMEN) from None
        ergebnis[name.replace("\\", "/")] = (groesse, summe)
    if not ergebnis:
        logger.error("Prüfsummendatei ist leer")
        raise PaketFehler(TEXT_SUMMEN)
    return ergebnis


def summen_text(dateien, kopf=()):
    """Text der Prüfsummendatei aus {relativer Pfad: (Größe, sha256)}."""
    zeilen = [f"# {zeile}" for zeile in kopf]
    zeilen += [f"{summe}  {groesse}  {name}" for name, (groesse, summe) in sorted(dateien.items())]
    return "\n".join(zeilen) + "\n"


def pruefen(modellname=MODELL_NAME, *, basis=None, abbruch=None, mit_summe=True):
    """Prüft vorhanden, Größe und SHA-256; wirft PaketFehler mit angesagtem Klartext."""
    basis = Path(basis) if basis is not None else modelle_ordner()
    ordner = None
    for name in (modellname, f"faster-whisper-{modellname}"):
        if (basis / name).is_dir():
            ordner = basis / name
            break
    if ordner is None or not (ordner / "model.bin").is_file():
        logger.error("Modell %s fehlt unter %s", modellname, basis.name)
        raise PaketFehler(TEXT_FEHLT)
    soll = summen_lesen(basis / PRUEFSUMMEN_NAME)
    vorhanden = {name: werte for name, werte in soll.items()
                 if name.startswith(f"{ordner.name}/")}
    if not vorhanden or f"{ordner.name}/model.bin" not in vorhanden:
        logger.error("Keine Prüfsumme für %s", ordner.name)
        raise PaketFehler(TEXT_SUMMEN)
    for name, (groesse, summe) in sorted(vorhanden.items()):
        datei = basis / name
        if not datei.is_file():
            logger.error("Modelldatei fehlt: %s", name)
            raise PaketFehler(TEXT_FEHLT)
        if datei.stat().st_size != groesse:
            logger.error("Modelldatei %s hat die falsche Größe", name)
            raise PaketFehler(TEXT_DEFEKT)
        if mit_summe and sha256_datei(datei, abbruch) != summe:
            logger.error("Modelldatei %s hat die falsche Prüfsumme", name)
            raise PaketFehler(TEXT_DEFEKT)
    logger.info("Modell %s geprüft (%d Dateien)", ordner.name, len(vorhanden))
    return ordner
