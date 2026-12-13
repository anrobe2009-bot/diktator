from tests import stille  # noqa: F401

import contextlib
import io
import logging
import math
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from kern import einstellungen
from ton import klang, lauf, wiedergabe
from tools import testlauf

SPEICHERGRENZE = 1024 * 1024
PROZESSGRENZE = 32


class AttrappenStdin:
    """Nimmt Bytes an; bricht mit BrokenPipeError ab, sobald der Prozess beendet ist."""

    def __init__(self, prozess):
        self.prozess = prozess
        self.daten = []
        self.bytezahl = 0
        self.frist = time.monotonic() + 3
        self.geschlossen = False

    def write(self, daten):
        if self.geschlossen or self.prozess.beendet.is_set():
            raise BrokenPipeError()
        if time.monotonic() >= self.frist:
            raise TimeoutError("Zeitgrenze der Ton-Attrappe")
        if self.bytezahl + len(daten) > SPEICHERGRENZE:
            raise MemoryError("Speichergrenze der Ton-Attrappe")
        self.daten.append(bytes(daten))
        self.bytezahl += len(daten)
        # Wie ein Audioausgang bremsen; terminate unterbricht das Warten sofort.
        self.prozess.beendet.wait(min(0.1, len(daten) / (klang.ABTASTRATE * 2)))
        return len(daten)

    def close(self):
        self.geschlossen = True


class AttrappenProzess:
    def __init__(self, befehl, gestartet):
        self.befehl = befehl
        self.beendet = threading.Event()
        self.stdin = AttrappenStdin(self)
        self.terminiert = False
        self.rueckgabe = 0
        gestartet.append(self)

    def terminate(self):
        self.terminiert = True
        self.beendet.set()

    def kill(self):
        self.beendet.set()

    def wait(self, frist=None):
        if self.stdin.geschlossen or self.terminiert:
            return self.rueckgabe
        if not self.beendet.wait(frist if frist is not None else 5):
            raise subprocess.TimeoutExpired(self.befehl, frist)
        return self.rueckgabe


class Fabrik:
    """Ersatz für subprocess.Popen: merkt sich alle Aufrufe, startet nichts Echtes."""

    def __init__(self, rueckgabe=0):
        self.prozesse = []
        self.rueckgabe = rueckgabe

    def __call__(self, befehl, **_):
        if len(self.prozesse) >= PROZESSGRENZE:
            raise OSError("Prozessgrenze der Ton-Attrappe")
        prozess = AttrappenProzess(befehl, self.prozesse)
        prozess.rueckgabe = self.rueckgabe
        return prozess


def suche_mit(*namen):
    return lambda name: f"/usr/bin/{name}" if name in namen else None


def lauf_mit(zeilen, fabrik=None, suche=None, umgebung=None):
    fabrik = fabrik if fabrik is not None else Fabrik()
    fehler = io.StringIO()
    with contextlib.redirect_stderr(fehler):
        code = lauf.haupt(io.StringIO(zeilen), fabrik, suche or suche_mit("pw-play", "paplay"),
                          umgebung=umgebung if umgebung is not None else {}, signale=False)
    return code, fabrik, fehler.getvalue()


def lesen(wav):
    with wave.open(io.BytesIO(wav), "rb") as datei:
        return (datei.getframerate(), datei.getnchannels(), datei.getsampwidth(),
                datei.getnframes(), datei.readframes(datei.getnframes()))


def werte(rohdaten):
    return [int.from_bytes(rohdaten[i:i + 2], "little", signed=True)
            for i in range(0, len(rohdaten), 2)]


def klangstrecken(proben, schwelle=300, block=48):
    """(laut, Sekunden) der Klänge und Lücken, nach Spitzenwert je 1-ms-Block."""
    strecken = []
    for beginn in range(0, len(proben), block):
        laut = max(map(abs, proben[beginn:beginn + block])) > schwelle
        dauer = len(proben[beginn:beginn + block]) / klang.ABTASTRATE
        if strecken and strecken[-1][0] == laut:
            strecken[-1] = (laut, strecken[-1][1] + dauer)
        else:
            strecken.append((laut, dauer))
    return strecken


@contextlib.contextmanager
def ohne_klangdateien():
    """Die Klangdateien fehlen: Start und Fertig fallen auf die Synthese zurück (still im Log)."""
    fehlt = Path(tempfile.gettempdir()) / "diktat2_test_ohne_klaenge"
    with patch.object(klang, "KLANG_ORDNER", fehlt), patch.object(klang.logger, "disabled", True):
        yield


def datei_proben(name):
    with wave.open(str(klang.KLANG_ORDNER / name), "rb") as datei:
        anzahl = datei.getnframes()
        return list(struct.unpack(f"<{anzahl}h", datei.readframes(anzahl)))


def a_bewertung_db(hz):
    """A-Bewertung nach IEC 61672 in dB."""
    f2 = hz * hz
    r = (12194 ** 2 * f2 * f2) / ((f2 + 20.6 ** 2) * math.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2))
                                  * (f2 + 12194 ** 2))
    return 20 * math.log10(r) + 2.0


class StartEndtonGleichTest(unittest.TestCase):
    """Startton und Endton nach denselben Messkriterien (Auftrag nach 6546)."""

    def paare(self):
        return ((klang.werte_start, klang.START_HZ, klang.START_DAUER),
                (klang.werte_fertig, klang.FERTIG_HZ, klang.FERTIG_DAUER))

    def test_gleiche_laenge_spitze_und_rampen(self):
        start, ende = klang.werte_start(), klang.werte_fertig()
        self.assertGreaterEqual(klang.START_DAUER, 0.2)
        self.assertEqual(len(start), len(ende))
        self.assertEqual(max(map(abs, start)), max(map(abs, ende)))
        rampe = round(klang.EINSCHWINGEN * klang.ABTASTRATE)
        for funktion, hz, _ in self.paare():
            proben = funktion()
            self.assertEqual((proben[0], proben[-1]), (0, 0))
            self.assertLessEqual(max(map(abs, proben)), 0.4 * 32767)
            # Einschwingen: erste Rampe wächst monoton in der Hüllkurve (Spitzen je 1 ms).
            spitzen = [max(map(abs, proben[i:i + 48])) for i in range(0, rampe, 48)]
            self.assertEqual(spitzen, sorted(spitzen))

    def test_startton_ist_hoeher_und_nach_lautheit_nicht_leiser(self):
        self.assertGreater(klang.START_HZ, klang.FERTIG_HZ)
        self.assertLess(klang.START_HZ, 1047.0 + 1)  # nicht in den schlecht hörbaren Bereich
        start = sum(p * p for p in klang.werte_start()) / len(klang.werte_start())
        ende = sum(p * p for p in klang.werte_fertig()) / len(klang.werte_fertig())
        db_start = 10 * math.log10(start) + a_bewertung_db(klang.START_HZ)
        db_ende = 10 * math.log10(ende) + a_bewertung_db(klang.FERTIG_HZ)
        self.assertGreaterEqual(db_start, db_ende)

    def test_gleiche_lautheitsbeziehung_in_allen_stufen(self):
        for stufe, laut in einstellungen.TONSTUFEN.items():
            with self.subTest(stufe=stufe):
                start, ende = klang.werte_start(laut), klang.werte_fertig(laut)
                db_s = 10 * math.log10(sum(p * p for p in start) / len(start)) \
                    + a_bewertung_db(klang.START_HZ)
                db_e = 10 * math.log10(sum(p * p for p in ende) / len(ende)) \
                    + a_bewertung_db(klang.FERTIG_HZ)
                self.assertGreaterEqual(db_s, db_e)
                self.assertEqual(max(map(abs, start)), max(map(abs, ende)))

    def test_start_sperrdauer_folgt_der_tonlaenge(self):
        self.assertAlmostEqual(klang.start_sperrdauer(), 0.2 + klang.START_RESERVE, places=6)


class ZuordnungTest(unittest.TestCase):
    def setUp(self):
        self.klaenge = klang.Klaenge()

    def test_zeilen_zu_toenen(self):
        self.assertEqual(self.klaenge.fuer("START"), (True, self.klaenge.wav["start"]))
        self.assertEqual(self.klaenge.fuer("STOPP"), (True, self.klaenge.wav["doppel"]))
        self.assertEqual(self.klaenge.fuer("FERTIG"), (True, self.klaenge.wav["doppel"]))
        self.assertEqual(self.klaenge.fuer("FEHLER"), (True, self.klaenge.wav["fehler"]))

    def test_umschalten_ist_still(self):
        self.assertEqual(self.klaenge.fuer("UMSCHALTEN"), (True, None))

    def test_unbekannte_zeile(self):
        self.assertEqual(self.klaenge.fuer("HALLO"), (False, None))
        self.assertEqual(self.klaenge.fuer("start"), (False, None))

    def test_reihenfolge_beim_abspielen(self):
        gespielt = []

        class Spur:
            def abspielen(self, wav, startzeit=None):
                gespielt.append(wav)

        lauf.laufen(["START\n", "UMSCHALTEN\n", "quatsch\n", "\n", "STOPP\n", "FEHLER\n"],
                    self.klaenge, Spur(), time.monotonic)
        w = self.klaenge.wav
        self.assertEqual(gespielt, [w["start"], w["doppel"], w["fehler"]])

    def test_startzeit_wird_an_den_schreibfaden_weitergegeben(self):
        gesehen = []

        class Spur:
            def abspielen(self, wav, startzeit=None):
                gesehen.append(startzeit)

        lauf.laufen(["START\t100.000000000\n", "START\n"], self.klaenge,
                    Spur(), lambda: 100.012)
        self.assertEqual(gesehen, [100.0, 100.012])

    def test_ungueltige_startzeit_spielt_keinen_ton(self):
        class Spur:
            def abspielen(self, *argumente, **parameter):
                raise AssertionError("Ungültiger Zeitpunkt darf keinen Ton auslösen")

        with self.assertLogs(lauf.logger, "WARNING"):
            lauf.laufen(["START\tnan", "START\tinf", "START\t-1", "START\t101"],
                        self.klaenge, Spur(), lambda: 100.0)


class WavTest(unittest.TestCase):
    def test_format_laenge_und_leiser_pegel(self):
        for name, wav in klang.Klaenge().wav.items():
            rate, kanaele, breite, frames, roh = lesen(wav)
            self.assertEqual((rate, kanaele, breite), (48000, 1, 2))
            if name in {"start", "doppel"}:
                dauer = klang.START_DAUER if name == "start" else klang.FERTIG_DAUER
                self.assertAlmostEqual(frames / rate, dauer, delta=1 / rate)
            proben = werte(roh)
            sollspitze = klang.STANDARD_LAUTSTAERKE * 32767
            self.assertGreater(max(map(abs, proben)), 0.9 * sollspitze)
            self.assertLessEqual(max(map(abs, proben)), sollspitze)

    def test_halber_bisheriger_pegel(self):
        for funktion in (klang.werte_start, klang.werte_fertig, klang.werte_fehler):
            vorher, nachher = funktion(0.4), funktion(0.2)
            self.assertEqual(len(vorher), len(nachher))
            self.assertTrue(all(abs(neu - alt / 2) <= 1 for alt, neu in zip(vorher, nachher)))

    def test_kurze_toene_ohne_stillen_vorlauf_und_mit_weichen_kanten(self):
        for funktion in (klang.werte_start, klang.werte_fertig):
            proben = funktion()
            self.assertEqual(proben[0], 0)
            self.assertEqual(proben[-1], 0)
            self.assertTrue(any(proben[:48]))  # Klang beginnt in der ersten Millisekunde.
            kante = round(klang.ABTASTRATE * 0.005)
            spitze = max(map(abs, proben))
            for rand in (proben[:kante], proben[-kante:]):
                self.assertLess(max(abs(b - a) for a, b in zip(rand, rand[1:])), 0.05 * spitze)

    def test_tonhoehen_unterscheidbar(self):
        def frequenz(proben):
            return sum(a < 0 <= b for a, b in zip(proben, proben[1:])) * klang.ABTASTRATE / len(proben)
        self.assertAlmostEqual(frequenz(klang.werte_start()), klang.START_HZ, delta=15)
        self.assertAlmostEqual(frequenz(klang.werte_fertig()), klang.FERTIG_HZ, delta=15)
        self.assertLess(klang.FERTIG_HZ, klang.START_HZ)

    def test_sperrdauer_folgt_tonlaenge_und_reserve_ist_begrenzt(self):
        for dauer in (0.040, 0.080, 0.120):
            for reserve in (0.0, 0.020, 0.100):
                with patch.object(klang, "START_DAUER", dauer), patch.object(klang, "START_RESERVE", reserve):
                    self.assertAlmostEqual(klang.start_sperrdauer(), dauer + min(reserve, 0.030))
        self.assertEqual(klang.START_RESERVE, 0.0)

    def test_kurze_toene_laden_keine_alten_langen_dateien(self):
        with patch.object(klang, "datei_werte", side_effect=AssertionError("Kein Dateizugriff")):
            self.assertEqual(len(klang.werte_start()), round(klang.START_DAUER * klang.ABTASTRATE))
            self.assertEqual(len(klang.werte_fertig()), round(klang.FERTIG_DAUER * klang.ABTASTRATE))

    def test_referenzfrequenz_spektral_und_reiner_sinus(self):
        proben = klang.werte_start()

        def energie(hz):
            faktor = 2 * math.cos(2 * math.pi * hz / klang.ABTASTRATE)
            a = b = 0.0
            for probe in proben:
                a, b = probe + faktor * a - b, a
            return a * a + b * b - faktor * a * b

        dominant = max(range(300, 1301), key=energie)
        self.assertAlmostEqual(dominant, 988, delta=15)
        self.assertEqual(klang.START_DAUER, 0.200)
        for funktion, hz in ((klang.werte_start, klang.START_HZ), (klang.werte_fertig, klang.FERTIG_HZ)):
            proben = funktion()
            rand = round(klang.EINSCHWINGEN * klang.ABTASTRATE)
            for i in range(rand, len(proben) - rand):
                erwartet = int(32767 * klang.STANDARD_LAUTSTAERKE
                               * math.sin(2 * math.pi * hz * i / klang.ABTASTRATE))
                self.assertEqual(proben[i], erwartet)

    def test_feste_sprunggrenze_pegelgrenze_und_schnittzeit(self):
        for funktion in (klang.werte_start, klang.werte_fertig):
            for laut in (0.2, 0.4, 0.8, 1.0):
                proben = funktion(laut)
                self.assertLessEqual(max(map(abs, proben)), 0.4 * 32767)
                # Feste Grenze: 6 Prozent Vollaussteuerung, auch im Toninneren.
                self.assertLessEqual(max(abs(b-a) for a,b in zip(proben, proben[1:])), 1966)
                self.assertEqual((proben[0], proben[-1]), (0, 0))
        with patch.object(klang, "START_DAUER", 0.12345):
            self.assertEqual(klang.start_sperrdauer(), len(klang.werte_start()) / klang.ABTASTRATE)

    def test_lautstaerke_variable_und_ungueltige_werte(self):
        for wert in ("0.2", "0,2", "0.9"):
            with patch.dict(os.environ, {"DIKTAT2_TON_LAUTSTAERKE": wert}):
                self.assertEqual(klang.lautstaerke_lesen(), float(wert.replace(",", ".")))
        for wert in ("laut", "0", "0.05", "1.5", "-1", "nan"):
            with patch.dict(os.environ, {"DIKTAT2_TON_LAUTSTAERKE": wert}):
                with self.assertLogs(klang.logger, "WARNING"):
                    self.assertEqual(klang.lautstaerke_lesen(), klang.STANDARD_LAUTSTAERKE)

    def test_wach_kopf(self):
        kopf = klang.wav_kopf(1000)
        self.assertEqual(len(kopf), 44)
        self.assertEqual(kopf[:4], b"RIFF")
        self.assertEqual(kopf[8:12], b"WAVE")

    def test_ungueltige_erzeugte_proben_werden_vor_wiedergabe_abgewiesen(self):
        for proben in ([], [0, 14000, 0], [0, 3000, 0], [12, 0], [0, -12]):
            with self.subTest(proben=proben), patch.object(klang, "werte_start", return_value=proben):
                with self.assertLogs(klang.logger, "ERROR"), self.assertRaises(ValueError):
                    klang.Klaenge()


class TonstufenTest(unittest.TestCase):
    """Tonlautstärke: Stufen leise, mittel, laut; Wechsel wirkt ohne Neustart."""

    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.pfad = Path(ordner.name) / "einstellungen.json"
        umgebung = patch.dict(os.environ)
        umgebung.start()
        self.addCleanup(umgebung.stop)
        os.environ.pop("DIKTAT2_TON_LAUTSTAERKE", None)

    def stufe_setzen(self, name):
        einstellungen.lautstaerke_speichern(einstellungen.TONSTUFEN[name], self.pfad)

    @staticmethod
    def spitze(wav):
        return max(map(abs, werte(lesen(wav)[4])))

    def pegel_ist(self, wav, laut):
        spitze = self.spitze(wav)
        self.assertGreater(spitze, 0.95 * laut * 32767)
        self.assertLessEqual(spitze, laut * 32767)

    def test_standard_ist_laut_und_deutlich_lauter_als_der_alte_standard(self):
        self.assertEqual(klang.STANDARD_LAUTSTAERKE, einstellungen.TONSTUFEN["laut"])
        klaenge = klang.Klaenge(self.pfad)  # Datei fehlt: Standard
        self.assertEqual(klaenge.lautstaerke, einstellungen.TONSTUFEN["laut"])
        alt = max(map(abs, klang.werte_start(0.1)))
        self.assertGreaterEqual(self.spitze(klaenge.wav["start"]), 3.9 * alt)

    def test_stufen_ergeben_unterschiedliche_pegel_im_gleichen_verhaeltnis(self):
        spitzen = {}
        for name in einstellungen.TONSTUFEN:
            self.stufe_setzen(name)
            klaenge = klang.Klaenge(self.pfad)
            spitzen[name] = {art: self.spitze(wav) for art, wav in klaenge.wav.items()}
        self.assertLess(spitzen["leise"]["start"], spitzen["mittel"]["start"])
        self.assertLess(spitzen["mittel"]["start"], spitzen["laut"]["start"])
        for name, werte_ in spitzen.items():
            soll = einstellungen.TONSTUFEN[name] * 32767
            for art, spitze in werte_.items():
                self.assertGreater(spitze, 0.9 * soll, (name, art))
                self.assertLessEqual(spitze, soll, (name, art))
                self.assertLessEqual(spitze, 0.4 * 32767)
            # Start-, Ende- und Fehlerton bleiben zueinander im gleichen Verhältnis.
            self.assertEqual(len({round(s / spitzen[name]["start"], 2) for s in werte_.values()}), 1)

    def test_wechsel_wirkt_sofort_ohne_neustart(self):
        self.stufe_setzen("leise")
        klaenge = klang.Klaenge(self.pfad)
        leise = klaenge.fuer("START")[1]
        self.pegel_ist(leise, 0.1)
        self.stufe_setzen("laut")
        laut = klaenge.fuer("START")[1]
        self.pegel_ist(laut, 0.4)
        self.assertEqual(klaenge.fuer("FEHLER")[1], klaenge.wav["fehler"])
        self.assertEqual(self.spitze(klaenge.fuer("STOPP")[1]), self.spitze(laut))
        self.stufe_setzen("mittel")
        self.pegel_ist(klaenge.fuer("FERTIG")[1], 0.25)
        self.assertEqual(klaenge.lautstaerke, einstellungen.TONSTUFEN["mittel"])

    def test_unbekannte_zeile_und_stille_pruefen_die_datei_nicht(self):
        klaenge = klang.Klaenge(self.pfad)
        with patch.object(klang.Klaenge, "_nachladen", side_effect=AssertionError):
            self.assertEqual(klaenge.fuer("HALLO"), (False, None))

    def test_feste_umgebungslautstaerke_bleibt_bei_dateiaenderung(self):
        os.environ["DIKTAT2_TON_LAUTSTAERKE"] = "0.2"
        self.stufe_setzen("leise")
        klaenge = klang.Klaenge(self.pfad)
        self.stufe_setzen("laut")
        self.pegel_ist(klaenge.fuer("START")[1], 0.2)

    def test_nachladen_bleibt_bei_gleicher_lautstaerke_ohne_neuen_satz(self):
        self.stufe_setzen("mittel")
        klaenge = klang.Klaenge(self.pfad)
        vorher = klaenge.wav
        einstellungen.speichern(einstellungen.Einstellungen(
            "openai", "small", "gpt-transcribe", "normal", einstellungen.TONSTUFEN["mittel"]),
            self.pfad)
        self.assertIs(klaenge.fuer("START")[1], vorher["start"])

    def test_alle_stufen_bestehen_die_pegel_und_sprungpruefung(self):
        for name, laut in einstellungen.TONSTUFEN.items():
            with self.subTest(stufe=name):
                for art, erzeuger in (("start", klang.werte_start),
                                      ("doppel", klang.werte_fertig),
                                      ("fehler", klang.werte_fehler)):
                    klang.proben_pruefen(art, erzeuger(laut))


class SauberkeitTest(unittest.TestCase):
    """Messung der fertigen WAV-Töne: kein Clipping, weiche Kanten, reiner Sinus."""

    def setUp(self):
        umgebung = patch.dict(os.environ)
        umgebung.start()
        self.addCleanup(umgebung.stop)
        os.environ.pop("DIKTAT2_TON_LAUTSTAERKE", None)

    @staticmethod
    def zerlegen(proben, hz):
        """Kleinste-Quadrate-Anpassung eines Sinus bekannter Frequenz: (Amplitude, Restfehler-RMS)."""
        w = 2 * math.pi * hz / klang.ABTASTRATE
        ss = sc = cc = sy = cy = 0.0
        for i, y in enumerate(proben):
            s_, c_ = math.sin(w * i), math.cos(w * i)
            ss += s_ * s_; sc += s_ * c_; cc += c_ * c_; sy += s_ * y; cy += c_ * y
        det = ss * cc - sc * sc
        a, b = (sy * cc - cy * sc) / det, (cy * ss - sy * sc) / det
        rest = [y - a * math.sin(w * i) - b * math.cos(w * i) for i, y in enumerate(proben)]
        return math.hypot(a, b), math.sqrt(sum(r * r for r in rest) / len(rest))

    def messen(self, name, hz, laut):
        wav = klang.erzeugen(laut)[name]
        rate, kanaele, breite, frames, roh = lesen(wav)
        self.assertEqual((rate, kanaele, breite), (48000, 1, 2))
        proben = werte(roh)
        spitze = max(map(abs, proben))
        rand = round(klang.ABTASTRATE * klang.EINSCHWINGEN)
        # Kein Clipping: weit unter Vollaussteuerung, keine abgeflachten Spitzen.
        self.assertLessEqual(spitze, 0.4 * 32767)
        self.assertNotIn(32767, proben)
        self.assertNotIn(-32768, proben)
        lauf_, laengster = 0, 0
        for p in proben:  # Abgeflachte Spitzen wären lange Läufe nahe dem Höchstwert.
            lauf_ = lauf_ + 1 if abs(p) >= 0.99 * spitze else 0
            laengster = max(laengster, lauf_)
        self.assertLessEqual(laengster, 3)
        # Keine Sprünge: am Anfang und Ende genau 0, kleinster Schritt im Rahmen.
        self.assertEqual((proben[0], proben[-1]), (0, 0))
        self.assertLessEqual(max(abs(b - a) for a, b in zip(proben, proben[1:])), 1966)
        # Rampen: erste und letzte Millisekunde fast still, bei halber Rampe höchstens Viertel.
        ms = round(klang.ABTASTRATE * 0.001)
        for seite in (proben[:ms], proben[-ms:]):
            self.assertLess(max(map(abs, seite)), 0.05 * spitze)
        for seite in (proben[:rand // 3], proben[-(rand // 3):]):
            self.assertLess(max(map(abs, seite)), 0.3 * spitze)
        # Innen volle Amplitude und reiner Sinus (Restfehler nur Rundung auf 16 Bit).
        innen = proben[rand:-rand]
        amplitude, restfehler = self.zerlegen(innen, hz)
        self.assertGreater(amplitude, 0.99 * laut * 32767 * 0.999)
        self.assertLess(restfehler, 1.0)
        return proben

    def test_start_und_endton_sind_sauber_in_allen_stufen(self):
        for stufe, laut in einstellungen.TONSTUFEN.items():
            for name, hz in (("start", klang.START_HZ), ("doppel", klang.FERTIG_HZ)):
                with self.subTest(stufe=stufe, ton=name):
                    self.messen(name, hz, laut)

    def test_endton_ist_einzeln_tiefer_als_der_start_und_lang_genug(self):
        self.assertLess(klang.FERTIG_HZ, klang.START_HZ)
        self.assertGreater(klang.FERTIG_HZ, 0.5 * klang.START_HZ)  # etwas tiefer, nicht eine Oktave
        self.assertGreaterEqual(klang.FERTIG_DAUER, 0.15)
        proben = werte(lesen(klang.erzeugen(klang.STANDARD_LAUTSTAERKE)["doppel"])[4])
        strecken = klangstrecken(proben, schwelle=300)
        self.assertEqual(len([s for s in strecken if s[0]]), 1)  # ein einzelner Ton
        self.assertGreater(len(proben) / klang.ABTASTRATE, 0.15)

    def test_endton_folgt_der_tonlautstaerke_und_ist_lauter_als_vorher(self):
        spitzen = [max(map(abs, werte(lesen(klang.erzeugen(laut)["doppel"])[4])))
                   for laut in einstellungen.TONSTUFEN.values()]
        self.assertEqual(spitzen, sorted(set(spitzen)))
        alt = max(map(abs, klang.sinus(523.0, 0.080, 0.1)))  # leise Stufe vor Auftrag 6539
        self.assertGreaterEqual(spitzen[-1], 3.9 * alt)

    def test_fehlerton_hat_stille_am_ende(self):
        proben = werte(lesen(klang.erzeugen(klang.STANDARD_LAUTSTAERKE)["fehler"])[4])
        nachlauf = round(klang.ABTASTRATE * klang.NACHLAUF)
        self.assertTrue(all(p == 0 for p in proben[-nachlauf:]))


class WiedergabeTest(unittest.TestCase):
    def test_teil_schreiben_ohne_luecken_auffuellen_oder_pause_im_ton(self):
        for werkzeug in ("pw-play", "paplay"):
            with self.subTest(werkzeug=werkzeug):
                fabrik = Fabrik()
                strom = wiedergabe.WachStrom(werkzeug, fabrik, wach=False)
                prozess = fabrik([werkzeug])
                # Ungerade Tonlängen: weder Block-Auffüllung noch Byteverlust erlauben.
                toene = [klang.wav_aus([0, 12, -12] * 177), klang.Klaenge().wav["start"]]
                roh = [lesen(wav)[4] for wav in toene]
                erwartet = klang.wav_kopf(wiedergabe.WACH_LAENGE) + b"".join(roh)
                gesehen, pausen = bytearray(), []

                class TeilPipe:
                    geschlossen = False

                    def write(self, daten):
                        anzahl = min(31, len(daten))  # Auch mitten in einem 16-Bit-Sample.
                        gesehen.extend(daten[:anzahl])
                        if len(gesehen) >= len(erwartet):
                            strom._halt.set()
                        return anzahl

                    def close(self):
                        self.geschlossen = True

                prozess.stdin = TeilPipe()
                for wav in toene:
                    self.assertTrue(strom.abspielen(wav))
                with patch.object(strom._halt, "wait", side_effect=lambda _: pausen.append(len(gesehen))):
                    strom._lauf(prozess)
                self.assertEqual(bytes(gesehen), erwartet)
                self.assertEqual(pausen, [44 + len(roh[0]), len(erwartet)])
                self.assertFalse(strom.fehlgeschlagen)

    def test_schreiben_ohne_fortschritt_meldet_fehler(self):
        for rueckgabe in (0, None, -1, 100):
            with self.subTest(rueckgabe=rueckgabe):
                class Pipe:
                    def write(self, daten):
                        return rueckgabe
                with self.assertRaises(OSError):
                    wiedergabe.vollstaendig_schreiben(Pipe(), b"123")

    def test_abtastrate_format_und_unvollstaendige_samples(self):
        strom = wiedergabe.WachStrom("pw-play", Fabrik())
        self.addCleanup(strom.beenden)
        for rate, kanaele, breite in ((24000, 1, 2), (48000, 2, 2), (48000, 1, 1)):
            with self.subTest(format=(rate, kanaele, breite)):
                puffer = io.BytesIO()
                with wave.open(puffer, "wb") as datei:
                    datei.setparams((kanaele, breite, rate, 0, "NONE", ""))
                    datei.writeframes(bytes(100))
                with self.assertLogs(wiedergabe.logger, "ERROR"):
                    self.assertFalse(strom.abspielen(puffer.getvalue()))
        strom = wiedergabe.WachStrom("pw-play", Fabrik())
        with self.assertLogs(wiedergabe.logger, "ERROR"):
            self.assertFalse(strom.abspielen(klang.wav_kopf(1000) + bytes(10)))

    def test_werkzeugwahl(self):
        self.assertEqual(wiedergabe.werkzeug_suchen(suche_mit("pw-play", "paplay")), "pw-play")
        self.assertEqual(wiedergabe.werkzeug_suchen(suche_mit("paplay")), "paplay")
        self.assertIsNone(wiedergabe.werkzeug_suchen(suche_mit()))

    def test_mehrere_toene_nutzen_denselben_laufenden_player(self):
        fabrik = Fabrik()
        strom = wiedergabe.WachStrom("pw-play", fabrik)
        self.addCleanup(strom.beenden)
        self.assertTrue(strom.starten())
        klaenge = klang.Klaenge()
        for name in ("start", "doppel", "start"):
            self.assertTrue(strom.abspielen(klaenge.wav[name]))
        strom.warten()
        self.assertEqual(len(fabrik.prozesse), 1)
        daten = b"".join(fabrik.prozesse[0].stdin.daten)[44:]
        erwartet = b"".join(lesen(klaenge.wav[name])[4] for name in ("start", "doppel", "start"))
        self.assertIn(erwartet, daten)
        self.assertFalse(strom.fehlgeschlagen)

    def test_verzoegerung_mit_fester_uhr_am_ersten_tonblock(self):
        fabrik = Fabrik()
        strom = wiedergabe.WachStrom("pw-play", fabrik, uhr=lambda: 100.012)
        self.addCleanup(strom.beenden)
        self.assertTrue(strom.starten())
        with self.assertLogs(wiedergabe.logger, "INFO") as protokoll:
            strom.abspielen(klang.Klaenge().wav["start"], startzeit=100.0)
            strom.warten()
        messungen = [z for z in protokoll.output if "Ton nach" in z]
        self.assertEqual(len(messungen), 1)
        self.assertIn("Ton nach 12.0 ms", messungen[0])
        self.assertIn("Hardwarelatenz ungemessen", messungen[0])

    def test_abgerissener_strom_meldet_einmal_und_startet_keinen_player_je_ton(self):
        fabrik, meldungen = Fabrik(), []
        strom = wiedergabe.WachStrom("pw-play", fabrik, meldungen.append)
        self.addCleanup(strom.beenden)
        self.assertTrue(strom.starten())
        fabrik.prozesse[0].beendet.set()
        strom.abspielen(klang.Klaenge().wav["start"])
        strom.warten()
        self.assertTrue(strom.fehlgeschlagen)
        self.assertEqual(len(meldungen), 1)
        self.assertEqual(len(fabrik.prozesse), 1)


class WachStromTest(unittest.TestCase):
    def test_ausgangspuffer_ist_20_ms(self):
        self.assertEqual(wiedergabe.AUSGANGSPUFFER, 0.020)
        self.assertEqual(wiedergabe.befehl_fuer("pw-play", False)[2], "20ms")
        self.assertEqual(wiedergabe.befehl_fuer("paplay", False)[1], "--latency-msec=20")

    def test_rauschen_statt_digitaler_stille_ist_unhoerbar_und_ohne_clipping(self):
        fabrik = Fabrik()
        strom = wiedergabe.WachStrom("pw-play", fabrik, rauschen=True)
        self.addCleanup(strom.beenden)
        self.assertTrue(strom.starten())
        try:
            time.sleep(0.35)
        finally:
            strom.beenden()
        bloecke = fabrik.prozesse[0].stdin.daten[1:]
        self.assertGreater(len(bloecke), 3)
        proben = [p for block in bloecke for p in werte(block)]
        self.assertLessEqual(max(map(abs, proben)), 1)       # etwa -90 dBFS
        self.assertTrue(any(proben))                          # nicht digital still
        self.assertTrue(all(len(block) == len(wiedergabe.STILLE_BLOCK) for block in bloecke))

    def test_rauschen_ist_in_haupt_standard_und_abschaltbar(self):
        ton = lesen(klang.Klaenge().wav["start"])[4]
        _, fabrik, _ = lauf_mit("START\n")
        rest = b"".join(fabrik.prozesse[0].stdin.daten)[44:].replace(ton, b"")
        self.assertGreater(len(rest), 960)
        self.assertTrue(any(werte(rest)))
        _, fabrik, _ = lauf_mit("START\n", umgebung={"DIKTAT2_TON_RAUSCHEN": "0"})
        rest = b"".join(fabrik.prozesse[0].stdin.daten)[44:].replace(ton, b"")
        self.assertGreater(len(rest), 960)
        self.assertEqual(rest, bytes(len(rest)))

    def test_toene_bleiben_mit_rauschen_unveraendert(self):
        fabrik = Fabrik()
        strom = wiedergabe.WachStrom("pw-play", fabrik, rauschen=True)
        self.addCleanup(strom.beenden)
        self.assertTrue(strom.starten())
        wav = klang.Klaenge().wav["start"]
        self.assertTrue(strom.abspielen(wav))
        strom.warten()
        self.assertIn(lesen(wav)[4], b"".join(fabrik.prozesse[0].stdin.daten))

    def test_verspaeteter_schreibfaden_wird_protokolliert_und_begrenzt(self):
        strom = wiedergabe.WachStrom("pw-play", Fabrik())
        jetzt = time.monotonic()
        with self.assertLogs(wiedergabe.logger, "WARNING") as protokoll:
            for _ in range(wiedergabe.SPAET_MELDUNGEN + 5):
                strom._verspaetung_pruefen(jetzt - 1.0)
        self.assertEqual(len(protokoll.output), wiedergabe.SPAET_MELDUNGEN)
        self.assertIn("zu spät", protokoll.output[0])
        with self.assertNoLogs(wiedergabe.logger, "WARNING"):
            strom._verspaetet = 0
            strom._verspaetung_pruefen(time.monotonic() + wiedergabe.AUSGANGSPUFFER)


    def test_attrappe_begrenzt_gesammelte_bytes(self):
        prozess = Fabrik()(["pw-play", "-"])
        try:
            self.assertEqual(prozess.stdin.write(bytes(SPEICHERGRENZE)), SPEICHERGRENZE)
            with self.assertRaisesRegex(MemoryError, "Speichergrenze"):
                prozess.stdin.write(b"x")
            self.assertEqual(prozess.stdin.bytezahl, SPEICHERGRENZE)
            self.assertEqual(sum(map(len, prozess.stdin.daten)), SPEICHERGRENZE)
        finally:
            prozess.terminate()

    def test_stille_wird_geschrieben_und_beim_ende_beendet(self):
        fabrik = Fabrik()
        strom = wiedergabe.WachStrom("pw-play", fabrik)
        self.addCleanup(strom.beenden)
        self.assertTrue(strom.starten())
        prozess = fabrik.prozesse[0]
        try:
            time.sleep(0.35)
        finally:
            strom.beenden()
        self.assertTrue(prozess.terminiert)
        self.assertGreater(len(prozess.stdin.daten), 3)
        self.assertEqual(prozess.stdin.daten[0], klang.wav_kopf(wiedergabe.WACH_LAENGE))
        self.assertTrue(all(block == bytes(len(block)) for block in prozess.stdin.daten[1:]))
        self.assertFalse(strom._faden.is_alive())

    def test_start_scheitert_ruhig(self):
        meldungen = []

        def kaputt(befehl, **_):
            raise OSError("kein Ausgang")

        strom = wiedergabe.WachStrom("paplay", kaputt, meldungen.append)
        with self.assertLogs("diktat2.ton.wiedergabe", level="ERROR"):
            self.assertFalse(strom.starten())
        self.assertEqual(len(meldungen), 1)
        strom.beenden()


class AusklangTest(unittest.TestCase):
    """OPTION (Standard AUS): längeres Ausklingen und Nachlauf-Stille (Aufträge 6552/6553).

    Der abgenommene Standardklang bleibt unberührt; siehe StandardKlangTest.
    """

    def setUp(self):
        umgebung = patch.dict(os.environ, {"DIKTAT2_TON_AUSKLANG": "1"})
        umgebung.start()
        self.addCleanup(umgebung.stop)

    def test_ausblendung_ist_lang_glatt_und_laenger_als_das_einschwingen(self):
        self.assertGreaterEqual(klang.AUSKLINGEN, 0.030)
        self.assertLessEqual(klang.AUSKLINGEN, 0.060)
        self.assertGreater(klang.AUSKLINGEN, klang.EINSCHWINGEN)
        aus = round(klang.AUSKLINGEN * klang.ABTASTRATE)
        for funktion in (klang.werte_start, klang.werte_fertig):
            proben = funktion()
            self.assertEqual(len(proben), round(klang.START_DAUER * klang.ABTASTRATE))
            self.assertEqual(proben[-1], 0)
            # Hann-Mitte: bei halber Ausblendung etwa halbe Hüllkurve (Spitzen je 2 ms).
            mitte = proben[-aus // 2 - 48:-aus // 2 + 48]
            spitze = 0.4 * 32767
            self.assertAlmostEqual(max(map(abs, mitte)) / spitze, 0.5, delta=0.1)
            # Davor volle Spitze, kein vorzeitiges Abfallen.
            davor = proben[-aus - 960:-aus]
            self.assertGreater(max(map(abs, davor)), 0.97 * spitze)
            # Glatt: die Ausblendung hat keinen größeren Schritt als das Toninnere.
            innen = max(abs(b - a) for a, b in zip(proben[2000:6000], proben[2001:6000]))
            ende = max(abs(b - a) for a, b in zip(proben[-aus:], proben[-aus + 1:]))
            self.assertLessEqual(ende, innen)

    def test_fruehere_ausblendung_von_15_ms_waere_zu_kurz(self):
        self.assertGreaterEqual(klang.AUSKLINGEN, 2 * klang.EINSCHWINGEN)

    def strom_mit(self, wav, rauschen=True):
        fabrik = Fabrik()
        strom = wiedergabe.WachStrom("pw-play", fabrik, rauschen=rauschen, nachlauf=True)
        self.addCleanup(strom.beenden)
        self.assertTrue(strom.starten())
        self.assertTrue(strom.abspielen(wav))
        strom.warten()
        return strom, b"".join(fabrik.prozesse[0].stdin.daten)

    def test_hinter_dem_ton_mindestens_300_ms_digitale_stille_im_selben_block(self):
        for name in ("start", "doppel"):
            with self.subTest(name):
                wav = klang.Klaenge().wav[name]
                ton = lesen(wav)[4]
                _, strom_daten = self.strom_mit(wav)
                self.assertEqual(strom_daten.count(ton), 1)   # nicht überschrieben, nicht zerschnitten
                letzter = len(ton.rstrip(b"\0"))              # Ende des hörbaren Teils
                danach = strom_daten[strom_daten.index(ton) + letzter:]
                nullen = len(danach) - len(danach.lstrip(b"\0"))
                self.assertGreaterEqual(nullen, round(klang.NACHLAUF * klang.ABTASTRATE) * 2)

    def test_lueckenlos_kopf_fuellung_ton_stille_fuellung(self):
        wav = klang.Klaenge().wav["start"]
        ton = lesen(wav)[4]
        _, daten = self.strom_mit(wav, rauschen=False)
        self.assertTrue(daten.startswith(klang.wav_kopf(wiedergabe.WACH_LAENGE)))
        rumpf = daten[len(klang.wav_kopf(wiedergabe.WACH_LAENGE)):]
        anfang = rumpf.index(ton)
        self.assertEqual(rumpf[:anfang], bytes(anfang))          # vorher nur Füllung
        self.assertEqual(rumpf[anfang + len(ton):], bytes(len(rumpf) - anfang - len(ton)))

    def test_fehlerton_wird_nicht_doppelt_aufgefuellt(self):
        wav = klang.Klaenge().wav["fehler"]
        proben = lesen(wav)[4]
        _, daten = self.strom_mit(wav)
        danach = daten[daten.index(proben) + len(proben):]
        stille = len(danach) - len(danach.lstrip(b"\0"))
        # Der Fehlerton bringt seine 300 ms schon mit; dahinter beginnt gleich das Rauschen.
        self.assertLess(stille, round(0.01 * klang.ABTASTRATE) * 2)

    def test_warten_entleert_bis_alles_gespielt_ist(self):
        wav = klang.Klaenge().wav["start"]
        dauer = (len(lesen(wav)[4]) / 2 + round(klang.NACHLAUF * klang.ABTASTRATE)) / klang.ABTASTRATE
        beginn = time.monotonic()
        strom, _ = self.strom_mit(wav)
        # Ton und Nachlauf-Stille sind (bis auf den Ausgangspuffer) vollständig gespielt.
        self.assertGreaterEqual(time.monotonic() - beginn, dauer - wiedergabe.AUSGANGSPUFFER)
        self.assertGreater(strom._spielende, beginn)

    def test_start_sperre_bleibt_0_2_s_trotz_langer_stille_dahinter(self):
        self.assertAlmostEqual(klang.start_sperrdauer(), 0.2, places=6)
        self.assertEqual(len(klang.werte_start()) / klang.ABTASTRATE, klang.START_DAUER)


class StandardKlangTest(unittest.TestCase):
    """Schreibt den abgenommenen Klang fest (Stand nach 6547/6549, Hörprobe 17:16).

    Wer Frequenz, Länge, Rampen, Pegel, Ausgabepuffer oder die Wiedergabe ändern will,
    muss diesen Test bewusst ändern. Verbesserungen gehören hinter eine Option.
    """

    PRUEFSUMMEN = {
        (0.1, "werte_start"): "71ad95c86c9ed404fc6499dec8c4962edb6e23cb62c68884a96f48a2786d2a06",
        (0.1, "werte_fertig"): "8a5fe96c39f5f5032ebf893ab3a4d77a4d9f70351af6f9b9824bc1862c89ca84",
        (0.1, "werte_fehler"): "9676f984d14322f1d32d631ce22efe5fdd72d3ebb6c67ffb2b15795da20de9c8",
        (0.25, "werte_start"): "84679bde662d5e1ca17b05244ac56ab9013e9d86f41ce81d413d2287d939b9c3",
        (0.25, "werte_fertig"): "8b343151a7f9c257c98b1fe946948ec083a029a6a11a3cf41c095a0e39674765",
        (0.25, "werte_fehler"): "7a1d9c41a39cf42e4e72ffd9fa8ccafa28361b8b118504bc839c62b1c8ec0ad1",
        (0.4, "werte_start"): "1cc116d72085b77695a6fb21c2fa1856b549c9d89a2c85d27ded1c152af014bd",
        (0.4, "werte_fertig"): "6351009c7f6ad6ea89e02d13c3bdaf4015cbbf3b024463e73657ccb800923f48",
        (0.4, "werte_fehler"): "40fb6713226fe4f5c49e2259e81af92ef8c346e2e0af0ff688681bcb03723673",
    }

    def test_parameter(self):
        self.assertEqual((klang.START_HZ, klang.START_DAUER), (988.0, 0.200))
        self.assertEqual((klang.FERTIG_HZ, klang.FERTIG_DAUER), (784.0, 0.200))
        self.assertEqual((klang.FEHLER_HZ, klang.FEHLER_DAUER), (330.0, 0.350))
        self.assertEqual(klang.EINSCHWINGEN, 0.015)
        self.assertEqual(klang.ABTASTRATE, 48000)
        self.assertEqual(einstellungen.TONSTUFEN, {"leise": 0.1, "mittel": 0.25, "laut": 0.4})
        self.assertEqual(klang.STANDARD_LAUTSTAERKE, 0.4)
        self.assertEqual(wiedergabe.AUSGANGSPUFFER, 0.020)
        self.assertEqual(klang.start_sperrdauer(), 0.2)

    def test_option_ausklang_ist_standardmaessig_aus(self):
        with patch.dict(os.environ, clear=False):
            os.environ.pop("DIKTAT2_TON_AUSKLANG", None)
            self.assertFalse(klang.ausklang_aktiv())
        self.assertFalse(klang.ausklang_aktiv({}))
        strom = wiedergabe.WachStrom("pw-play", Fabrik())
        self.assertFalse(strom._nachlauf)

    def test_player_befehle_haben_kanal_rate_und_format_ausdruecklich(self):
        # Kein Klangwunsch, sondern Fehlerbehebung (Auftrag 6550): ohne --channels 1 spielt
        # pw-play den Mono-Strom als Stereo, also doppelt so hoch und halb so lang.
        self.assertEqual(wiedergabe.befehl_fuer("pw-play", False),
                         ["pw-play", "--latency", "20ms", "--channels", "1", "-"])
        self.assertEqual(wiedergabe.befehl_fuer("paplay", False),
                         ["paplay", "--latency-msec=20", "--channels=1", "--rate=48000",
                          "--format=s16le"])
        self.assertEqual(wiedergabe.WachStrom("pw-play", Fabrik())._befehl,
                         wiedergabe.befehl_fuer("pw-play", False))
        self.assertEqual(struct.unpack("<HI", klang.wav_kopf(1000)[22:28]),
                         (1, klang.ABTASTRATE))   # Kopf sagt Mono, 48 kHz

    def test_option_ausklang_aendert_nur_dann_etwas(self):
        self.assertTrue(klang.ausklang_aktiv({"DIKTAT2_TON_AUSKLANG": "1"}))
        mit = klang.sinus(klang.START_HZ, klang.START_DAUER, 0.4, lang_ausklingen=True)
        ohne = klang.sinus(klang.START_HZ, klang.START_DAUER, 0.4, lang_ausklingen=False)
        self.assertNotEqual(mit, ohne)
        self.assertEqual(ohne, klang.werte_start(0.4))

    def test_pruefsummen_der_erzeugten_toene_in_allen_stufen(self):
        import hashlib
        with patch.dict(os.environ):
            os.environ.pop("DIKTAT2_TON_AUSKLANG", None)
            for (laut, name), erwartet in self.PRUEFSUMMEN.items():
                with self.subTest(laut=laut, ton=name):
                    proben = getattr(klang, name)(laut)
                    roh = struct.pack(f"<{len(proben)}h", *proben)
                    self.assertEqual(hashlib.sha256(roh).hexdigest(), erwartet)

    def test_rampen_laenge_und_spitze_je_stufe(self):
        ein = round(klang.EINSCHWINGEN * klang.ABTASTRATE)
        for stufe, laut in einstellungen.TONSTUFEN.items():
            for name, funktion, hz in (("start", klang.werte_start, 988.0),
                                       ("ende", klang.werte_fertig, 784.0)):
                with self.subTest(stufe=stufe, ton=name):
                    proben = funktion(laut)
                    self.assertEqual(len(proben), 9600)                    # 0,2 s
                    self.assertEqual((proben[0], proben[-1]), (0, 0))
                    spitze = max(map(abs, proben))
                    self.assertGreater(spitze, 0.99 * laut * 32767)         # Spitze je Stufe
                    self.assertLessEqual(spitze, laut * 32767)
                    # Rampen: vorn und hinten gleich lang (15 ms), dazwischen flach.
                    for i in range(ein, len(proben) - ein):
                        self.assertEqual(proben[i], int(32767 * laut * math.sin(
                            2 * math.pi * hz * i / klang.ABTASTRATE)))
                    self.assertLess(max(map(abs, proben[:ein // 3])), 0.3 * 32767 * laut)
                    self.assertLess(max(map(abs, proben[-ein // 3:])), 0.3 * 32767 * laut)

    def test_standard_hat_keinen_nachlauf_und_die_kanalangabe(self):
        wav = klang.Klaenge().wav["start"]
        ton = lesen(wav)[4]
        fabrik = Fabrik()
        strom = wiedergabe.WachStrom("pw-play", fabrik)
        self.addCleanup(strom.beenden)
        self.assertTrue(strom.starten())
        self.assertTrue(strom.abspielen(wav))
        strom.warten()
        daten = b"".join(fabrik.prozesse[0].stdin.daten)
        self.assertEqual(daten.count(ton), 1)
        danach = daten[daten.index(ton) + len(ton):]
        self.assertLess(len(danach), round(0.3 * klang.ABTASTRATE) * 2)   # kein 300-ms-Nachlauf
        self.assertEqual(fabrik.prozesse[0].befehl, ["pw-play", "--latency", "20ms", "--channels", "1", "-"])


class SpeichergrenzeTest(unittest.TestCase):
    def test_weiche_meldet_speichergrenze_vor_dem_start(self):
        weiche = (Path(__file__).resolve().parents[1] / "tools" / "tests_still.sh").read_text()
        for kopf, start in (
                ("Speichergrenze: 1500M", "if systemd-run --user --scope --quiet -p MemoryMax"),
                ("Speichergrenze: 3000000", "ulimit -S -v 3000000")):
            self.assertIn(kopf, weiche)
            self.assertLess(weiche.index(kopf), weiche.index(start))

    def test_speicherabbruch_wird_rot_mit_hinweis(self):
        for rueckgabe, fehler in ((-9, ""), (1, "MemoryError"), (1, "Cannot allocate memory")):
            with self.subTest(rueckgabe=rueckgabe, fehler=fehler):
                ergebnis = subprocess.CompletedProcess([], rueckgabe, "", fehler)
                ausgabe = io.StringIO()
                with tempfile.TemporaryDirectory() as ordner:
                    with (patch.dict(os.environ, {"DIKTAT2_TEST_LOG_DATEI": str(Path(ordner) / "lauf.log")}),
                          patch.object(sys, "argv", ["testlauf.py", "tests.test_ton"]),
                          patch.object(testlauf.logging, "basicConfig"),
                          patch.object(testlauf.subprocess, "run", return_value=ergebnis),
                          contextlib.redirect_stdout(ausgabe)):
                        self.assertEqual(testlauf.haupt(), 1)
                self.assertIn("rot 0 tests.test_ton: Speichergrenze", ausgabe.getvalue())


class LaufTest(unittest.TestCase):
    def tearDown(self):
        logger = logging.getLogger("diktat2")
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()

    def test_wach_strom_und_toene_ueber_haupt(self):
        code, fabrik, fehler = lauf_mit("START\nSTOPP\nUMSCHALTEN\nFEHLER\n")
        self.assertEqual(code, 0)
        self.assertEqual(fehler, "")
        self.assertEqual(len(fabrik.prozesse), 1)
        wach = fabrik.prozesse[0]
        self.assertEqual(wach.befehl, ["pw-play", "--latency", "20ms", "--channels", "1", "-"])
        self.assertTrue(wach.terminiert)
        klaenge = klang.Klaenge()
        daten = b"".join(wach.stdin.daten)[44:]
        for name in ("start", "doppel", "fehler"):
            self.assertIn(lesen(klaenge.wav[name])[4], daten)

    def test_wach_aus_mit_umgebungsvariable(self):
        code, fabrik, _ = lauf_mit("START\n", umgebung={"DIKTAT2_TON_WACH": "0"})
        self.assertEqual(code, 0)
        self.assertEqual(len(fabrik.prozesse), 1)
        self.assertEqual(fabrik.prozesse[0].befehl, ["pw-play", "--latency", "20ms", "--channels", "1", "-"])
        self.assertEqual(b"".join(fabrik.prozesse[0].stdin.daten),
                         klang.wav_kopf(wiedergabe.WACH_LAENGE)
                         + lesen(klang.Klaenge().wav["start"])[4])

    def test_wach_aus_schreibt_bei_leerer_eingabe_keine_stille(self):
        code, fabrik, fehler = lauf_mit("", umgebung={"DIKTAT2_TON_WACH": "0"})
        self.assertEqual((code, fehler), (0, ""))
        self.assertEqual(b"".join(fabrik.prozesse[0].stdin.daten),
                         klang.wav_kopf(wiedergabe.WACH_LAENGE))

    def test_wach_aus_erhaelt_einen_player_fuer_mehrere_toene(self):
        code, fabrik, fehler = lauf_mit("START\nFERTIG\nSTART\n",
                                        umgebung={"DIKTAT2_TON_WACH": "0"})
        self.assertEqual((code, fehler), (0, ""))
        self.assertEqual(len(fabrik.prozesse), 1)
        klaenge = klang.Klaenge()
        erwartet = klang.wav_kopf(wiedergabe.WACH_LAENGE) + b"".join(
            lesen(klaenge.wav[name])[4] for name in ("start", "doppel", "start"))
        self.assertEqual(b"".join(fabrik.prozesse[0].stdin.daten), erwartet)

    def test_paplay_als_ersatz(self):
        code, fabrik, _ = lauf_mit("START\n", suche=suche_mit("paplay"),
                                   umgebung={"DIKTAT2_TON_WACH": "0"})
        self.assertEqual(code, 0)
        self.assertEqual(len(fabrik.prozesse), 1)
        self.assertEqual(fabrik.prozesse[0].befehl, ["paplay", "--latency-msec=20", "--channels=1", "--rate=48000", "--format=s16le"])

    def test_fehlendes_werkzeug_ruhig_gemeldet_und_weitergelaufen(self):
        code, fabrik, fehler = lauf_mit("START\nSTOPP\n", suche=suche_mit())
        self.assertNotEqual(code, 0)
        self.assertEqual(fabrik.prozesse, [])
        self.assertEqual(fehler.count("Fehler:"), 1)
        self.assertNotIn("Traceback", fehler)

    def test_ausgang_kaputt_exitcode_und_eine_meldung(self):
        def kaputt(befehl, **parameter):
            raise OSError("Ausgang fehlt")

        code, _, fehler = lauf_mit("START\nSTOPP\n", fabrik=kaputt,
                                   umgebung={"DIKTAT2_TON_WACH": "0"})
        self.assertNotEqual(code, 0)
        self.assertEqual(fehler.count("Fehler:"), 1)
        self.assertNotIn("Traceback", fehler)

    def test_ende_der_eingabe_beendet_sauber(self):
        code, fabrik, fehler = lauf_mit("")
        self.assertEqual(code, 0)
        self.assertEqual(fehler, "")
        self.assertEqual(len(fabrik.prozesse), 1)
        self.assertTrue(fabrik.prozesse[0].terminiert)
        self.assertTrue(fabrik.prozesse[0].stdin.daten)

    def test_unterbrechung_raeumt_auf(self):
        class Abbruch:
            def readline(self):
                raise lauf.Beendet()

        fabrik = Fabrik()
        with contextlib.redirect_stderr(io.StringIO()):
            code = lauf.haupt(Abbruch(), fabrik, suche_mit("pw-play"), umgebung={}, signale=False)
        self.assertEqual(code, 130)
        self.assertTrue(fabrik.prozesse[0].terminiert)

    def test_sigterm_handler_loest_beendet_aus(self):
        with self.assertRaises(lauf.Beendet):
            lauf._beim_beenden(15, None)

    def test_protokoll_nur_art_und_zeit(self):
        with tempfile.TemporaryDirectory(prefix="ton-") as ordner:
            datei = Path(ordner) / "eigen.log"
            with patch.dict(os.environ, {"DIKTAT2_LOG_DATEI": str(datei)}):
                lauf_mit("START\nGeheimerText\nSTOPP\nUMSCHALTEN\n")
            inhalt = datei.read_text(encoding="utf-8")
            self.tearDown()
        zeilen = [z for z in inhalt.splitlines() if "diktat2.ton.lauf" in z]
        self.assertEqual(len(zeilen), 4)
        for zeile, art in zip(zeilen, ("START", "UNBEKANNT", "STOPP", "UMSCHALTEN")):
            self.assertRegex(zeile, rf"diktat2\.ton\.lauf: {art} t=\d+\.\d{{3}}$")
        self.assertNotIn("geheimertext", inhalt.lower())

    def test_aufruf_ueber_modul_ohne_werkzeug(self):
        wurzel = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory(prefix="ton-") as ordner:
            leer = Path(ordner) / "leer"
            leer.mkdir()
            umgebung = {k: v for k, v in os.environ.items()
                        if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
            umgebung.update(DIKTAT2_LOG_DATEI=str(Path(ordner) / "diktat2.log"),
                            PYTHONDONTWRITEBYTECODE="1", PATH=str(leer))
            ergebnis = subprocess.run(
                [sys.executable, "-m", "diktat2.ton"], cwd=wurzel, env=umgebung,
                input="START\nSTOPP\n", capture_output=True, text=True, timeout=5,
                check=False)
        self.assertNotEqual(ergebnis.returncode, 0)
        self.assertEqual(ergebnis.stdout, "")
        self.assertIn("Fehler:", ergebnis.stderr)
        self.assertNotIn("Traceback", ergebnis.stderr)


if __name__ == "__main__":
    unittest.main()


class AusgangUndPufferTest(unittest.TestCase):
    """Ausgangspuffer, Gerät nur für die Töne und Folgen der Auswahl (Auftrag 6559)."""

    def test_puffer_aus_umgebung(self):
        self.assertEqual(wiedergabe.puffer_aus_umgebung({"DIKTAT2_TON_PUFFER_MS": "20"}), 0.020)
        self.assertEqual(wiedergabe.puffer_aus_umgebung({"DIKTAT2_TON_PUFFER_MS": "7,5"}), 0.0075)
        for schlecht in ("", "abc", "1", "5000", "-3"):
            self.assertIsNone(wiedergabe.puffer_aus_umgebung({"DIKTAT2_TON_PUFFER_MS": schlecht}))
        self.assertIsNone(wiedergabe.puffer_aus_umgebung({}))

    def test_befehle_mit_puffer_und_ziel(self):
        self.assertEqual(wiedergabe.befehl_fuer("pw-play", False, puffer=0.01),
                         ["pw-play", "--latency", "10ms", "--channels", "1", "-"])
        self.assertEqual(wiedergabe.befehl_fuer("pw-play", False, "alsa_output.x"),
                         ["pw-play", "--latency", f"{wiedergabe.AUSGANGSPUFFER * 1000:g}ms",
                          "--channels", "1", "--target", "alsa_output.x", "-"])
        befehl = wiedergabe.befehl_fuer("paplay", False, "alsa_output.x")
        self.assertEqual(befehl[-1], "--device=alsa_output.x")
        self.assertEqual(wiedergabe.befehl_fuer("pw-play", False, ""),
                         wiedergabe.befehl_fuer("pw-play", False))   # Standard unverändert

    def test_ungueltige_geraetenamen_werden_nie_uebergeben(self):
        for schlecht in ("-h", "--target", "a b", "x;y", "$(x)", "ä", "a" * 300, " "):
            self.assertIsNone(wiedergabe.ziel_pruefen(schlecht), schlecht)
            self.assertNotIn(schlecht, wiedergabe.befehl_fuer("pw-play", False, schlecht))
        self.assertEqual(wiedergabe.ziel_pruefen(" bluez_output.41_42.1 "), "bluez_output.41_42.1")

    def test_strom_nimmt_puffer_aus_der_umgebung(self):
        with patch.dict(os.environ, {"DIKTAT2_TON_PUFFER_MS": "20"}):
            strom = wiedergabe.WachStrom("pw-play", Fabrik())
        self.assertEqual(strom._puffer, 0.020)
        self.assertEqual(strom._befehl[:3], ["pw-play", "--latency", "20ms"])
        self.assertEqual(wiedergabe.WachStrom("pw-play", Fabrik(), puffer=0.01)._puffer, 0.01)

    def test_strom_folgt_dem_gewaehlten_ausgang(self):
        wahl = {"ziel": ""}
        fabrik = Fabrik()
        with patch.object(wiedergabe, "ZIEL_PRUEFINTERVALL", 0.05):
            strom = wiedergabe.WachStrom("pw-play", fabrik, ziel="", ziel_lesen=lambda: wahl["ziel"])
            self.addCleanup(strom.beenden)
            self.assertTrue(strom.starten())
            time.sleep(0.2)
            self.assertEqual(len(fabrik.prozesse), 1)
            self.assertNotIn("--target", fabrik.prozesse[0].befehl)
            wahl["ziel"] = "alsa_output.pci-0000_c4_00.1.hdmi-stereo"
            for _ in range(60):
                if len(fabrik.prozesse) > 1:
                    break
                time.sleep(0.05)
        self.assertGreaterEqual(len(fabrik.prozesse), 2)
        self.assertTrue(fabrik.prozesse[0].terminiert)
        neu = fabrik.prozesse[1].befehl
        self.assertEqual(neu[neu.index("--target") + 1], "alsa_output.pci-0000_c4_00.1.hdmi-stereo")
        self.assertEqual(neu[-1], "-")

    def test_ausgang_aus_den_einstellungen_wird_nur_bei_aenderung_neu_gelesen(self):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "e.json"
            leser = lauf._AusgangLeser(pfad)
            self.assertEqual(leser(), "")                       # Datei fehlt: wie das System
            einstellungen.ton_ausgang_speichern("hdmi.x", pfad)
            self.assertEqual(leser(), "hdmi.x")
            einstellungen.ton_ausgang_speichern("", pfad)
            self.assertEqual(leser(), "")

    def test_einstellung_ton_ausgang(self):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "e.json"
            self.assertEqual(einstellungen.laden(pfad).ton_ausgang, "")
            einstellungen.speichern(einstellungen.Einstellungen(lautstaerke=0.25), pfad)
            einstellungen.ton_ausgang_speichern("alsa_output.x", pfad)
            neu = einstellungen.laden(pfad)
            self.assertEqual((neu.ton_ausgang, neu.lautstaerke), ("alsa_output.x", 0.25))
            pfad.write_text('{"ton_ausgang": "a b; rm"}')
            with self.assertLogs(einstellungen.logger, "WARNING"):
                self.assertEqual(einstellungen.laden(pfad).ton_ausgang, "")
            pfad.write_text('{"ton_ausgang": 5}')
            with self.assertLogs(einstellungen.logger, "WARNING"):
                self.assertEqual(einstellungen.laden(pfad).ton_ausgang, "")

    def test_liste_der_ausgaenge(self):
        from kern import ausgaenge
        js = '[{"name": "a.b", "description": "Kopfhörer"}, {"name": "c"}, {"description": "x"}]'
        fertig = subprocess.CompletedProcess([], 0, stdout=js, stderr="")
        self.assertEqual(ausgaenge.liste(lambda *a, **k: fertig), [("a.b", "Kopfhörer"), ("c", "c")])
        antworten = [subprocess.CompletedProcess([], 1, stdout="", stderr=""),
                     subprocess.CompletedProcess([], 0, stdout="1\tx.y\tPipeWire\n", stderr="")]
        self.assertEqual(ausgaenge.liste(lambda *a, **k: antworten.pop(0)), [("x.y", "x.y")])

        def kaputt(*a, **k):
            raise OSError("kein pactl")
        with self.assertLogs(ausgaenge.logger, "ERROR"):
            self.assertEqual(ausgaenge.liste(kaputt), [])
