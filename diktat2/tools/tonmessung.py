"""Misst Start- und Endton am echten Ausgang (Monitor des Standard-Ausgabegeräts).

Nur lesend am System: Es spielt die Töne über denselben Weg wie der Diktator (WachStrom,
gleicher Player, gleiche Töne) und nimmt den Monitor des Standard-Ausgabegeräts auf,
nie das Mikrofon. Lautstärke und fremde Prozesse bleiben unberührt.

    python3 tools/tonmessung.py [Wiederholungen] [Ruhe in Sekunden]

Grenze der Methode: Der Monitor zeigt das Signal vor dem Gerät. Was erst danach
passiert (Bluetooth-Aufwachen, Gerätepuffer), sieht diese Messung nicht.
"""

import logging
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

logger = logging.getLogger("diktat2.tonmessung")
RATE = 48000
SCHWELLE_DB = -40.0     # Signalbeginn: 40 dB unter dem Spitzenwert
FENSTER = 0.001         # 1 ms für Aussetzer
ABLAGE = None           # Ordner für Rohaufnahmen (nur zur Fehlersuche)


def dbfs(wert):
    return 20 * math.log10(max(float(wert), 1e-9))


def auswerten(aufnahme, referenz, rate=RATE):
    """Kennwerte einer Aufnahme (int16 oder float, normiert auf ±1) gegen den Soll-Ton.

    Liefert ein Dict: spitze_db, rms_db, laenge_ms, soll_laenge_ms, anfang_fehlt_ms,
    aussetzer, thd_n_db, rauschen_db, onset_ms (Index des ersten Signals).
    """
    x = np.asarray(aufnahme, dtype=np.float64)
    r = np.asarray(referenz, dtype=np.float64)
    if x.size and np.max(np.abs(x)) > 1.5:
        x = x / 32768.0
    if r.size and np.max(np.abs(r)) > 1.5:
        r = r / 32768.0
    spitze = float(np.max(np.abs(x))) if x.size else 0.0
    soll_spitze = float(np.max(np.abs(r)))
    ergebnis = {"spitze_db": dbfs(spitze), "soll_spitze_db": dbfs(soll_spitze),
                "soll_laenge_ms": 1000 * r.size / rate}
    if spitze <= 1e-4:
        ergebnis.update(rms_db=-120.0, laenge_ms=0.0, anfang_fehlt_ms=ergebnis["soll_laenge_ms"],
                        aussetzer=0, thd_n_db=0.0, rauschen_db=-120.0, onset_ms=None,
                        ausklang_ms=0.0, endsprung=0.0, frequenz_hz=0.0,
                        stoerungen=0, stoerung_db=-120.0)
        return ergebnis
    schwelle = spitze * 10 ** (SCHWELLE_DB / 20)
    laut = np.flatnonzero(np.abs(x) >= schwelle)
    # Segmente: Lücken unter 5 ms gehören zum selben Ton. Der energiereichste Abschnitt ist
    # der Ton, alles andere oberhalb von -60 dBFS zählt als Störgeräusch (Klick, Nachklang).
    luecke = int(0.005 * rate)
    schnitte = np.flatnonzero(np.diff(laut) > luecke)
    starts = np.concatenate([[0], schnitte + 1])
    enden = np.concatenate([schnitte, [laut.size - 1]])
    segmente = [(int(laut[a]), int(laut[b])) for a, b in zip(starts, enden)]
    anfang, ende = max(segmente, key=lambda g: float(np.sum(x[g[0]:g[1] + 1] ** 2)))
    stoerungen = [g for g in segmente if (g[0], g[1]) != (anfang, ende)
                  and float(np.max(np.abs(x[g[0]:g[1] + 1]))) >= 10 ** (-60 / 20)]
    stoer_db = max((dbfs(np.max(np.abs(x[g[0]:g[1] + 1]))) for g in stoerungen), default=-120.0)
    aktiv = x[anfang:ende + 1]
    soll_aktiv = r[np.abs(r) >= soll_spitze * 10 ** (SCHWELLE_DB / 20)]
    laenge = 1000 * aktiv.size / rate
    soll_laenge = 1000 * soll_aktiv.size / rate
    vorher = x[max(0, anfang - int(0.2 * rate)):anfang]
    # Rauschen: Effektivwert vor dem Ton, sonst nach dem Ton.
    ruhe = vorher if vorher.size > 100 else x[ende + 1:ende + 1 + int(0.2 * rate)]
    rauschen = float(np.sqrt(np.mean(ruhe ** 2))) if ruhe.size else 0.0
    # Aussetzer: 1-ms-Fenster im Toninneren (ohne Einschwingen 20 ms und Ausklingen 60 ms),
    # die unter 50 % der Spitze des Toninneren fallen.
    vorn, hinten = int(0.020 * rate), int(0.060 * rate)
    kern = aktiv[vorn:-hinten] if aktiv.size > vorn + hinten + 100 else aktiv[:0]
    aussetzer = 0
    if kern.size:
        fenster = max(1, int(FENSTER * rate))
        ref_spitze = float(np.max(np.abs(kern)))
        for i in range(0, kern.size - fenster + 1, fenster):
            if float(np.max(np.abs(kern[i:i + fenster]))) < 0.5 * ref_spitze:
                aussetzer += 1
    # Klirrfaktor grob: Rest nach Abzug des besten Sinus (Frequenz aus der Aufnahme).
    thd = 0.0
    frequenz = 0.0
    if kern.size > 200:
        n = 1 << 16
        spektrum = np.abs(np.fft.rfft(kern * np.hanning(kern.size), n))
        grob = float(np.argmax(spektrum[1:]) + 1) * rate / n
        t = np.arange(kern.size) / rate

        def anpassen(f):
            basis = np.stack([np.sin(2 * np.pi * f * t), np.cos(2 * np.pi * f * t),
                              np.ones_like(t)], axis=1)
            koeff, *_ = np.linalg.lstsq(basis, kern, rcond=None)
            rest = kern - basis @ koeff
            return float(np.sum(rest ** 2)), basis[:, :2] @ koeff[:2], rest

        # Feinsuche der Frequenz (Goldener Schnitt), damit Frequenzfehler nicht als Klirren zählen.
        unten, oben = grob - 2.0, grob + 2.0
        for _ in range(40):
            m1, m2 = unten + 0.382 * (oben - unten), unten + 0.618 * (oben - unten)
            if anpassen(m1)[0] < anpassen(m2)[0]:
                oben = m2
            else:
                unten = m1
        frequenz = (unten + oben) / 2
        _, signal, rest = anpassen(frequenz)
        thd = dbfs(np.sqrt(np.mean(rest ** 2)) / max(np.sqrt(np.mean(signal ** 2)), 1e-9))
    # Ausklang: vom letzten Moment nahe der Spitze (-6 dB) bis zum letzten hörbaren Rest
    # (-60 dBFS); Endsprung: größter Schritt in den letzten 5 ms des Tons gegen die Spitze.
    ton_abs = np.abs(x[anfang:ende + 1 + int(0.2 * rate)])
    voll = np.flatnonzero(ton_abs >= spitze * 0.5)
    hoerbar = np.flatnonzero(ton_abs >= 10 ** (-60 / 20))
    ausklang = 1000 * max(0, int(hoerbar[-1]) - int(voll[-1])) / rate if voll.size else 0.0
    letzte = x[max(anfang, ende - int(0.005 * rate)):ende + 2]   # inklusive Sprung in die Stille
    endsprung = float(np.max(np.abs(np.diff(letzte)))) / spitze if letzte.size > 1 else 0.0
    ergebnis.update(
        ausklang_ms=ausklang, endsprung=endsprung, frequenz_hz=frequenz,
        rms_db=dbfs(np.sqrt(np.mean(aktiv ** 2))), laenge_ms=laenge,
        anfang_fehlt_ms=max(0.0, soll_laenge - laenge), aussetzer=aussetzer,
        thd_n_db=thd, rauschen_db=dbfs(rauschen), onset_ms=1000 * anfang / rate,
        stoerungen=len(stoerungen), stoerung_db=stoer_db)
    return ergebnis


class Monitor:
    """Nimmt den Monitor des Standard-Ausgabegeräts auf (parecord, roh, mono)."""

    def __init__(self, geraet):
        self.geraet = geraet
        self.daten = bytearray()
        self.beginn = None
        self._sperre = threading.Lock()
        self._prozess = None

    def starten(self):
        self._prozess = subprocess.Popen(
            ["parecord", f"--device={self.geraet}.monitor", "--raw", "--format=s16le",
             f"--rate={RATE}", "--channels=1", "--latency-msec=5"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        threading.Thread(target=self._lesen, daemon=True).start()
        for _ in range(100):
            if self.beginn is not None:
                return
            time.sleep(0.05)
        raise RuntimeError("Der Monitor liefert keine Daten.")

    def _lesen(self):
        try:
            while True:
                stueck = self._prozess.stdout.read(4096)
                if not stueck:
                    return
                with self._sperre:
                    if self.beginn is None:
                        self.beginn = time.monotonic() - len(stueck) / 2 / RATE
                    self.daten.extend(stueck)
        except (OSError, ValueError):
            logger.exception("Monitor-Lesen fehlgeschlagen")

    def ab(self, zeit, dauer):
        """Proben ab einem Zeitpunkt (monotonic) für `dauer` Sekunden, normiert."""
        erster = max(0, int((zeit - self.beginn) * RATE))
        with self._sperre:
            roh = bytes(self.daten[2 * erster:2 * (erster + int(dauer * RATE))])
        return np.frombuffer(roh[:len(roh) // 2 * 2], dtype="<i2").astype(np.float64) / 32768.0

    def beenden(self):
        if self._prozess is not None:
            self._prozess.terminate()
            try:
                self._prozess.wait(3)
            except subprocess.TimeoutExpired:
                self._prozess.kill()


def standard_ausgang():
    """Name des Standard-Ausgabegeräts oder None, wenn keiner da ist."""
    if not shutil.which("pactl") or not shutil.which("parecord"):
        return None
    try:
        name = subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True,
                              timeout=5, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        logger.exception("Standard-Ausgang nicht ermittelbar")
        return None
    return name or None


def tabelle(zeilen):
    kopf = (f"{'Ton':<6}{'Lage':<6}{'Spitze':>8}{'RMS':>8}{'Länge':>8}{'fehlt':>7}"
            f"{'Aussetz.':>9}{'THD+N':>8}{'Rausch.':>9}{'Verzug':>8}{'Stör.':>6}{'Ausklang':>9}{'Endspr.':>8}{'Hz':>8}")
    ausgabe = [kopf, "-" * len(kopf)]
    for (ton, lage), werte in zeilen.items():
        def m(schluessel):
            return float(np.mean([w[schluessel] for w in werte if w.get(schluessel) is not None]))
        ausgabe.append(
            f"{ton:<6}{lage:<6}{m('spitze_db'):>8.1f}{m('rms_db'):>8.1f}{m('laenge_ms'):>8.1f}"
            f"{m('anfang_fehlt_ms'):>7.1f}{sum(w['aussetzer'] for w in werte):>9d}"
            f"{m('thd_n_db'):>8.1f}{m('rauschen_db'):>9.1f}{m('verzug_ms'):>8.1f}"
            f"{sum(w['stoerungen'] for w in werte):>6d}{m('ausklang_ms'):>9.1f}"
            f"{m('endsprung'):>8.3f}{m('frequenz_hz'):>8.1f}")
    ausgabe.append("Pegel in dBFS, Länge/fehlt/Verzug in ms, Aussetzer und Störungen (Klicks außerhalb des Tons) als Summe über alle Läufe;\nAusklang in ms (-6 dB bis -60 dBFS), Endsprung als Anteil der Spitze in den letzten 5 ms.")
    return "\n".join(ausgabe)


def messen(wiederholungen=10, ruhe=5.0):
    from ton import klang, wiedergabe
    ziel = os.environ.get("TONMESSUNG_ZIEL") or None   # Gerät nur für die Töne (wie Einstellung)
    geraet = ziel or standard_ausgang()
    werkzeug = os.environ.get("TONMESSUNG_PLAYER") or wiedergabe.werkzeug_suchen()
    if geraet is None or werkzeug is None:
        print("NICHT GEMESSEN: kein Audio-Ausgang oder kein Aufnahme-/Wiedergabewerkzeug.")
        return 2
    klaenge = klang.Klaenge()
    sorten = (("START", klaenge.wav["start"], klang.werte_start(klaenge.lautstaerke)),
              ("ENDE", klaenge.wav["doppel"], klang.werte_fertig(klaenge.lautstaerke)))
    monitor = Monitor(geraet)
    # Gleicher Weg wie der Diktator, einschließlich der Option DIKTAT2_TON_AUSKLANG.
    strom = wiedergabe.WachStrom(werkzeug, melden=lambda text: print("Hinweis:", text),
                                 nachlauf=klang.ausklang_aktiv(), ziel=ziel,
                                 rauschen=os.environ.get("DIKTAT2_TON_RAUSCHEN") != "0")
    zeilen = {}
    try:
        monitor.starten()
        if not strom.starten():
            print("NICHT GEMESSEN: Wach-Strom nicht startbar.")
            return 2
        print(f"Ausgang: {geraet}; Player: {werkzeug}; Wiederholungen: {wiederholungen}; "
              f"Ruhe: {ruhe} s; Tonstufe {klaenge.lautstaerke}")
        for name, wav, referenz in sorten:
            for _ in range(wiederholungen):
                time.sleep(ruhe)
                for lage in ("kalt", "warm"):
                    zeit = time.monotonic()
                    strom.abspielen(wav)
                    time.sleep(0.9)
                    probe = monitor.ab(zeit - 0.2, 1.1)
                    if ABLAGE is not None:
                        np.save(ABLAGE / f"{name}_{lage}_{len(zeilen.get((name, lage), []))}.npy", probe)
                    werte = auswerten(probe, referenz)
                    onset = werte["onset_ms"]
                    werte["verzug_ms"] = None if onset is None else onset - 200
                    zeilen.setdefault((name, lage), []).append(werte)
        strom.warten()
        print(tabelle(zeilen))
        return 0
    except Exception:
        logger.exception("Tonmessung fehlgeschlagen")
        print("Messung fehlgeschlagen, Einzelheiten im Protokoll.")
        return 1
    finally:
        strom.beenden()
        monitor.beenden()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    import os
    if os.environ.get("TONMESSUNG_ABLAGE"):
        ABLAGE = Path(os.environ["TONMESSUNG_ABLAGE"])
    argumente = sys.argv[1:]
    sys.exit(messen(int(argumente[0]) if argumente else 10,
                    float(argumente[1]) if len(argumente) > 1 else 5.0))
