"""Startschritte: Zeitgrenze mit Ansage, Gesamtfrist, Anbindung an den Einprozess."""

from tests import stille  # noqa: F401

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from kern import paketpruefung, paketstart, startschritte
from kern.startschritte import StartFehler, Startablauf
from plattform.einzelstart import Einzelstart
from steuern import einprozess
from tests.test_einprozess import SkriptQuelle, TonAttrappe, mutex_api


class AblaufTest(unittest.TestCase):
    def setUp(self):
        self.ansagen = []

    def test_schneller_schritt_liefert_ergebnis_ohne_ansage(self):
        ablauf = Startablauf(self.ansagen.append)
        self.assertEqual(ablauf.ausfuehren("a", lambda abbruch: 42, 5, "Fehler"), 42)
        self.assertEqual(self.ansagen, [])

    def test_frist_ueberschritten_sagt_fehlertext_und_bricht_ab(self):
        gesehen = threading.Event()

        def haengt(abbruch):
            while not abbruch():
                time.sleep(0.005)
            gesehen.set()

        ablauf = Startablauf(self.ansagen.append, hinweis_nach=99)
        with self.assertRaises(StartFehler):
            ablauf.ausfuehren("haengt", haengt, 0.1, "Der Schritt dauert zu lange.")
        self.assertEqual(self.ansagen, ["Der Schritt dauert zu lange."])
        self.assertTrue(gesehen.wait(2), "Der Schritt bekommt das Abbruchsignal")

    def test_langsamer_schritt_bekommt_einmal_einen_hinweis(self):
        ablauf = Startablauf(self.ansagen.append, hinweis_nach=0.05)
        ablauf.ausfuehren("a", lambda abbruch: time.sleep(0.2), 5, "Fehler")
        ablauf.ausfuehren("b", lambda abbruch: time.sleep(0.2), 5, "Fehler")
        self.assertEqual(self.ansagen, [startschritte.HINWEIS_TEXT])

    def test_gesamtfrist_begrenzt_spaetere_schritte(self):
        ablauf = Startablauf(self.ansagen.append, gesamtfrist=0.15, hinweis_nach=99)
        with self.assertRaises(StartFehler):
            ablauf.ausfuehren("a", lambda abbruch: time.sleep(0.6), 30, "Zu langsam.")
        self.assertEqual(self.ansagen, ["Zu langsam."])
        with self.assertRaises(StartFehler):                    # Rest ist aufgebraucht
            ablauf.ausfuehren("b", lambda abbruch: time.sleep(0.6), 30, "Wieder zu langsam.")

    def test_gesamtfrist_ist_hoechstens_60_sekunden(self):
        self.assertLessEqual(startschritte.GESAMTFRIST, 60.0)
        self.assertLessEqual(paketstart.FRIST_PRUEFUNG + paketstart.FRIST_LADEN, 70.0)

    def test_fehler_im_schritt_geht_unveraendert_weiter(self):
        ablauf = Startablauf(self.ansagen.append)
        with self.assertRaises(KeyError):
            ablauf.ausfuehren("a", lambda abbruch: {}["x"], 5, "Fehler")
        self.assertEqual(self.ansagen, [])


class PaketstartTest(unittest.TestCase):
    def setUp(self):
        self.ansagen = []
        self.ablauf = Startablauf(self.ansagen.append)

    def test_ohne_paket_geschieht_nichts(self):
        with patch.object(paketpruefung, "ist_paket", return_value=False), \
                patch.object(paketpruefung, "pruefen") as pruefen:
            paketstart.vorstart(self.ablauf)
        pruefen.assert_not_called()

    def test_modell_fehlt_wirft_klartext(self):
        with patch.object(paketpruefung, "ist_paket", return_value=True), \
                tempfile.TemporaryDirectory() as ordner, \
                patch.dict("os.environ", {"DIKTAT2_MODELL_ORDNER": ordner}):
            with self.assertRaises(paketpruefung.PaketFehler) as f:
                paketstart.vorstart(self.ablauf)
        self.assertEqual(str(f.exception),
                         "Das Spracherkennungsmodell fehlt. Bitte Diktator neu installieren.")

    def test_ladezeit_ueberschritten_wird_angesagt(self):
        with patch.object(paketpruefung, "ist_paket", return_value=True), \
                patch.object(paketpruefung, "pruefen"), \
                patch.object(paketstart.erkennen, "modell_laden",
                             side_effect=lambda name: time.sleep(0.6)), \
                patch.object(paketstart, "FRIST_LADEN", 0.1):
            ablauf = Startablauf(self.ansagen.append, hinweis_nach=99)
            with self.assertRaises(StartFehler):
                paketstart.vorstart(ablauf)
        self.assertEqual(self.ansagen, [paketstart.TEXT_LADEN_ZEIT])

    def test_modell_nicht_ladbar_sagt_den_namen(self):
        def laden(name):
            raise paketstart.erkennen.ModellFehlt("x")
        with patch.object(paketpruefung, "ist_paket", return_value=True), \
                patch.object(paketpruefung, "pruefen"), \
                patch.object(paketstart.erkennen, "modell_laden", side_effect=laden):
            with self.assertRaises(paketpruefung.PaketFehler) as f:
                paketstart.vorstart(self.ablauf)
        self.assertIn("lässt sich nicht laden", str(f.exception))

    def test_alles_in_ordnung(self):
        with patch.object(paketpruefung, "ist_paket", return_value=True), \
                patch.object(paketpruefung, "pruefen") as pruefen, \
                patch.object(paketstart.erkennen, "modell_laden") as laden:
            paketstart.vorstart(self.ablauf)
        pruefen.assert_called_once()
        laden.assert_called_once()
        self.assertEqual(self.ansagen, [])


class EinprozessStartTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ordner = Path(temp.name)
        self.weichen = (einprozess.ThreadWeiche(sys.stdout), einprozess.ThreadWeiche(sys.stderr))
        for name, weiche in (("stdout", self.weichen[0]), ("stderr", self.weichen[1])):
            muster = patch.object(sys, name, weiche)
            muster.start()
            self.addCleanup(muster.stop)
        self.ansagen, self.bereit, self.ton = [], [], TonAttrappe()

    def bauen(self, quelle_fabrik, vorstart=None, ton=None):
        return einprozess.Einprozess(
            quelle_fabrik, lambda: ton or self.ton, self.ansagen.append, ordner=self.ordner,
            einzelstart=Einzelstart(api=mutex_api()), terminal=lambda: False,
            weichen=self.weichen, vorstart=vorstart, bereit_melden=self.bereit.append)

    def stopp_bald(self):
        def lauf():
            time.sleep(0.4)
            (self.ordner / einprozess.STOPP_DATEI).touch()
        threading.Thread(target=lauf, daemon=True).start()

    def test_modellfehler_wird_angesagt_und_taste_startet_nicht(self):
        def vorstart(ablauf):
            raise paketpruefung.PaketFehler(paketpruefung.TEXT_FEHLT)
        gebaut = []
        ergebnis = self.bauen(lambda: gebaut.append(1), vorstart).laufen()
        self.assertEqual(ergebnis, einprozess.FEHLER)
        self.assertEqual(self.ansagen, [paketpruefung.TEXT_FEHLT])
        self.assertEqual(gebaut, [])
        self.assertEqual(self.bereit, [])
        self.assertEqual(len(self.ton.toene), 1)       # Fehlerton, keine neuen Töne

    def test_startfrist_der_taste_wird_angesagt(self):
        def langsam():
            time.sleep(0.6)
            return SkriptQuelle([])
        with patch.object(einprozess, "Startablauf",
                          lambda ansage: Startablauf(ansage, hinweis_nach=99)), \
                patch.object(Startablauf, "ausfuehren", autospec=True,
                             side_effect=lambda s, n, f, fr, t, o=Startablauf.ausfuehren:
                             o(s, n, f, 0.1 if n == "taste" else fr, t)):
            ergebnis = self.bauen(langsam).laufen()
        self.assertEqual(ergebnis, einprozess.FEHLER)
        self.assertEqual(self.ansagen,
                         ["Die Tastenüberwachung startet nicht. Bitte Diktator neu starten."])

    def test_bereit_erst_mit_bedienhinweis_dann_kurz(self):
        for erwartet in (einprozess.BEREIT_ERST, einprozess.BEREIT_KURZ):
            self.stopp_bald()
            self.assertEqual(self.bauen(lambda: SkriptQuelle([])).laufen(), einprozess.ERFOLG)
            self.assertEqual(self.bereit[-1], erwartet)
        self.assertIn("Strg und Umschalt halten und sprechen", einprozess.BEREIT_ERST)

    def test_vorstart_laeuft_vor_der_taste(self):
        reihenfolge = []
        self.stopp_bald()
        self.bauen(lambda: reihenfolge.append("taste") or SkriptQuelle([]),
                   lambda ablauf: reihenfolge.append("vorstart")).laufen()
        self.assertEqual(reihenfolge, ["vorstart", "taste"])


if __name__ == "__main__":
    unittest.main()
