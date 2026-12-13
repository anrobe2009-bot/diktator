# PyInstaller-Spec für Diktator.exe (onedir, ohne Konsolenfenster).
# Aufruf aus dem Ordner diktat2:  pyinstaller diktator.spec --noconfirm
# Die Listen stehen in tools/windows_bau.py, damit Spec und Trockenlauf dasselbe benennen.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

wurzel = Path(SPECPATH)
sys.path.insert(0, str(wurzel / "tools"))
import windows_bau  # noqa: E402

datas, binaries, hiddenimports = [], [], list(windows_bau.modul_namen())
for quelle, ziel in windows_bau.DATEN:
    datas.append((str(wurzel / quelle), ziel))
# Lizenzen und Dokumente legt `windows_bau.py dokumente` neben die Exe (nicht nach _internal).
for paket in windows_bau.SAMMELN:
    try:
        d, b, h = collect_all(paket)
    except Exception:     # Paket nicht installiert: der Trockenlauf der Exe meldet es später
        continue
    datas += d
    binaries += b
    hiddenimports += h

analyse = Analysis(
    [str(wurzel / windows_bau.EINSTIEG)],
    pathex=[str(wurzel), str(wurzel.parent)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=list(windows_bau.AUSSCHLUSS),
)
archiv = PYZ(analyse.pure)
programm = EXE(
    archiv, analyse.scripts, [],
    exclude_binaries=True,
    name="Diktator",
    console=False,          # fensterlos: Fehler werden angesagt und protokolliert, nicht gedruckt
    icon=None,
)
COLLECT(programm, analyse.binaries, analyse.datas, name="Diktator")
