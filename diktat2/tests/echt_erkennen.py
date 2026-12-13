"""Echtlauf mit dem echten Modell small; nur mit DIKTAT2_ECHT=1.

Sprache kommt aus espeak-ng in eine Datei (kein Lautsprecher, kein Mikrofon).
Aufruf: DIKTAT2_ECHT=1 sh tools/tests_still.sh tests.echt_erkennen
"""

from tests import stille  # noqa: F401

import contextlib
import io
import logging
import os
import shutil
import subprocess
import tempfile
import time
import unittest
import wave
from pathlib import Path

from kern import befehl, erkennen
from tests.attrappen import wav_schreiben
from ton import klang

logger = logging.getLogger("diktat2.test.echt")
SATZ = "Guten Morgen, heute ist ein schöner Tag."


def wortfehler(text):
    """Wortabstand zum bekannten künstlichen Satz; kein Diktattext im Log."""
    def woerter(wert):
        return [wort.strip(".,!?").casefold() for wort in wert.split()]

    erwartet, erkannt = woerter(SATZ), woerter(text)
    vorher = list(range(len(erkannt) + 1))
    for nummer, wort in enumerate(erwartet, 1):
        zeile = [nummer]
        for spalte, vergleich in enumerate(erkannt, 1):
            zeile.append(min(zeile[-1] + 1, vorher[spalte] + 1,
                             vorher[spalte - 1] + (wort != vergleich)))
        vorher = zeile
    return vorher[-1], len(erwartet)


@unittest.skipUnless(os.environ.get("DIKTAT2_ECHT") == "1", "nur mit DIKTAT2_ECHT=1")
class EchtlaufTest(unittest.TestCase):
    def test_vergleich_startton_vad_und_wortliste(self):
        """Nur im Prüfstand: synthetische Sprache, Ton und Stille, keine Geräte."""
        for werkzeug in ("espeak-ng", "ffmpeg"):
            if not shutil.which(werkzeug):
                self.fail(f"{werkzeug} fehlt für den Vergleich")
        with tempfile.TemporaryDirectory(prefix="vergleich-") as ordner:
            roh, sprache, mischung = (Path(ordner) / name
                                     for name in ("roh.wav", "sprache.wav", "mischung.wav"))
            subprocess.run(["espeak-ng", "-v", "de", "-w", str(roh), SATZ],
                           check=True, timeout=30, capture_output=True)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(roh), "-ar",
                            "16000", "-ac", "1", "-sample_fmt", "s16", str(sprache)],
                           check=True, timeout=30, capture_output=True)
            with wave.open(str(sprache), "rb") as datei:
                import struct
                anzahl = datei.getnframes()
                proben = list(struct.unpack(f"<{anzahl}h", datei.readframes(anzahl)))
            sperre = klang.start_sperrdauer()
            ton = klang.werte_start()[::3][:round(sperre * 16000)]
            ton += [0] * (round(sperre * 16000) - len(ton))
            wav_schreiben(mischung, ton + proben + [0] * 8000)
            modell = erkennen.modell_laden("small")  # ausschließlich lokal
            for schnitt, vad, wortliste in ((0.0, False, True),
                                          (sperre, False, True),
                                          (sperre, True, True),
                                          (sperre, False, False),
                                          (sperre, True, False)):
                beginn = time.monotonic()
                try:
                    text = erkennen.erkennen(
                        mischung, modell=modell, modellname="small",
                        anfang_verwerfen=schnitt, vad_filter=vad, mit_wortliste=wortliste)
                except erkennen.LeereAufnahme:
                    text = ""
                fehler, anzahl = wortfehler(text)
                logger.info("VERGLEICH Schnitt=%.3f VAD=%s Wortliste=%s "
                            "Wortfehler=%d/%d Zeichen=%d Laufzeit=%.3f",
                            schnitt, vad, wortliste, fehler, anzahl, len(text),
                            time.monotonic() - beginn)

    def test_echtes_modell_small(self):
        for werkzeug in ("espeak-ng", "ffmpeg"):
            if not shutil.which(werkzeug):
                logger.error("%s fehlt für den Echtlauf", werkzeug)
                self.fail(f"{werkzeug} fehlt")
        with tempfile.TemporaryDirectory(prefix="echt-") as ordner:
            roh, wav = Path(ordner) / "roh.wav", Path(ordner) / "satz.wav"
            subprocess.run(["espeak-ng", "-v", "de", "-w", str(roh), SATZ],
                           check=True, timeout=30, capture_output=True)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(roh), "-ar",
                            "16000", "-ac", "1", "-sample_fmt", "s16", str(wav)],
                           check=True, timeout=30, capture_output=True)
            aus, fehler = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(fehler):
                code = befehl.haupt(["erkennen", str(wav)])
        self.assertEqual(code, 0, fehler.getvalue())
        text = aus.getvalue().lower()
        self.assertIn("morgen", text)
        self.assertIn("tag", text)
        protokoll = Path(os.environ["DIKTAT2_LOG_DATEI"]).read_text(encoding="utf-8")
        self.assertIn("Ladezeit", protokoll)
        self.assertNotIn("Morgen", protokoll)
