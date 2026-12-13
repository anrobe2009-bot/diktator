"""Windows-Geräteschicht mit Attrappen: Tastaturhaken, Mikrofon, Töne, Einfügen, Fenster."""

from tests import stille  # noqa: F401

import io
from pathlib import Path
import queue
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
import wave

from einfuegen import ablauf, windows as einfuegen_windows
from kern import aufnahme, aufnahme_windows
from steuern import fenster_windows
from taste import quelle_windows
from taste.quelle import QuelleFehler
from taste.zustand import ANDERE, STRG, UMSCHALT, Tastenmaschine
from ton.klang import Klaenge
from ton.wiedergabe_windows import WindowsTon

HOCH, RUNTER = quelle_windows.WM_KEYDOWN, quelle_windows.WM_KEYUP


class FalscherHaken:
    """Ersatz für LLHaken: die Prüfung ruft `senden` wie die Windows-Rückruffunktion."""

    def __init__(self, fehler=None, gehalten=()):
        self.fehler, self.gehalten, self.rueckruf = fehler, set(gehalten), None
        self.lebendig, self.geschlossen = True, False

    def starten(self, rueckruf):
        if self.fehler:
            raise QuelleFehler(self.fehler)
        self.rueckruf = rueckruf

    def lebt(self):
        return self.lebendig

    def tastenzustand(self):
        return set(self.gehalten)

    def schliessen(self):
        self.geschlossen = True

    def senden(self, nachricht, vk, flags=0):
        self.rueckruf(nachricht, flags, vk)


class TastenhakenTest(unittest.TestCase):
    def test_zuordnung_der_tasten(self):
        for vk in (0x11, 0xA2, 0xA3):
            self.assertEqual(quelle_windows.ereignis_aus_hook(HOCH, 0, vk), (STRG, True, vk))
        for vk in (0x10, 0xA0, 0xA1):
            self.assertEqual(quelle_windows.ereignis_aus_hook(RUNTER, 0, vk), (UMSCHALT, False, vk))
        self.assertEqual(quelle_windows.ereignis_aus_hook(0x104, 0, 0x41), (ANDERE, True, 0x41))
        self.assertIsNone(quelle_windows.ereignis_aus_hook(0x200, 0, 0x41))

    def test_eingeschleuste_tasten_zaehlen_nicht(self):
        self.assertIsNone(quelle_windows.ereignis_aus_hook(HOCH, 0x10, 0xA2))

    def test_quelle_liefert_ereignisse_der_reihe_nach_und_laeuft_in_die_frist(self):
        haken = FalscherHaken()
        quelle = quelle_windows.WindowsQuelle(haken)
        haken.senden(HOCH, 0xA2)
        haken.senden(HOCH, 0xA0)
        haken.senden(HOCH, 0xA1, flags=0x10)         # eingeschleust, verworfen
        self.assertEqual(quelle.ereignis(0.5), (STRG, True, 0xA2))
        self.assertEqual(quelle.ereignis(0.5), (UMSCHALT, True, 0xA0))
        beginn = time.monotonic()
        self.assertIsNone(quelle.ereignis(0.1))
        self.assertLess(time.monotonic() - beginn, 1.0)
        quelle.schliessen()
        self.assertTrue(haken.geschlossen)

    def test_zustandsmaschine_start_und_stopp_ueber_die_quelle(self):
        haken = FalscherHaken()
        quelle = quelle_windows.WindowsQuelle(haken)
        maschine = Tastenmaschine(time.monotonic, halten_ab=0.05)
        haken.senden(HOCH, 0xA2)
        haken.senden(HOCH, 0xA0)
        ereignisse = []
        for _ in range(3):
            eintrag = quelle.ereignis(maschine.naechste_frist())
            ereignisse += maschine.pruefen() if eintrag is None else maschine.taste(*eintrag)
        self.assertEqual(ereignisse, ["START"])
        haken.senden(RUNTER, 0xA0)
        ereignisse = maschine.taste(*quelle.ereignis(0.5))
        self.assertEqual(ereignisse, ["STOPP"])

    def test_haken_ausfall_wird_gemeldet(self):
        haken = FalscherHaken()
        quelle = quelle_windows.WindowsQuelle(haken)
        haken.lebendig = False
        with self.assertRaises(QuelleFehler) as fehler:
            quelle.ereignis(0.1)
        self.assertIn("ausgefallen", str(fehler.exception))

    def test_haken_setzen_scheitert_mit_klartext(self):
        with self.assertRaises(QuelleFehler) as fehler:
            quelle_windows.WindowsQuelle(FalscherHaken("Der Tastaturhaken ist gesperrt."))
        self.assertIn("gesperrt", str(fehler.exception))

    def test_haengende_fremde_taste_wird_abgeglichen(self):
        haken = FalscherHaken(gehalten=())          # in Wirklichkeit ist nichts gedrückt
        quelle = quelle_windows.WindowsQuelle(haken)
        maschine = Tastenmaschine(time.monotonic)
        haken.senden(HOCH, 0x41)                      # Loslass-Ereignis ging verloren
        maschine.taste(*quelle.ereignis(0.5))
        self.assertEqual(maschine.fremde_anzahl(), 1)
        self.assertEqual(maschine.abgleichen(quelle.tastaturzustand()), 1)
        self.assertEqual(maschine.fremde_anzahl(), 0)

    def test_rueckruf_verschluckt_nie_eine_taste_im_quelltext(self):
        quelltext = Path(quelle_windows.__file__).read_text(encoding="utf-8")
        self.assertIn("return user32.CallNextHookEx(None, code, wparam, lparam)", quelltext)
        self.assertEqual(quelltext.count("return 1"), 0)


class FalschesSounddevice:
    class PortAudioError(Exception):
        pass

    def __init__(self, geraete=(), fehler=False):
        self.geraete, self.fehler, self.strom = list(geraete), fehler, None

    def query_devices(self):
        return self.geraete

    def RawInputStream(self, **parameter):
        if self.fehler:
            raise self.PortAudioError("kein Gerät")
        self.parameter = parameter
        self.strom = Mock()
        self.strom.rueckruf = parameter["callback"]
        return self.strom


class AufnahmeTest(unittest.TestCase):
    def test_wav_im_kernformat_und_schnittstelle_wie_ein_prozess(self):
        sd = FalschesSounddevice()
        with tempfile.TemporaryDirectory() as ordner:
            ziel = Path(ordner) / "a.wav"
            prozess = aufnahme_windows.SounddeviceAufnahme(ziel, 3, sd)
            self.assertEqual(sd.parameter["device"], 3)
            self.assertEqual((sd.parameter["samplerate"], sd.parameter["channels"],
                              sd.parameter["dtype"]), (16000, 1, "int16"))
            self.assertIsNone(prozess.poll())
            sd.strom.rueckruf(b"\x01\x00" * 1600, 1600, None, None)
            prozess.send_signal(2)
            self.assertEqual(prozess.poll(), 0)
            self.assertAlmostEqual(aufnahme.wav_pruefen(ziel), 0.1)
            sd.strom.stop.assert_called_once()

    def test_aufnehmen_ueber_die_kernschleife(self):
        sd = FalschesSounddevice()
        with tempfile.TemporaryDirectory() as ordner:
            ziel = Path(ordner) / "a.wav"
            erzeuger = lambda befehl: aufnahme_windows.SounddeviceAufnahme(befehl[1], None, sd)
            fertig = threading.Event()
            threading.Timer(0.15, lambda: (sd.strom.rueckruf(b"\x02\x00" * 800, 800, None, None),
                                           fertig.set())).start()
            aufnahme.aufnehmen(ziel, fertig.is_set, prozess_fabrik=erzeuger,
                               werkzeug=aufnahme.WINDOWS_WERKZEUG)
            self.assertAlmostEqual(aufnahme.wav_pruefen(ziel), 0.05)

    def test_kein_mikrofon_ergibt_hoerbare_klartextmeldung(self):
        sd = FalschesSounddevice(fehler=True)
        with tempfile.TemporaryDirectory() as ordner:
            erzeuger = lambda befehl: aufnahme_windows.SounddeviceAufnahme(befehl[1], None, sd)
            with self.assertRaises(aufnahme.KeinMikrofon) as fehler:
                aufnahme.aufnehmen(Path(ordner) / "a.wav", lambda: True, prozess_fabrik=erzeuger,
                                   werkzeug=aufnahme.WINDOWS_WERKZEUG)
        self.assertIn("Datenschutzeinstellungen", str(fehler.exception))
        self.assertNotIn("kein Gerät", str(fehler.exception))

    def test_werkzeugwahl_unter_windows_ohne_kommandozeilenwerkzeug(self):
        with patch("sys.platform", "win32"), patch("shutil.which", side_effect=AssertionError):
            self.assertEqual(aufnahme.werkzeug_finden(), "sounddevice")

    def test_geraeteliste_und_wahl(self):
        sd = FalschesSounddevice([{"name": "Lautsprecher", "max_input_channels": 0},
                                  {"name": "Headset Mikrofon", "max_input_channels": 1},
                                  {"name": "Webcam", "max_input_channels": 2}])
        self.assertEqual(aufnahme_windows.eingabegeraete(sd), [(1, "Headset Mikrofon"), (2, "Webcam")])
        self.assertEqual(aufnahme_windows.geraet_waehlen("headset", sd), 1)
        self.assertIsNone(aufnahme_windows.geraet_waehlen("", sd))
        self.assertIsNone(aufnahme_windows.geraet_waehlen("gibtsnicht", sd))


class TonTest(unittest.TestCase):
    def test_toene_nacheinander_unveraendert_und_drain(self):
        gespielt = []
        ton = WindowsTon(spieler=lambda wav: (time.sleep(0.02), gespielt.append(wav)))
        self.assertTrue(ton.starten())
        klaenge = Klaenge()
        _, start = klaenge.fuer("START")
        _, fertig = klaenge.fuer("FERTIG")
        ton.abspielen(start)
        ton.abspielen(fertig)
        ton.warten()
        ton.beenden()
        self.assertEqual(gespielt, [start, fertig])
        with wave.open(io.BytesIO(start)) as w:      # Startton: 0,2 s plus Vorlauf, 48 kHz mono
            self.assertEqual((w.getframerate(), w.getnchannels()), (48000, 1))

    def test_fehler_wird_einmal_gemeldet(self):
        meldungen = []
        ton = WindowsTon(melden=meldungen.append, spieler=Mock(side_effect=RuntimeError))
        ton.starten()
        ton.abspielen(b"RIFF")
        ton.warten()
        self.assertTrue(ton.fehlgeschlagen)
        self.assertFalse(ton.abspielen(b"x"))
        self.assertEqual(len(meldungen), 1)
        ton.beenden()

    def test_winsound_fehlt_gibt_meldung(self):
        meldungen = []
        ton = WindowsTon(melden=meldungen.append)       # Linux: kein winsound
        self.assertFalse(ton.starten())
        self.assertTrue(meldungen)

    def test_festgelegte_toene_bleiben_unveraendert(self):
        from ton import klang
        self.assertEqual((klang.START_HZ, klang.START_DAUER), (988.0, 0.2))
        self.assertEqual((klang.FERTIG_HZ, klang.FERTIG_DAUER), (784.0, 0.2))


class ZwischenablageAttrappe:
    def __init__(self, inhalt=None, gesperrt=0, gehalten=()):
        self.inhalt = dict(inhalt or {})
        self.gesperrt, self.gehalten_menge = gesperrt, set(gehalten)
        self.offen = False
        self.getippt = []
        self.eingefuegt = None

    def oeffnen(self):
        if self.gesperrt > 0:
            self.gesperrt -= 1
            return False
        self.offen = True
        return True

    def schliessen(self):
        self.offen = False

    def formate(self):
        return list(self.inhalt)

    def lesen(self, art):
        return self.inhalt[art]

    def leeren(self):
        self.inhalt.clear()
        return True

    def setzen(self, art, daten):
        self.inhalt[art] = daten
        return True

    def gehalten(self, vk):
        return vk in self.gehalten_menge

    def tasten(self, folge):
        self.getippt.append(folge)
        self.eingefuegt = self.inhalt.get(13)      # was Strg+V jetzt einfügen würde
        return True


class EinfuegenTest(unittest.TestCase):
    def test_alle_formate_werden_gesichert_und_zurueckgesetzt(self):
        api = ZwischenablageAttrappe({1: b"alt\0", 13: "alt".encode("utf-16-le") + b"\0\0",
                                      15: b"DROPFILES", 49300: b"<b>html</b>", 2: b"BMP",
                                      0x300: b"gdi"})
        vorher = dict(api.inhalt)
        self.assertTrue(einfuegen_windows.einfuegen("Hallo Welt", api=api, schlafen=lambda s: None))
        self.assertEqual(api.eingefuegt, "Hallo Welt".encode("utf-16-le") + b"\0\0")
        sicherbar = {k: v for k, v in vorher.items() if k not in (2, 0x300)}
        self.assertEqual(api.inhalt, sicherbar)
        self.assertFalse(api.offen)

    def test_tastenfolge_strg_v_und_terminal(self):
        api = ZwischenablageAttrappe()
        einfuegen_windows.einfuegen("x", api=api, schlafen=lambda s: None)
        self.assertEqual(api.getippt[0], [(0x11, True), (0x56, True), (0x56, False), (0x11, False)])
        api = ZwischenablageAttrappe()
        einfuegen_windows.einfuegen("x", terminal=True, api=api, schlafen=lambda s: None)
        self.assertEqual(api.getippt[0], [(0x11, True), (0x10, True), (0x56, True),
                                          (0x56, False), (0x10, False), (0x11, False)])

    def test_gehaltene_modifikatoren_werden_geloest_und_wieder_gedrueckt(self):
        api = ZwischenablageAttrappe(gehalten={0x10})
        einfuegen_windows.einfuegen("x", api=api, schlafen=lambda s: None)
        folge = api.getippt[0]
        self.assertEqual(folge[0], (0x10, False))
        self.assertEqual(folge[-1], (0x10, True))

    def test_zwischenablage_gesperrt_ergibt_false_ohne_einfuegen(self):
        api = ZwischenablageAttrappe(gesperrt=10_000)
        self.assertFalse(einfuegen_windows.einfuegen("x", api=api, schlafen=lambda s: None))
        self.assertEqual(api.getippt, [])

    def test_kurz_gesperrt_wird_wiederholt(self):
        api = ZwischenablageAttrappe(gesperrt=3)
        self.assertTrue(einfuegen_windows.einfuegen("x", api=api, schlafen=lambda s: None))

    def test_leerer_text(self):
        self.assertFalse(einfuegen_windows.einfuegen("", api=ZwischenablageAttrappe()))

    def test_ablauf_nimmt_unter_windows_den_windows_weg(self):
        with patch("sys.platform", "win32"), \
                patch.object(einfuegen_windows, "einfuegen", return_value=True) as e:
            self.assertTrue(ablauf.einfuegen("Text", terminal=True))
        self.assertEqual(e.call_args.args[0], "Text")
        self.assertTrue(e.call_args.kwargs["terminal"])

    def test_linux_weg_bleibt_mit_ausfuehrer(self):
        ausfuehrer = Mock(return_value=(0, b""))
        with patch("sys.platform", "win32"):
            ablauf.einfuegen("Text", ausfuehrer=ausfuehrer, schlafen=lambda s: None)
        self.assertTrue(ausfuehrer.called)


class FensterTest(unittest.TestCase):
    def test_terminals_mit_strg_umschalt_v(self):
        self.assertTrue(fenster_windows.ist_terminal(lambda: "mintty.exe"))
        for name in ("windowsterminal.exe", "cmd.exe", "powershell.exe", "notepad.exe", ""):
            self.assertFalse(fenster_windows.ist_terminal(lambda n=name: n))

    def test_fehler_ist_kein_terminal(self):
        self.assertFalse(fenster_windows.ist_terminal(Mock(side_effect=OSError)))


if __name__ == "__main__":
    unittest.main()
