"""Bauhilfe für das Windows-Paket (PyInstaller onedir + WiX-MSI).

Unterbefehle (alle außer `modell-holen` laufen auch unter Linux ohne Netz):
  trockenlauf                  prüft, ob alle benötigten Dateien und Abhängigkeiten benannt sind
  modell-holen ZIEL            lädt Systran/faster-whisper-small in fester Revision, prüft
                               Größe und SHA-256 und schreibt PRUEFSUMMEN.txt (nur im Workflow)
  paket-pruefen ORDNER         prüft den fertigen Paketordner (Programm, Modell, Größe)
  wxs ORDNER AUSGABE           erzeugt die WiX-Quelle (pro Benutzer, ohne Administratorrechte)
  dokumente ORDNER             legt Lizenz und Dokumente neben die Programmdatei
  summen ORDNER                schreibt modelle/PRUEFSUMMEN.txt für ein vorhandenes Modell

Die Spec `diktator.spec` liest ihre Listen aus diesem Modul, damit Spec und Trockenlauf
dieselben Namen verwenden. Fehler gehen über das Modul logging und als Klartext auf die
Fehlerausgabe; der Rückgabewert ist 0 nur bei Erfolg.
"""

import argparse
import hashlib
import logging
from pathlib import Path
import re
import sys
from xml.sax.saxutils import quoteattr

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))

from kern import paketpruefung  # noqa: E402
from steuern import VERSION  # noqa: E402

logger = logging.getLogger("diktat2.windows_bau")

PAKETE = ("kern", "plattform", "steuern", "taste", "ton", "einfuegen")
EINZELMODULE = ("einstellungsmenue",)
EINSTIEG = "diktator.pyw"
PROGRAMM = "Diktator.exe"
# Dateien neben dem Quelltext, die das Programm zur Laufzeit liest (Quelle, Ziel im Paket).
DATEN = (("woerter.txt", "."), ("einstellungen.qss", "."), ("haken.svg", "."),
         ("ton/klaenge", "ton/klaenge"))
# Dokumente (Lizenz, Drittlizenzen) liegen im Projekt unter oeffentlich/, im öffentlichen Repo an der Wurzel.
DOKUMENTE = ("LICENSE", "DRITTLIZENZEN.md", "README.md", "CHANGELOG.md")
# Pakete, deren Daten und Bibliotheken PyInstaller nicht von selbst findet.
# numpy und sounddevice werden nur über importlib geladen; PyInstaller sieht sie sonst nicht.
SAMMELN = ("numpy", "sounddevice", "faster_whisper", "ctranslate2", "onnxruntime", "av",
           "tokenizers", "_sounddevice_data")
AUSSCHLUSS = ("tkinter", "matplotlib", "scipy", "pandas", "PyQt5", "PyQt6", "pytest")
ABHAENGIGKEITEN = ("faster-whisper", "numpy", "PySide6-Essentials", "sounddevice")
WARN_GRENZE = 1_500_000_000          # Warnung ab 1,5 GB
FEHLER_GRENZE = 2_000_000_000        # eingebettete MSI-Archive vertragen höchstens 2 GB
SCHAETZUNG = "rund 0,9 bis 1,2 GB entpackt (Modell 0,48 GB), MSI etwa 0,7 bis 1,0 GB"
# Feste Kennung für Upgrades; ändert sich nie, sonst installiert die MSI neben der alten.
UPGRADE_CODE = "7C1D6E52-3B49-4F0A-9E7D-5A2C8B1F4D36"
WORKFLOW = WURZEL.parent / ".github" / "workflows" / "diktator-windows-msi.yml"


def dokument_pfad(name):
    """Suchpfade: Projekt (diktat2/oeffentlich) und öffentliches Repo (Wurzel)."""
    for ordner in (WURZEL / "oeffentlich", WURZEL, WURZEL.parent):
        if (ordner / name).is_file():
            return ordner / name
    return None


def modul_namen():
    """Alle Python-Module der Pakete als punktgetrennte Namen (für hiddenimports)."""
    namen = list(EINZELMODULE)
    for paket in PAKETE:
        for datei in sorted((WURZEL / paket).glob("*.py")):
            namen.append(paket if datei.stem == "__init__" else f"{paket}.{datei.stem}")
    return namen


def trockenlauf():
    """Liefert die Liste der Mängel (leer = vollständig)."""
    maengel = []
    for name in (EINSTIEG, "diktator.spec", "requirements-windows.txt", "woerter.txt",
                 "einstellungen.qss", "haken.svg", "ton/klaenge/start.wav",
                 "ton/klaenge/fertig.wav", "kern/paketpruefung.py", "kern/trockenlauf.py"):
        if not (WURZEL / name).is_file():
            maengel.append(f"Datei fehlt: {name}")
    for quelle, _ziel in DATEN:
        if not (WURZEL / quelle).exists():
            maengel.append(f"Datenquelle fehlt: {quelle}")
    for paket in PAKETE:
        if not (WURZEL / paket / "__init__.py").is_file():
            maengel.append(f"Paket ohne __init__.py: {paket}")
    for name in ("windows", "wiedergabe_windows", "quelle_windows", "aufnahme_windows",
                 "http_windows", "fenster_windows", "einprozess"):
        if name not in " ".join(modul_namen()):
            maengel.append(f"Windows-Modul nicht benannt: {name}")
    anforderungen = (WURZEL / "requirements-windows.txt").read_text(encoding="utf-8").lower()
    for name in ABHAENGIGKEITEN:
        if not re.search(rf"^{re.escape(name.lower())}==", anforderungen, re.M):
            maengel.append(f"Abhängigkeit nicht festgelegt: {name}")
    bau = WURZEL / "requirements-bau.txt"
    if not bau.is_file() or "pyinstaller==" not in bau.read_text(encoding="utf-8").lower():
        maengel.append("requirements-bau.txt nennt PyInstaller nicht")
    spec = (WURZEL / "diktator.spec").read_text(encoding="utf-8")
    for stichwort in ("windows_bau", "console=False", PROGRAMM.removesuffix(".exe")):
        if stichwort not in spec:
            maengel.append(f"diktator.spec ohne {stichwort}")
    for name in ("LICENSE", "DRITTLIZENZEN.md"):
        if dokument_pfad(name) is None:
            maengel.append(f"Dokument fehlt: {name}")
    drittlizenzen = dokument_pfad("DRITTLIZENZEN.md")
    if drittlizenzen is not None:
        text = drittlizenzen.read_text(encoding="utf-8")
        for stichwort in ("faster-whisper", "PySide6", "sounddevice", "PortAudio", "MIT"):
            if stichwort not in text:
                maengel.append(f"DRITTLIZENZEN.md nennt {stichwort} nicht")
    if WORKFLOW.is_file():
        text = WORKFLOW.read_text(encoding="utf-8")
        if paketpruefung.MODELL_REVISION not in text and "windows_bau.py modell-holen" not in text:
            maengel.append("Workflow lädt das Modell nicht in fester Revision")
        for stichwort in ("workflow_dispatch", "msiexec", "/qn", "1500000000"):
            if stichwort not in text:
                maengel.append(f"Workflow ohne {stichwort}")
    else:
        maengel.append("Workflow diktator-windows-msi.yml fehlt")
    return maengel


def sha256(pfad):
    summe = hashlib.sha256()
    with open(pfad, "rb") as datei:
        for stueck in iter(lambda: datei.read(paketpruefung.BLOCK), b""):
            summe.update(stueck)
    return summe.hexdigest()


def summen_schreiben(modelle):
    """Schreibt PRUEFSUMMEN.txt für alle Dateien von modelle/faster-whisper-small."""
    ordner = Path(modelle) / f"faster-whisper-{paketpruefung.MODELL_NAME}"
    dateien = {}
    for name, (groesse, summe) in paketpruefung.MODELL_DATEIEN.items():
        datei = ordner / name
        if not datei.is_file():
            raise paketpruefung.PaketFehler(f"Modelldatei fehlt: {name}")
        if datei.stat().st_size != groesse or sha256(datei) != summe:
            raise paketpruefung.PaketFehler(f"Modelldatei weicht von der festen Revision ab: {name}")
        dateien[f"{ordner.name}/{name}"] = (groesse, summe)
    text = paketpruefung.summen_text(dateien, (
        f"Modell {paketpruefung.MODELL_REPO}, Revision {paketpruefung.MODELL_REVISION}",
        "Lizenz des Modells: MIT. Format: SHA-256, Größe in Byte, Pfad relativ zu modelle/"))
    (Path(modelle) / paketpruefung.PRUEFSUMMEN_NAME).write_text(text, encoding="utf-8")
    return dateien


def modell_holen(ziel):
    """Lädt das Modell in der festen Revision (braucht Netz und huggingface_hub)."""
    from huggingface_hub import snapshot_download
    ordner = Path(ziel) / f"faster-whisper-{paketpruefung.MODELL_NAME}"
    snapshot_download(repo_id=paketpruefung.MODELL_REPO, revision=paketpruefung.MODELL_REVISION,
                      local_dir=str(ordner), allow_patterns=list(paketpruefung.MODELL_DATEIEN))
    return summen_schreiben(ziel)


def dokumente_kopieren(ordner):
    """Legt LICENSE, DRITTLIZENZEN.md, README.md und CHANGELOG.md neben die Programmdatei."""
    import shutil
    for name in DOKUMENTE:
        quelle = dokument_pfad(name)
        if quelle is None:
            raise OSError(f"Dokument fehlt: {name}")
        shutil.copyfile(quelle, Path(ordner) / name)


def ordner_groesse(ordner):
    return sum(p.stat().st_size for p in Path(ordner).rglob("*") if p.is_file())


def groesse_text(byte):
    return f"{byte / 1_000_000_000:.2f} GB"


def paket_pruefen(ordner):
    """Prüft den Paketordner; Rückgabe (Mängel, Größe in Byte)."""
    ordner = Path(ordner)
    maengel = []
    if not (ordner / PROGRAMM).is_file():
        maengel.append(f"{PROGRAMM} fehlt")
    modelle = ordner / "modelle"
    try:
        paketpruefung.pruefen(basis=modelle)
    except paketpruefung.PaketFehler as fehler:
        maengel.append(f"Modell: {fehler}")
    for name in ("LICENSE", "DRITTLIZENZEN.md"):
        if not (ordner / name).is_file():
            maengel.append(f"{name} fehlt im Paket")
    groesse = ordner_groesse(ordner) if ordner.is_dir() else 0
    if groesse >= FEHLER_GRENZE:
        maengel.append(f"Paket ist mit {groesse_text(groesse)} zu groß für die MSI (Grenze 2 GB)")
    return maengel, groesse


def _kennung(name, benutzt):
    roh = re.sub(r"[^A-Za-z0-9_.]", "_", name)
    if not roh or not (roh[0].isalpha() or roh[0] == "_"):
        roh = "_" + roh
    roh = roh[:60]
    kennung, nummer = roh, 1
    while kennung in benutzt:
        nummer += 1
        kennung = f"{roh}_{nummer}"
    benutzt.add(kennung)
    return kennung


def wxs_erzeugen(ordner, version=VERSION):
    """WiX-v4-Quelle: Installation pro Benutzer, Startmenü, optionale Desktopsymbole, ohne Autostart."""
    ordner = Path(ordner)
    benutzt = set()
    komponenten = []
    datei_kennungen = {}

    def verzeichnis(pfad, tiefe):
        zeilen = []
        einzug = "  " * tiefe
        for datei in sorted(p for p in pfad.iterdir() if p.is_file()):
            kennung = _kennung("D_" + str(datei.relative_to(ordner)), benutzt)
            komponenten.append(f"K_{kennung}")
            datei_kennungen[datei.relative_to(ordner).as_posix()] = kennung
            zeilen.append(f'{einzug}<Component Id="K_{kennung}">'
                          f'<File Id="{kennung}" Source={quoteattr(str(datei))} '
                          f'Name={quoteattr(datei.name)} KeyPath="yes" /></Component>')
        for unter in sorted(p for p in pfad.iterdir() if p.is_dir()):
            kennung = _kennung("V_" + str(unter.relative_to(ordner)), benutzt)
            zeilen.append(f'{einzug}<Directory Id="{kennung}" Name={quoteattr(unter.name)}>')
            zeilen += verzeichnis(unter, tiefe + 1)
            zeilen.append(f"{einzug}</Directory>")
        return zeilen

    inhalt = "\n".join(verzeichnis(ordner, 4))
    verweise = "\n".join(f'      <ComponentRef Id="{k}" />' for k in komponenten)
    exe = datei_kennungen[PROGRAMM]
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<!-- Erzeugt von tools/windows_bau.py. Nicht von Hand ändern. -->
<Wix xmlns="http://wixtoolset.org/schemas/v4/wxs">
  <Package Name="Diktator" Manufacturer="Diktator-Gemeinschaft" Version="{version}"
           UpgradeCode="{UPGRADE_CODE}" Scope="perUser" Language="1031" Codepage="1252"
           InstallerVersion="500" Compressed="yes">
    <MajorUpgrade DowngradeErrorMessage="Eine neuere Version von Diktator ist schon installiert." />
    <MediaTemplate EmbedCab="yes" />
    <Property Id="ARPCOMMENTS" Value="Sprache zu Text. Für NVDA und reine Tastaturbedienung gebaut, Test mit NVDA steht noch aus." />

    <StandardDirectory Id="LocalAppDataFolder">
      <Directory Id="ProgrammeOrdner" Name="Programs">
        <Directory Id="INSTALLFOLDER" Name="Diktator">
{inhalt}
        </Directory>
      </Directory>
    </StandardDirectory>

    <StandardDirectory Id="ProgramMenuFolder">
      <Component Id="K_Startmenue" Guid="2B6F1E0A-5D34-4C8E-A7B9-3E1D9C4F6A10">
        <Shortcut Id="S_Diktator" Name="Diktator" Description="Diktator starten"
                  Target="[INSTALLFOLDER]{PROGRAMM}" Arguments="starten" WorkingDirectory="INSTALLFOLDER" />
        <Shortcut Id="S_Aus" Name="Diktator aus" Description="Diktator beenden"
                  Target="[INSTALLFOLDER]{PROGRAMM}" Arguments="aus" WorkingDirectory="INSTALLFOLDER" />
        <Shortcut Id="S_Einstellungen" Name="Diktator Einstellungen" Description="Einstellungen öffnen"
                  Target="[INSTALLFOLDER]{PROGRAMM}" Arguments="einstellungen" WorkingDirectory="INSTALLFOLDER" />
        <RegistryValue Root="HKCU" Key="Software\\Diktator" Name="Startmenue" Type="integer" Value="1" KeyPath="yes" />
      </Component>
    </StandardDirectory>

    <StandardDirectory Id="DesktopFolder">
      <Component Id="K_Desktop" Guid="9D3A7C51-1E62-4B0F-8C45-6F2A0B7E3D98">
        <Shortcut Id="S_Desktop_Diktator" Name="Diktator" Description="Diktator starten"
                  Target="[INSTALLFOLDER]{PROGRAMM}" Arguments="starten" WorkingDirectory="INSTALLFOLDER" />
        <Shortcut Id="S_Desktop_Aus" Name="Diktator aus" Description="Diktator beenden"
                  Target="[INSTALLFOLDER]{PROGRAMM}" Arguments="aus" WorkingDirectory="INSTALLFOLDER" />
        <RegistryValue Root="HKCU" Key="Software\\Diktator" Name="Desktop" Type="integer" Value="1" KeyPath="yes" />
      </Component>
    </StandardDirectory>

    <!-- Kein Autostart: er bleibt eine Entscheidung im Reiter System der Einstellungen. -->
    <Feature Id="Programm" Title="Diktator" Level="1" AllowAdvertise="no">
{verweise}
      <ComponentRef Id="K_Startmenue" />
      <Feature Id="Desktopsymbole" Title="Symbole auf dem Desktop" Level="2" AllowAdvertise="no">
        <ComponentRef Id="K_Desktop" />
      </Feature>
    </Feature>

    <!-- Keine Dialoge mit Eingaben: die Installation läuft ohne Nachfrage durch (msiexec /qn geht auch).
         Am Ende sagt das Programm an, wie man startet; bei /qn (UILevel 2) bleibt es still. -->
    <CustomAction Id="Ansage" FileRef="{exe}" ExeCommand="installiert" Execute="immediate" Return="ignore" />
    <InstallExecuteSequence>
      <Custom Action="Ansage" After="InstallFinalize" Condition="NOT REMOVE AND UILevel &gt; 2" />
    </InstallExecuteSequence>
  </Package>
</Wix>
'''


def haupt(argumente=None):
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    unter = parser.add_subparsers(dest="befehl", required=True)
    unter.add_parser("trockenlauf")
    for name in ("modell-holen", "paket-pruefen", "summen", "dokumente"):
        unter.add_parser(name).add_argument("ziel", type=Path)
    wxs = unter.add_parser("wxs")
    wxs.add_argument("ordner", type=Path)
    wxs.add_argument("ausgabe", type=Path)
    wxs.add_argument("--version", default=VERSION)
    auswahl = parser.parse_args(argumente)
    try:
        if auswahl.befehl == "trockenlauf":
            maengel = trockenlauf()
            for zeile in maengel:
                print(f"Mangel: {zeile}", file=sys.stderr)
            print(f"Trockenlauf: {len(modul_namen())} Module benannt, "
                  f"{'vollständig' if not maengel else str(len(maengel)) + ' Mängel'}.")
            return 1 if maengel else 0
        if auswahl.befehl == "modell-holen":
            modell_holen(auswahl.ziel)
        elif auswahl.befehl == "dokumente":
            dokumente_kopieren(auswahl.ziel)
        elif auswahl.befehl == "summen":
            summen_schreiben(auswahl.ziel)
        elif auswahl.befehl == "paket-pruefen":
            maengel, groesse = paket_pruefen(auswahl.ziel)
            print(f"Paketgröße: {groesse_text(groesse)} (Schätzung: {SCHAETZUNG})")
            if groesse >= WARN_GRENZE:
                print(f"::warning::Das Paket ist mit {groesse_text(groesse)} größer als 1,5 GB.")
            for zeile in maengel:
                print(f"Mangel: {zeile}", file=sys.stderr)
            return 1 if maengel else 0
        elif auswahl.befehl == "wxs":
            auswahl.ausgabe.write_text(wxs_erzeugen(auswahl.ordner, auswahl.version),
                                       encoding="utf-8")
        return 0
    except (OSError, ValueError, paketpruefung.PaketFehler, ImportError) as fehler:
        logger.exception("Befehl %s fehlgeschlagen", auswahl.befehl)
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(haupt())
