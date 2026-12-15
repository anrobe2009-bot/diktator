# PyInstaller-Spec für das Linux-Programm "Diktator" (onedir).
# Aufruf aus dem Ordner diktat2:  pyinstaller diktator-linux.spec --noconfirm
# Die Listen stehen in tools/linux_bau.py (und darüber in tools/windows_bau.py), damit Spec
# und Trockenlauf dasselbe benennen.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

wurzel = Path(SPECPATH)
sys.path.insert(0, str(wurzel / "tools"))
import linux_bau  # noqa: E402

datas, binaries, hiddenimports = [], [], list(linux_bau.modul_namen())
for quelle, ziel in linux_bau.DATEN:
    datas.append((str(wurzel / quelle), ziel))
for paket in linux_bau.SAMMELN:
    try:
        d, b, h = collect_all(paket)
    except Exception:     # Paket nicht installiert: der Trockenlauf des Programms meldet es später
        continue
    datas += d
    binaries += b
    hiddenimports += h

analyse = Analysis(
    [str(wurzel / linux_bau.EINSTIEG)],
    pathex=[str(wurzel), str(wurzel.parent)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=list(linux_bau.AUSSCHLUSS),
)
archiv = PYZ(analyse.pure)
programm = EXE(
    archiv, analyse.scripts, [],
    exclude_binaries=True,
    name=linux_bau.PROGRAMM,
    console=True,           # Linux: die Ausgabe von --version und --trockenlauf muss sichtbar bleiben
    icon=None,
)
COLLECT(programm, analyse.binaries, analyse.datas, name=linux_bau.PROGRAMM)
