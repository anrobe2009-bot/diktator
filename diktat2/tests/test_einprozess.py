"""Ein Prozess mit Fäden (Windows-Weg) mit Attrappen: Taste -> Steuerung -> Kern -> Einfügen -> Ton."""

from tests import stille  # noqa: F401

from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from plattform.einzelstart import Einzelstart
from steuern import einprozess, lauf
from taste.quelle import QuelleEnde, QuelleFehler
from taste.zustand import STRG, UMSCHALT


class SkriptQuelle:
    """Liefert Ereignisse nach Plan (Wartezeit, art, gedrueckt, kennung) und wartet danach."""

    def __init__(self, plan):
        self.plan = [list(p) for p in plan]
        self.frei = threading.Event()
        self.geschlossen = False

    def ereignis(self, frist=None):
        if not self.plan:
            if self.frei.wait(frist if frist is not None else 0.05):
                raise QuelleEnde()
            return None
        warte = self.plan[0][0]
        if frist is not None and warte > frist:
            time.sleep(frist)
            self.plan[0][0] -= frist
            return None
        time.sleep(warte)
        _, art, unten, kennung = self.plan.pop(0)
        return art, unten, kennung

    def schliessen(self):
        self.geschlossen = True


class TonAttrappe:
    def __init__(self):
        self.toene, self.gestartet, self.beendet = [], False, False
        self.fehlgeschlagen = False

    def starten(self):
        self.gestartet = True
        return True

    def abspielen(self, wav, startzeit=None):
        self.toene.append(len(wav))
        return True

    def warten(self, frist=3.0):
        pass

    def beenden(self):
        self.beendet = True


def mutex_api():
    belegt = set()

    def erzeugen(name):
        vorhanden = name in belegt
        belegt.add(name)
        return name, vorhanden
    return (erzeugen, belegt.discard)


def kern_attrappe(text="Hallo Welt"):
    def fabrik(befehl):
        stopp = Path(befehl[befehl.index("--stopp-datei") + 1])

        def lauf_():
            print(f"Aufnahme läuft. Zum Beenden die Datei anlegen: {stopp}",
                  file=sys.stderr, flush=True)
            ende = time.monotonic() + 10
            while not stopp.exists() and time.monotonic() < ende:
                time.sleep(0.01)
            print(text)
            return 0
        return lauf_
    return fabrik


class EinprozessTest(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.ordner = Path(ordner.name)
        self.weichen = (einprozess.ThreadWeiche(sys.stdout), einprozess.ThreadWeiche(sys.stderr))
        for name, weiche in (("stdout", self.weichen[0]), ("stderr", self.weichen[1])):
            muster = patch.object(sys, name, weiche)
            muster.start()
            self.addCleanup(muster.stop)
        self.ansagen = []
        self.ton = TonAttrappe()
        self.eingefuegt = []

    def bauen(self, quelle_fabrik, kern=None, einfuegen_fehler=False, api=None):
        def einfuegen(terminal):
            def lauf_(text, ausgabe):
                self.eingefuegt.append((text.rstrip("\r\n"), terminal))   # wie einfuegen.__main__
                ausgabe.write("FEHLER\n" if einfuegen_fehler else "FERTIG\n")
                return 1 if einfuegen_fehler else 0
            return lauf_
        popen = einprozess.thread_popen_fabrik(self.weichen, kern or kern_attrappe(), einfuegen)
        return einprozess.Einprozess(
            quelle_fabrik, lambda: self.ton, self.ansagen.append, ordner=self.ordner,
            einzelstart=Einzelstart(api=api or mutex_api()), popen=popen,
            terminal=lambda: False, weichen=self.weichen)

    def beenden_wenn(self, bedingung, zeitgrenze=15):
        def warten():
            ende = time.monotonic() + zeitgrenze
            while not bedingung() and time.monotonic() < ende:
                time.sleep(0.02)
            time.sleep(0.1)
            (self.ordner / einprozess.STOPP_DATEI).touch()
        faden = threading.Thread(target=warten, daemon=True)
        faden.start()
        return faden

    def test_ganzer_diktatlauf_und_sauberes_beenden(self):
        quelle = SkriptQuelle([(0, STRG, True, 0xA2), (0, UMSCHALT, True, 0xA0),
                               (0.6, UMSCHALT, False, 0xA0), (0, STRG, False, 0xA2)])
        prozess = self.bauen(lambda: quelle)
        self.beenden_wenn(lambda: bool(self.eingefuegt) and len(self.ton.toene) >= 2)
        ergebnis = prozess.laufen()
        self.assertEqual(ergebnis, einprozess.ERFOLG)
        self.assertEqual(self.eingefuegt, [("Hallo Welt", False)])
        # Startton, Endton nach dem Einfügen und der Endton beim Ausschalten.
        self.assertGreaterEqual(len(self.ton.toene), 3)
        self.assertEqual(self.ansagen, [])
        self.assertTrue(quelle.geschlossen)
        self.assertTrue(self.ton.beendet)
        self.assertFalse((self.ordner / einprozess.PID_DATEI).exists())
        self.assertFalse((self.ordner / einprozess.STOPP_DATEI).exists())

    def test_tastenfehler_wird_hoerbar(self):
        def fabrik():
            raise QuelleFehler("Der Tastaturhaken von Windows ließ sich nicht setzen.")
        ergebnis = self.bauen(fabrik).laufen()
        self.assertEqual(ergebnis, einprozess.KEIN_HAKEN)
        self.assertEqual(self.ansagen, ["Der Tastaturhaken von Windows ließ sich nicht setzen."])
        self.assertEqual(len(self.ton.toene), 1)         # Fehlerton

    def test_haken_faellt_waehrend_des_laufs_aus(self):
        class Ausfall(SkriptQuelle):
            def ereignis(self, frist=None):
                raise QuelleFehler("Der Tastaturhaken von Windows ist ausgefallen.")
        ergebnis = self.bauen(lambda: Ausfall([])).laufen()
        self.assertEqual(ergebnis, einprozess.KEIN_HAKEN)
        self.assertIn("ausgefallen", self.ansagen[0])

    def test_doppelstart_wird_abgewiesen(self):
        api = mutex_api()
        erster = Einzelstart(api=api)
        self.assertTrue(erster.belegen())
        prozess = self.bauen(lambda: SkriptQuelle([]), api=api)
        self.assertEqual(prozess.laufen(), einprozess.SCHON_AKTIV)
        self.assertEqual(self.ansagen, ["Diktator läuft schon."])
        self.assertFalse(self.ton.gestartet)

    def test_kernfehler_wird_als_klartext_angesagt(self):
        def kern(befehl):
            def lauf_():
                print("Fehler: Kein lokales Modell installiert.", file=sys.stderr)
                return 4
            return lauf_
        quelle = SkriptQuelle([(0, STRG, True, 0xA2), (0, UMSCHALT, True, 0xA0)])
        prozess = self.bauen(lambda: quelle, kern=kern)
        self.beenden_wenn(lambda: bool(self.ansagen))
        prozess.laufen()
        self.assertEqual(self.ansagen, ["Kein lokales Modell installiert."])
        self.assertEqual(self.eingefuegt, [])

    def test_einfuegefehler_gibt_fehlerton(self):
        quelle = SkriptQuelle([(0, STRG, True, 0xA2), (0, UMSCHALT, True, 0xA0),
                               (0.5, UMSCHALT, False, 0xA0)])
        prozess = self.bauen(lambda: quelle, einfuegen_fehler=True)
        self.beenden_wenn(lambda: bool(self.eingefuegt) and len(self.ton.toene) >= 2)
        prozess.laufen()
        self.assertEqual(len(self.eingefuegt), 1)
        self.assertGreaterEqual(len(self.ton.toene), 2)      # Start- und Fehlerton

    def test_stopp_anfrage_beendet_im_leerlauf(self):
        prozess = self.bauen(lambda: SkriptQuelle([]))
        self.beenden_wenn(lambda: self.ton.gestartet)
        self.assertEqual(prozess.laufen(), einprozess.ERFOLG)
        self.assertEqual(len(self.ton.toene), 1)             # nur der Endton


class HuelleTest(unittest.TestCase):
    def test_faden_prozess_wie_popen(self):
        weichen = (einprozess.ThreadWeiche(None), einprozess.ThreadWeiche(None))
        with patch.object(sys, "stdout", weichen[0]), patch.object(sys, "stderr", weichen[1]):
            def kern():
                print("Ergebnis")
                print("Fehler: x", file=sys.stderr)
                return 0
            prozess = einprozess.ThreadProzess(kern, weichen)
            aus, fehler = prozess.communicate(timeout=10)
            self.assertEqual((aus, fehler.strip(), prozess.returncode), ("Ergebnis\n", "Fehler: x", 0))
            self.assertEqual(prozess.poll(), 0)

    def test_eingabe_und_zeitueberschreitung(self):
        import subprocess
        weichen = (einprozess.ThreadWeiche(None), einprozess.ThreadWeiche(None))
        prozess = einprozess.ThreadProzess(lambda text, ausgabe: ausgabe.write(text.upper()) and 0,
                                           weichen, braucht_eingabe=True)
        with self.assertRaises(subprocess.TimeoutExpired):
            prozess.communicate(timeout=0.05)
        self.assertEqual(prozess.communicate(input="abc", timeout=10)[0], "ABC")

    def test_absturz_im_faden_ist_rueckgabecode_eins(self):
        weichen = (einprozess.ThreadWeiche(None), einprozess.ThreadWeiche(None))
        prozess = einprozess.ThreadProzess(Mock(side_effect=RuntimeError), weichen)
        prozess.communicate(timeout=10)
        self.assertEqual(prozess.returncode, 1)

    def test_unbekannter_befehl(self):
        with self.assertRaises(OSError):
            einprozess.thread_popen_fabrik((None, None))(["xyz"])

    def test_zeilen_ein_und_ausgang(self):
        eingang = einprozess.ZeilenEingang()
        eingang.zeile_senden("START")
        eingang.schliessen()
        self.assertEqual((eingang.readline(4096), eingang.readline(4096)), ("START\n", ""))
        q = __import__("queue").Queue()
        ausgang = einprozess.ZeilenAusgang(q)
        ausgang.write("START\tx\nFERT")
        ausgang.write("IG\n")
        self.assertEqual([q.get_nowait(), q.get_nowait()], ["START\tx", "FERTIG"])


class SteuerungHakenTest(unittest.TestCase):
    """Die neuen Haken der gemeinsamen Steuerlogik ändern das Linux-Verhalten nicht."""

    def test_terminal_pruefer_ersetzt_xdotool(self):
        fenster = Mock(side_effect=AssertionError("xdotool"))
        s = lauf.Steuerung(Mock(), Mock(), fenster=fenster, terminal=lambda: True)
        self.assertTrue(s.ist_terminal())
        fenster.assert_not_called()

    def test_ohne_pruefer_bleibt_xdotool(self):
        fenster = Mock(side_effect=OSError("kein xdotool"))
        s = lauf.Steuerung(Mock(), Mock(), fenster=fenster)
        self.assertFalse(s.ist_terminal())
        self.assertTrue(fenster.called)

    def test_fehler_ansagen_standardmaessig_aus(self):
        hinweis = Mock()
        s = lauf.Steuerung(Mock(), Mock(), hinweis=hinweis)
        s.kern_fehler_ansagen("Fehler: x\n")
        hinweis.assert_not_called()


class AusTest(unittest.TestCase):
    def test_laeuft_nicht(self):
        with tempfile.TemporaryDirectory() as ordner:
            ansagen = []
            api = mutex_api()
            self.assertEqual(einprozess.aus(ordner, Einzelstart(api=api), ansagen.append,
                                            warten=lambda s: None), 0)
            self.assertEqual(ansagen, ["Diktator läuft nicht."])
            self.assertFalse((Path(ordner) / einprozess.STOPP_DATEI).exists())

    def test_laufender_beendet_sich_nach_stopp_datei(self):
        with tempfile.TemporaryDirectory() as ordner:
            api = mutex_api()
            laufender = Einzelstart(api=api)
            laufender.belegen()
            beendet = []

            def warten(_s):
                if (Path(ordner) / einprozess.STOPP_DATEI).exists():
                    laufender.freigeben()
                    beendet.append(True)
            self.assertEqual(einprozess.aus(ordner, Einzelstart(api=api), Mock(), warten=warten), 0)
            self.assertTrue(beendet)

    def test_reagiert_nicht_dann_harter_abschluss_ueber_pid(self):
        with tempfile.TemporaryDirectory() as ordner:
            api = mutex_api()
            Einzelstart(api=api).belegen()
            (Path(ordner) / einprozess.PID_DATEI).write_text("4242")
            kill = Mock()
            self.assertEqual(einprozess.aus(ordner, Einzelstart(api=api), Mock(), kill,
                                            lambda s: None, frist=0.0), 0)
            kill.assert_called_once_with(4242, 15)

    def test_ohne_pid_wird_der_fehler_angesagt(self):
        with tempfile.TemporaryDirectory() as ordner:
            api = mutex_api()
            Einzelstart(api=api).belegen()
            ansagen = []
            self.assertEqual(einprozess.aus(ordner, Einzelstart(api=api), ansagen.append, Mock(),
                                            lambda s: None, frist=0.0), 1)
            self.assertEqual(ansagen, ["Der Diktator ließ sich nicht beenden."])


if __name__ == "__main__":
    unittest.main()
