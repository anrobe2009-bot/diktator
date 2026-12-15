"""Ein Prozess mit Fäden statt Prozesskette (Windows): Taste, Steuerung, Kern und Ton.

Dieselbe Steuerlogik wie unter Linux (`steuern.lauf.Steuerung`): Der Kern (Aufnahme und
Erkennung) und der Einfügeschritt laufen hier nicht als Unterprozess, sondern als Faden hinter
einer Popen-ähnlichen Hülle (`ThreadProzess`). Die Taste liefert START/STOPP/UMSCHALTEN in eine
Warteschlange, die Steuerung schickt ihre Tonbefehle in eine zweite, der Tonfaden spielt sie.

Beenden ohne /proc und ohne Signale: "Diktator aus" legt eine Stopp-Anfrage im Laufzeitordner
an (`aus()`), die Hauptschleife prüft sie alle 0,25 s. Doppelstart wird per Mutex verhindert.
Alle Systemzugriffe sind austauschbar; die Tests laufen unter Linux mit Attrappen.
"""

import io
import logging
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time

from kern import paketpruefung
from kern.startschritte import StartFehler, Startablauf
import plattform
from plattform import ansage as ansage_modul, pfade
from plattform.einzelstart import Einzelstart

logger = logging.getLogger("diktat2.steuern.einprozess")
STOPP_DATEI = "stopp.anfrage"
PID_DATEI = "diktator.pid"
TAKT = 0.25
STEUERUNG_ENDE_FRIST = 8.0
AUS_FRIST = 15.0
ERFOLG, FEHLER, KEIN_HAKEN, SCHON_AKTIV = 0, 1, 3, 4
ERSTSTART_MARKE = "erststart.erledigt"
BEREIT_ERST = "Diktator ist bereit, mit Strg und Umschalt halten und sprechen."
BEREIT_KURZ = "Diktator ist bereit."


class ThreadWeiche:
    """Ersetzt sys.stdout/sys.stderr: jeder Faden schreibt in seinen eigenen Puffer, sonst durch."""

    def __init__(self, original):
        self._original = original
        self._lokal = threading.local()

    def ziel_setzen(self, ziel):
        self._lokal.ziel = ziel

    def ziel_loeschen(self):
        self._lokal.ziel = None

    def write(self, text):
        ziel = getattr(self._lokal, "ziel", None) or self._original
        return ziel.write(text) if ziel is not None else len(text)

    def flush(self):
        ziel = getattr(self._lokal, "ziel", None) or self._original
        if ziel is not None and hasattr(ziel, "flush"):
            ziel.flush()

    def isatty(self):
        return False

    def __getattr__(self, name):
        if self._original is None:
            raise AttributeError(name)
        return getattr(self._original, name)


_weichen = {}


def weichen_installieren():
    """Einmalig: stdout und stderr durch Fadenweichen ersetzen. Gibt (aus, fehler) zurück."""
    if not _weichen:
        _weichen["aus"] = ThreadWeiche(sys.stdout)
        _weichen["fehler"] = ThreadWeiche(sys.stderr)
    sys.stdout, sys.stderr = _weichen["aus"], _weichen["fehler"]
    return _weichen["aus"], _weichen["fehler"]


class _Fehlerstrom(io.StringIO):
    """Fehlerausgabe eines Fadenprozesses; liest nur das Neue (nicht blockierend)."""

    def __init__(self):
        super().__init__()
        self._gelesen = 0
        self._sperre = threading.Lock()
        self.closed_flag = False

    def write(self, text):
        with self._sperre:
            self.seek(0, io.SEEK_END)
            return super().write(text)

    def neu(self):
        with self._sperre:
            alles = self.getvalue()
            neu, self._gelesen = alles[self._gelesen:], len(alles)
            return neu


class ThreadProzess:
    """Popen-ähnliche Hülle um eine Funktion, die in einem Faden läuft."""

    def __init__(self, funktion, weichen, braucht_eingabe=False):
        self._funktion = funktion
        self._weichen = weichen
        self._ausgabe = io.StringIO()
        self._fehler = _Fehlerstrom()
        self._fertig = threading.Event()
        self._eingabe = None
        self._eingabe_da = threading.Event()
        self._braucht_eingabe = braucht_eingabe
        self.returncode = None
        self.stderr = self           # `close()` und `closed` für die Steuerung
        self.closed = False
        self._faden = threading.Thread(target=self._lauf, name="diktat2-kern", daemon=True)
        self._faden.start()

    def close(self):
        self.closed = True

    def _lauf(self):
        aus, fehler = self._weichen
        aus.ziel_setzen(self._ausgabe)
        fehler.ziel_setzen(self._fehler)
        code = 1
        try:
            if self._braucht_eingabe:
                self._eingabe_da.wait()
                code = self._funktion(self._eingabe, self._ausgabe)
            else:
                code = self._funktion()
        except SystemExit as ende:
            code = ende.code if isinstance(ende.code, int) else 1
        except Exception:
            logger.exception("Fadenprozess abgestürzt")
        finally:
            aus.ziel_loeschen()
            fehler.ziel_loeschen()
            self.returncode = 1 if code is None else code
            self._fertig.set()

    def poll(self):
        return self.returncode if self._fertig.is_set() else None

    def fehler_lesen(self):
        return self._fehler.neu().encode("utf-8")

    def communicate(self, input=None, timeout=None):
        if input is not None and self._eingabe is None:
            self._eingabe = input
            self._eingabe_da.set()
        if not self._fertig.wait(timeout):
            raise subprocess.TimeoutExpired("fadenprozess", timeout)
        return self._ausgabe.getvalue(), self._fehler.neu()

    def terminate(self):
        self._eingabe_da.set()      # wartenden Faden freigeben; ein laufender endet von selbst

    kill = terminate


def kern_funktion(argumente):
    def lauf():
        from kern.befehl import haupt
        return haupt(argumente)
    return lauf


def einfuegen_funktion(terminal):
    def lauf(text, ausgabe):
        from einfuegen.__main__ import haupt
        return haupt(["--terminal"] if terminal else [],
                     eingang=io.StringIO(text), ausgang=ausgabe)
    return lauf


def thread_popen_fabrik(weichen, kern=kern_funktion, einfuegen=einfuegen_funktion):
    """Popen-Ersatz für `Steuerung`: erkennt die beiden Befehle der Linux-Fassung."""

    def popen(befehl, **_ignoriert):
        if "diktat2.einfuegen" in befehl:
            return ThreadProzess(einfuegen("--terminal" in befehl), weichen, True)
        if "diktieren" in befehl:
            return ThreadProzess(kern(list(befehl[befehl.index("diktieren"):])), weichen)
        raise OSError("Unbekannter Befehl für den Fadenprozess")
    return popen


class ZeilenEingang:
    """Dateiähnlich: readline() für `steuern.lauf._lesen`, gefüttert von der Taste."""

    def __init__(self):
        self._zeilen = queue.Queue()

    def zeile_senden(self, zeile):
        self._zeilen.put(f"{zeile}\n")

    def schliessen(self):
        self._zeilen.put("")

    def readline(self, _grenze=-1):
        return self._zeilen.get()


class ZeilenAusgang:
    """Dateiähnlich: write() sammelt Zeilen für den Tonfaden."""

    def __init__(self, warteschlange):
        self._q = warteschlange
        self._rest = ""

    def write(self, text):
        self._rest += text
        while "\n" in self._rest:
            zeile, self._rest = self._rest.split("\n", 1)
            self._q.put(zeile)
        return len(text)

    def flush(self):
        pass


def laufzeit(ordner=None):
    ordner = Path(pfade.laufzeit_ordner() if ordner is None else ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    return ordner


class Einprozess:
    def __init__(self, quelle_fabrik, ton_fabrik, ansage, ordner=None, einzelstart=None,
                 popen=None, terminal=None, uhr=time.monotonic, weichen=None, vorstart=None,
                 bereit_melden=None, belegung=None):
        from kern import tastenbelegung
        self.belegung = belegung or tastenbelegung.standard()   # die Diktiertaste
        self.quelle_fabrik, self.ton_fabrik, self.ansage = quelle_fabrik, ton_fabrik, ansage
        self.ordner = laufzeit(ordner)
        self.einzelstart = einzelstart or Einzelstart()
        self.uhr = uhr
        self.weichen = weichen if weichen is not None else weichen_installieren()
        self.popen = popen or thread_popen_fabrik(self.weichen)
        self.terminal = terminal
        self.bereit_melden = bereit_melden   # sagt "bereit" an; None = nur ins Protokoll
        self.vorstart = vorstart      # prüft Modell und lädt es (Paket); None = nichts zu tun
        self.stopp = threading.Event()
        self.ergebnis = ERFOLG

    def _hoerbar_fehler(self, text, ton):
        logger.error("%s", text)
        try:
            self.ansage(text)
        finally:
            ton.put("FEHLER")

    def laufen(self):
        from kern.protokoll import protokoll_einrichten
        from steuern import lauf as steuern_lauf
        from taste.lauf import laufen as taste_laufen
        from taste.quelle import QuelleFehler
        from taste.zustand import Tastenmaschine
        from ton import lauf as ton_lauf
        from ton.klang import Klaenge

        if not self.einzelstart.belegen():
            self.ansage("Diktator läuft schon.")
            return SCHON_AKTIV
        stopp_datei = self.ordner / STOPP_DATEI
        pid_datei = self.ordner / PID_DATEI
        eingabe, ton_zeilen = ZeilenEingang(), queue.Queue()
        ton = ton_faden = quelle = None
        try:
            protokoll_einrichten()
            stopp_datei.unlink(missing_ok=True)
            pid_datei.write_text(str(os.getpid()), encoding="ascii")
            ablauf = Startablauf(self.ansage)
            ton = self.ton_fabrik()
            try:
                ton_ok = ablauf.ausfuehren(
                    "ton", lambda _abbruch: ton.starten(), 10.0,
                    "Die Tonausgabe startet nicht. Der Diktator bleibt still.")
            except StartFehler:
                ton_ok = True        # die Ansage ist erfolgt; weiter ohne Gewähr für Töne
            if not ton_ok:
                self.ansage("Die Tonausgabe ist nicht verfügbar. Der Diktator bleibt still.")
            ton_faden = threading.Thread(
                target=ton_lauf.laufen, args=(iter(ton_zeilen.get, None), Klaenge(), ton, self.uhr),
                name="diktat2-tonzeilen", daemon=True)
            ton_faden.start()
            try:
                if self.vorstart is not None:
                    self.vorstart(ablauf)
                quelle = ablauf.ausfuehren(
                    "taste", lambda _abbruch: self.quelle_fabrik(), 15.0,
                    "Die Tastenüberwachung startet nicht. Bitte Diktator neu starten.")
            except QuelleFehler as fehler:
                self._hoerbar_fehler(str(fehler), ton_zeilen)
                self.ergebnis = KEIN_HAKEN
                return self.ergebnis
            except StartFehler:
                ton_zeilen.put("FEHLER")
                self.ergebnis = FEHLER
                return self.ergebnis
            except paketpruefung.PaketFehler as fehler:
                self._hoerbar_fehler(str(fehler), ton_zeilen)
                self.ergebnis = FEHLER
                return self.ergebnis
            parameter = dict(popen=self.popen, ordner=self._arbeitsordner, hinweis=self.ansage,
                             terminal=self.terminal, fehler_ansagen=True)
            steuer_faden = threading.Thread(
                target=steuern_lauf.haupt, name="diktat2-steuerung", daemon=True,
                kwargs=dict(eingabe=eingabe, ausgabe=ZeilenAusgang(ton_zeilen),
                            fehler=self.weichen[1], signale=False, **parameter))
            steuer_faden.start()

            def tasten():
                try:
                    taste_laufen(quelle, Tastenmaschine(self.uhr, kombination=self.belegung.kombination),
                                 self.uhr, eingabe.zeile_senden)
                except QuelleFehler as fehler:
                    self._hoerbar_fehler(str(fehler), ton_zeilen)
                    self.ergebnis = KEIN_HAKEN
                except Exception:
                    logger.exception("Tastenfaden abgestürzt")
                    self.ergebnis = FEHLER
                finally:
                    self.stopp.set()

            threading.Thread(target=tasten, name="diktat2-taste", daemon=True).start()
            self.ansage_bereit(ablauf.dauer())
            while not self.stopp.is_set():
                if stopp_datei.exists():
                    logger.info("Stopp-Anfrage gefunden")
                    break
                if not steuer_faden.is_alive():
                    logger.error("Steuerungsfaden beendet")
                    self.ergebnis = FEHLER
                    break
                self.stopp.wait(TAKT)
            eingabe.schliessen()
            steuer_faden.join(STEUERUNG_ENDE_FRIST)
            if self.ergebnis == ERFOLG:
                ton_zeilen.put("FERTIG")     # hörbarer Abschluss, derselbe Endton wie unter Linux
            return self.ergebnis
        except KeyboardInterrupt:
            return ERFOLG
        finally:
            ton_zeilen.put(None)
            if ton_faden is not None:
                ton_faden.join(5.0)       # alle Tonbefehle sind an den Spieler übergeben
            if ton is not None:
                ton.warten()
                ton.beenden()
            if quelle is not None:
                quelle.schliessen()
            stopp_datei.unlink(missing_ok=True)
            pid_datei.unlink(missing_ok=True)
            self.einzelstart.freigeben()

    def ansage_bereit(self, dauer=0.0):
        """Hörbar bereit melden: beim ersten Start mit Bedienhinweis, danach kurz."""
        logger.info("Diktator bereit nach %.1f s", dauer)
        marke = self.ordner / ERSTSTART_MARKE
        erst = not marke.exists()
        try:
            marke.write_text("1\n", encoding="ascii")
        except OSError:
            logger.warning("Erststart-Marke nicht schreibbar")
        if self.bereit_melden is not None:
            self.bereit_melden(self.belegung.ansage() if erst else BEREIT_KURZ)

    def _arbeitsordner(self):
        return tempfile.TemporaryDirectory(prefix=".diktator-steuern-", dir=self.ordner)


def linux_ton_fabrik(melden, umgebung=None, suche=None):
    """Tonausgabe der Linux-Fassung im Einprozess-Betrieb (pw-play oder paplay, wie `ton.lauf`)."""
    import shutil
    from ton.lauf import _AusgangLeser
    from ton.klang import ausklang_aktiv
    from ton.wiedergabe import WachStrom, werkzeug_suchen
    umgebung = os.environ if umgebung is None else umgebung
    werkzeug = werkzeug_suchen(suche or shutil.which)
    if werkzeug is None:
        raise OSError("Kein Wiedergabewerkzeug (pw-play oder paplay) gefunden")
    leser = _AusgangLeser()
    return WachStrom(werkzeug, subprocess.Popen, melden, wach=umgebung.get("DIKTAT2_TON_WACH") != "0",
                     rauschen=umgebung.get("DIKTAT2_TON_RAUSCHEN") != "0",
                     nachlauf=ausklang_aktiv(umgebung), ziel=leser(), ziel_lesen=leser)


def linux_starten():
    """Einstieg `Diktator starten` im gepackten Linux-Paket: ein Prozess mit Fäden.

    Die Prozesskette des Quelltextbetriebs braucht `python -m diktat2.taste` und gleichartige
    Aufrufe; im gepackten Programm gibt es keinen Python-Aufruf. Darum laufen Taste, Steuerung,
    Kern und Ton wie unter Windows als Fäden, mit den Linux-Teilen (XInput2, pw-play, xclip).
    """
    from kern import paketstart, tastenbelegung
    from plattform import linux_umgebung
    from plattform.einzelstart import DateiEinzelstart
    from taste.quelle import XInputQuelle

    linux_umgebung.installieren()
    belegung = tastenbelegung.aus_einstellungen()
    pfad = pfade.laufzeit_ordner() / "einzelstart.sperre"

    def melden(text):
        print(f"Fehler: {text}", file=sys.stderr, flush=True)

    prozess = Einprozess(lambda: XInputQuelle(belegung), lambda: linux_ton_fabrik(melden),
                         ansage_modul.linux_sprechen,
                         einzelstart=DateiEinzelstart(pfad), vorstart=paketstart.linux_vorstart,
                         bereit_melden=ansage_modul.linux_sprechen, belegung=belegung)
    return prozess.laufen()


def starten():
    """Einstieg `python -m diktat2 starten`: unter Linux die Fäden-Fassung, sonst Windows."""
    if not plattform.ist_windows():
        return linux_starten()
    from steuern import fenster_windows
    from taste.quelle_windows import WindowsQuelle
    from ton.wiedergabe_windows import WindowsTon

    def melden(text):
        print(f"Fehler: {text}", file=sys.stderr, flush=True)

    from kern import paketstart, tastenbelegung

    belegung = tastenbelegung.aus_einstellungen()
    prozess = Einprozess(lambda: WindowsQuelle(belegung=belegung), lambda: WindowsTon(melden),
                         ansage_modul.sprechen,
                         terminal=fenster_windows.ist_terminal, vorstart=paketstart.vorstart,
                         bereit_melden=ansage_modul.sprechen, belegung=belegung)
    return prozess.laufen()


def aus(ordner=None, einzelstart=None, ansage=None, beenden=os.kill, warten=time.sleep,
        frist=AUS_FRIST):
    """Einstieg `python -m diktat2 aus`: laufenden Diktator bitten, sich zu beenden."""
    if plattform.ist_windows():
        ansage = ansage or ansage_modul.sprechen
        einzelstart = einzelstart or Einzelstart()
    else:
        from plattform.einzelstart import DateiEinzelstart
        ansage = ansage or ansage_modul.linux_sprechen
        einzelstart = einzelstart or DateiEinzelstart(pfade.laufzeit_ordner() / "einzelstart.sperre")
    ordner = laufzeit(ordner)
    if einzelstart.belegen():
        einzelstart.freigeben()
        ansage("Diktator läuft nicht.")
        return ERFOLG
    stopp_datei = ordner / STOPP_DATEI
    stopp_datei.touch()
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        warten(0.25)
        if einzelstart.belegen():           # der Besitzer ist weg
            einzelstart.freigeben()
            stopp_datei.unlink(missing_ok=True)
            return ERFOLG
    try:                                    # reagiert nicht: hart beenden
        pid = int((ordner / PID_DATEI).read_text(encoding="ascii").strip())
        beenden(pid, 15)
        logger.warning("Diktator reagierte nicht und wurde beendet")
    except (OSError, ValueError):
        logger.exception("Diktator ließ sich nicht beenden")
        ansage("Der Diktator ließ sich nicht beenden.")
        return FEHLER
    stopp_datei.unlink(missing_ok=True)
    return ERFOLG
