"""Aufnahme unter Windows mit sounddevice (PortAudio), als Ersatz für pw-record und Co.

Entscheidung: sounddevice statt WASAPI-Eigenbau. Das Rad bringt PortAudio mit (wenige MB),
braucht für RawInputStream kein numpy und löst Geräteliste und Umrechnung auf 16 kHz mono.
Die Klasse hat die Schnittstelle eines Unterprozesses (poll, send_signal, wait, kill), damit
`aufnahme.aufnehmen` unverändert für beide Systeme gilt.
"""

import importlib
import logging
import queue
import threading
import wave

logger = logging.getLogger("diktat2.aufnahme.windows")

ABTASTRATE = 16000
BLOCK = 1024
MELDUNG_KEIN_MIKROFON = ("Kein Mikrofon gefunden oder der Zugriff ist gesperrt. Mikrofon "
                         "anschließen und unter Windows in den Datenschutzeinstellungen "
                         "für Desktop-Apps erlauben.")


class MikrofonFehler(OSError):
    """Mikrofon nicht nutzbar; `meldung` ist ein ruhiger deutscher Satz für den Nutzer."""

    def __init__(self, meldung=MELDUNG_KEIN_MIKROFON):
        super().__init__(meldung)
        self.meldung = meldung


def sounddevice_laden():
    try:
        return importlib.import_module("sounddevice")
    except (ImportError, OSError) as fehler:
        logger.error("sounddevice nicht ladbar: %s", type(fehler).__name__)
        raise MikrofonFehler("Die Aufnahmebibliothek sounddevice fehlt oder ist defekt.") \
            from None


def eingabegeraete(sd=None):
    """[(Index, Name)] aller Geräte mit Eingang; leer, wenn keins da ist."""
    try:
        sd = sd or sounddevice_laden()
        return [(nummer, geraet["name"]) for nummer, geraet in enumerate(sd.query_devices())
                if geraet.get("max_input_channels", 0) > 0]
    except (OSError, ValueError, KeyError, TypeError):
        logger.exception("Eingabegeräte nicht lesbar")
        return []
    except Exception:       # PortAudioError ist keine OSError
        logger.exception("Eingabegeräte nicht lesbar")
        return []


def geraet_waehlen(name, sd=None):
    """Gerätenummer zum gewünschten Namen (Teiltext, ohne Groß/Klein) oder None = Standard."""
    name = (name or "").strip().lower()
    if not name:
        return None
    for nummer, geraetename in eingabegeraete(sd):
        if name in geraetename.lower():
            return nummer
    logger.warning("Gewähltes Mikrofon nicht gefunden, es gilt das Standardmikrofon.")
    return None


class SounddeviceAufnahme:
    """Schreibt Mikrofondaten als WAV (16 kHz, mono, 16 Bit), bis `send_signal` kommt."""

    def __init__(self, ziel, geraet=None, sd=None):
        sd = sd or sounddevice_laden()
        self.returncode = None
        self._warteschlange = queue.Queue()
        self._ende = threading.Event()
        self._sperre = threading.Lock()
        self._fehler = None
        self._wav = wave.open(str(ziel), "wb")
        self._wav.setnchannels(1)
        self._wav.setsampwidth(2)
        self._wav.setframerate(ABTASTRATE)
        try:
            self._strom = sd.RawInputStream(samplerate=ABTASTRATE, channels=1, dtype="int16",
                                            blocksize=BLOCK, device=geraet,
                                            callback=self._rueckruf)
            self._strom.start()
        except Exception as fehler:     # PortAudioError und ValueError, nie den Inhalt melden
            logger.error("Mikrofon nicht startbar: %s", type(fehler).__name__)
            self._wav.close()
            raise MikrofonFehler() from None
        self._faden = threading.Thread(target=self._schreiben, name="diktat2-aufnahme",
                                       daemon=True)
        self._faden.start()

    def _rueckruf(self, daten, frames, zeit, status):
        if status:
            logger.warning("Aufnahmestatus: %s", status)
        self._warteschlange.put(bytes(daten))

    def _schreiben(self):
        try:
            while True:
                try:
                    block = self._warteschlange.get(timeout=0.1)
                except queue.Empty:
                    if self._ende.is_set():
                        break
                    continue
                self._wav.writeframes(block)
        except (OSError, wave.Error):
            logger.exception("Aufnahme nicht schreibbar")
            self._fehler = True
        finally:
            try:
                self._wav.close()
            except (OSError, wave.Error):
                logger.exception("WAV-Datei nicht geschlossen")

    def poll(self):
        if self.returncode is None and self._fehler:
            self.returncode = 1
        return self.returncode

    def _stoppen(self):
        with self._sperre:
            if self._ende.is_set():
                return
            try:
                self._strom.stop()
                self._strom.close()
            except Exception:
                logger.exception("Mikrofon ließ sich nicht sauber schließen")
            self._ende.set()
        self._faden.join(5.0)
        if self.returncode is None:
            self.returncode = 0

    def send_signal(self, _signal=None):
        self._stoppen()

    def wait(self, timeout=None):
        self._faden.join(timeout)
        if self._faden.is_alive():
            import subprocess
            raise subprocess.TimeoutExpired("sounddevice", timeout)
        return self.returncode

    def kill(self):
        self._stoppen()

    terminate = kill
