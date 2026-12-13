"""Unittest-Module getrennt, zeitbegrenzt und ohne Desktop ausführen."""

import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


def haupt() -> int:
    logger = logging.getLogger("diktat2.testlauf")
    try:
        datei = Path(os.environ.get(
            "DIKTAT2_TEST_LOG_DATEI", "~/.local/share/diktat2/testlauf.log")).expanduser()
        datei.parent.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(filename=datei, filemode="w", encoding="utf-8",
                            level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        zeitgrenze = float(os.environ.get("DIKTAT2_TEST_ZEITGRENZE", "60"))
        if zeitgrenze <= 0:
            raise ValueError("Die Zeitgrenze muss positiv sein")
        for werkzeug in ("nice", "ionice"):
            if not shutil.which(werkzeug):
                logger.warning("%s fehlt; Prioritätsabsenkung eingeschränkt", werkzeug)
        wurzel = Path(__file__).resolve().parents[1]
        def finden(muster):
            return sorted(".".join(p.relative_to(wurzel).with_suffix("").parts)
                          for p in (wurzel / "tests").rglob(muster))
        module = finden("test_*.py")
        # Echtläufe (echtes Modell) nur auf ausdrücklichen Wunsch, sonst nicht gestartet.
        echt = finden("echt_*.py")
        if os.environ.get("DIKTAT2_ECHT") == "1":
            module += echt
        elif echt:
            logger.info("Echtläufe nicht gestartet (DIKTAT2_ECHT fehlt): %s", ", ".join(echt))
        if sys.argv[1:]:
            unbekannt = set(sys.argv[1:]) - set(module)
            if unbekannt:
                raise ValueError("Unbekannte Testmodule: " + ", ".join(sorted(unbekannt)))
            module = list(dict.fromkeys(sys.argv[1:]))
        if not module:
            raise ValueError("Keine Testmodule gefunden")
        umgebung = os.environ.copy()
        umgebung.update(QT_QPA_PLATFORM="offscreen", NO_AT_BRIDGE="1", QT_ACCESSIBILITY="0")
        for name in ("DISPLAY", "WAYLAND_DISPLAY"):
            umgebung.pop(name, None)
        fehler = 0
        for modul in module:
            try:
                ergebnis = subprocess.run(
                    [sys.executable, "-m", "unittest", "-v", modul], cwd=wurzel,
                    env=umgebung, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=zeitgrenze, check=False)
                ausgabe = ergebnis.stdout + ergebnis.stderr
                logger.info("%s, Rückgabewert %s\n%s", modul, ergebnis.returncode, ausgabe)
                zahlen = re.findall(r"Ran (\d+) tests?", ausgabe)
                anzahl = zahlen[-1] if zahlen else "0"
                uebersprungen = "skipped=" in ausgabe or "... skipped " in ausgabe
                gruen = ergebnis.returncode == 0 and bool(zahlen) and not uebersprungen
                speichergrenze = (ergebnis.returncode in (-9, 137)
                                 or any(hinweis in ausgabe for hinweis in (
                                     "MemoryError", "Cannot allocate memory", "std::bad_alloc",
                                     "cannot allocate memory", "failed to map segment")))
                gruen = gruen and not speichergrenze
                hinweis = ": Speichergrenze" if speichergrenze else ""
                print(f"{'gruen' if gruen else 'rot'} {anzahl} {modul}{hinweis}", flush=True)
                if not gruen:
                    fehler += 1
                    for zeile in ausgabe.splitlines():
                        if (zeile.startswith(("FAIL:", "ERROR:", "AssertionError:", "OK (skipped="))
                                or 'File "' in zeile or "... skipped " in zeile):
                            print(f"rot 0 {zeile.strip()}", flush=True)
            except subprocess.TimeoutExpired:
                logger.exception("Zeitgrenze bei %s überschritten", modul)
                print(f"rot 0 {modul}: Zeitgrenze", flush=True)
                fehler += 1
        return int(bool(fehler))
    except Exception:
        logger.exception("Testlauf fehlgeschlagen")
        print("rot 0 tools/testlauf.py: Testlauf fehlgeschlagen", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(haupt())
