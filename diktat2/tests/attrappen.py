"""Attrappen für Aufnahmewerkzeug und Erkennungsmodell; kein Mikrofon, kein Modell."""

import struct
import wave
from pathlib import Path
from types import SimpleNamespace

TON = [8000, -8000] * 8000  # eine Sekunde hörbares Signal


def wav_schreiben(pfad, proben, rate=16000, kanaele=1):
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(kanaele)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(proben)}h", *proben))


class Prozess:
    """Wie subprocess.Popen; schreibt die WAV-Datei beim Signal, wie pw-record."""

    def __init__(self, befehl, *, proben=TON, rate=16000, kanaele=1, stirbt=False,
                 stopp_anlegen=False, haengt=False):
        self.befehl = befehl
        self.ziel = Path(befehl[-1])
        self.proben, self.rate, self.kanaele = proben, rate, kanaele
        self.returncode = 1 if stirbt else None
        self.haengt = haengt
        self.signale = []
        self.getoetet = False
        if stopp_anlegen:
            (self.ziel.parent / "stopp").touch()

    def poll(self):
        return self.returncode

    def send_signal(self, nummer):
        self.signale.append(nummer)
        if not self.haengt:
            self._fertig()

    def wait(self, timeout=None):
        if self.returncode is None:
            import subprocess
            raise subprocess.TimeoutExpired("attrappe", timeout)
        return self.returncode

    def kill(self):
        self.getoetet = True
        self._fertig()

    def _fertig(self):
        if self.proben is not None:
            wav_schreiben(self.ziel, self.proben, self.rate, self.kanaele)
        self.returncode = 0


class Fabrik:
    """Merkt sich die gestarteten Prozesse."""

    def __init__(self, **einstellungen):
        self.einstellungen = einstellungen
        self.prozesse = []

    def __call__(self, befehl):
        prozess = Prozess(befehl, **self.einstellungen)
        self.prozesse.append(prozess)
        return prozess


class Modell:
    def __init__(self, text="hallo welt"):
        self.text = text
        self.aufrufe = 0
        self.kwargs = {}

    def transcribe(self, daten, **kwargs):
        self.aufrufe += 1
        self.kwargs = kwargs
        return iter([SimpleNamespace(text=f" {self.text} ")]), None
