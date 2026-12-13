from tests import stille  # noqa: F401

import logging
import unittest

from taste import lauf, quelle, zustand
from taste.quelle import AttrappenQuelle, FesteUhr, Herzschlag
from taste.zustand import ANDERE, STRG, UMSCHALT

GEHEIME_KENNUNG = 9876  # darf nirgends im Protokoll stehen


def abspielen(skript, uhr=None):
    uhr = uhr or FesteUhr()
    ausgabe = []
    lauf.laufen(AttrappenQuelle(uhr, skript), zustand.Tastenmaschine(uhr), uhr, ausgabe.append)
    return ausgabe


def druck(zeit, *arten):
    return [(zeit, art, True) for art in arten]


def los(zeit, *arten):
    return [(zeit, art, False) for art in arten]


class ZustandsProtokollTest(unittest.TestCase):
    def test_wechsel_werden_einmal_geloggt(self):
        skript = druck(0.0, STRG, UMSCHALT) + los(1.0, STRG, UMSCHALT)
        with self.assertLogs("diktat2.taste.zustand", logging.INFO) as mitschnitt:
            ausgabe = abspielen(skript)
        self.assertEqual(ausgabe, ["START", "STOPP"])
        zeilen = [z for z in mitschnitt.output if "Taste:" in z and "->" in z]
        self.assertEqual(len(zeilen), 3)
        for zeile, erwartet in zip(zeilen, [
                "bereit -> gedrückt (wartet)", "gedrückt (wartet) -> gedrückt (hält)",
                "gedrückt (hält) -> bereit"]):
            self.assertIn(erwartet, zeile)
        self.assertIn("Grund:", zeilen[0])
        self.assertIn("t=", zeilen[0])

    def test_sperre_wird_mit_grund_geloggt(self):
        skript = (druck(0.0, STRG, UMSCHALT) + [(0.5, ANDERE, True, GEHEIME_KENNUNG)]
                  + [(0.6, ANDERE, False, GEHEIME_KENNUNG)] + los(2.0, STRG, UMSCHALT))
        with self.assertLogs("diktat2.taste.zustand", logging.INFO) as mitschnitt:
            abspielen(skript)
        text = "\n".join(mitschnitt.output)
        self.assertIn("gedrückt (hält) -> gesperrt", text)
        self.assertIn("andere Taste", text)
        self.assertIn("gesperrt -> bereit", text)

    def test_kein_tastenname_und_kein_code_im_protokoll(self):
        skript = (druck(0.0, STRG, UMSCHALT) + [(0.5, ANDERE, True, GEHEIME_KENNUNG)]
                  + los(2.0, STRG, UMSCHALT) + [(2.5, ANDERE, False, GEHEIME_KENNUNG)])
        uhr = FesteUhr()
        maschine = zustand.Tastenmaschine(uhr)
        beat = Herzschlag(uhr=uhr, zustand=zustand.aktueller_zustand)
        with self.assertLogs("diktat2.taste", logging.DEBUG) as mitschnitt:
            lauf.laufen(AttrappenQuelle(uhr, skript), maschine, uhr, lambda _z: None)
            uhr.jetzt += 100
            beat.takt()
        text = "\n".join(mitschnitt.output)
        self.assertNotIn(str(GEHEIME_KENNUNG), text)
        eigene = "\n".join(z for z in mitschnitt.output if "taste.lauf" not in z).lower()
        for verboten in ("control", "shift", "return", "escape", "keycode", "keysym",
                         "strg", "umschalt", "ctrl"):
            self.assertNotIn(verboten, eigene)

    def test_haengender_zustand_warnt_einmal(self):
        uhr = FesteUhr()
        maschine = zustand.Tastenmaschine(uhr)
        maschine.taste(STRG, True, 1)
        maschine.taste(UMSCHALT, True, 2)
        maschine.taste(ANDERE, True, GEHEIME_KENNUNG)
        self.assertEqual(maschine._phase, "gesperrt")
        with self.assertLogs("diktat2.taste.zustand", logging.WARNING) as mitschnitt:
            uhr.jetzt += zustand.HAENGT_NACH - 1
            zustand.haengen_pruefen()
            uhr.jetzt += 2
            zustand.haengen_pruefen()
            zustand.haengen_pruefen()
        warnungen = [z for z in mitschnitt.output if z.startswith("WARNING")]
        self.assertEqual(len(warnungen), 1)
        self.assertIn("gesperrt", warnungen[0])
        self.assertIn("andere Tasten 1", warnungen[0])
        self.assertIn("Kombination 2", warnungen[0])
        self.assertNotIn(str(GEHEIME_KENNUNG), warnungen[0])

    def test_bereit_warnt_nie(self):
        uhr = FesteUhr()
        zustand.Tastenmaschine(uhr)
        uhr.jetzt += 1000
        with self.assertNoLogs("diktat2.taste.zustand", logging.WARNING):
            zustand.haengen_pruefen()

    def test_verhalten_unveraendert(self):
        skript = (druck(0.0, STRG, UMSCHALT) + los(0.1, STRG, UMSCHALT)
                  + druck(0.3, STRG, UMSCHALT) + los(0.4, STRG, UMSCHALT))
        self.assertEqual(abspielen(skript), ["UMSCHALTEN"])


class HerzschlagTest(unittest.TestCase):
    def neu(self, zustand_text="bereit, gehaltene Tasten der Kombination 0, andere Tasten 0"):
        uhr = FesteUhr()
        beat = Herzschlag(uhr=uhr, zustand=lambda: zustand_text, pruefen=lambda: None)
        return uhr, beat

    def test_null_ereignisse_werden_trotzdem_geschrieben(self):
        uhr, beat = self.neu()
        with self.assertLogs("diktat2.taste.quelle", logging.INFO) as mitschnitt:
            uhr.jetzt = 59
            beat.takt()
            uhr.jetzt = 60
            beat.takt()
        self.assertEqual(len(mitschnitt.output), 1)
        self.assertIn("Tasten-Herzschlag: 0 Ereignisse in 60 s, Zustand=bereit", mitschnitt.output[0])

    def test_gleicher_herzschlag_nur_alle_zehn_minuten(self):
        uhr, beat = self.neu()
        with self.assertLogs("diktat2.taste.quelle", logging.INFO) as mitschnitt:
            for minute in range(1, 12):
                uhr.jetzt = minute * 60.0
                beat.takt()
        # Minute 1 schreibt; danach gleich und unter 10 min Abstand; Minute 11 nach 600 s.
        self.assertEqual(len(mitschnitt.output), 2)

    def test_ereignisse_oder_zustandsaenderung_schreiben_jede_minute(self):
        uhr, beat = self.neu()
        with self.assertLogs("diktat2.taste.quelle", logging.INFO) as mitschnitt:
            uhr.jetzt = 60
            beat.takt()
            beat.zaehlen()
            beat.zaehlen()
            uhr.jetzt = 120
            beat.takt()
        self.assertEqual(len(mitschnitt.output), 2)
        self.assertIn("2 Ereignisse in 60 s", mitschnitt.output[1])

    def test_wartezeit_ist_begrenzt(self):
        uhr, beat = self.neu()
        self.assertLessEqual(beat.wartezeit(), Herzschlag.PRUEFTAKT)
        uhr.jetzt = 58
        self.assertAlmostEqual(beat.wartezeit(), 2.0)
        uhr.jetzt = 70
        self.assertEqual(beat.wartezeit(), 0.0)

    def test_fehler_im_herzschlag_stoert_nicht(self):
        uhr = FesteUhr()

        def kaputt():
            raise RuntimeError("kaputt")

        beat = Herzschlag(uhr=uhr, zustand=kaputt, pruefen=lambda: None)
        uhr.jetzt = 61
        with self.assertLogs("diktat2.taste.quelle", logging.ERROR):
            beat.takt()
        beat2 = Herzschlag(uhr=uhr, zustand=lambda: "x", pruefen=kaputt)
        with self.assertLogs("diktat2.taste.quelle", logging.ERROR):
            beat2.takt()

    def test_zustandstext_ohne_maschine_und_mit_maschine(self):
        uhr = FesteUhr()
        maschine = zustand.Tastenmaschine(uhr)
        self.assertTrue(zustand.aktueller_zustand().startswith("bereit"))
        maschine.taste(STRG, True, 1)
        self.assertIn("Kombination 1", zustand.aktueller_zustand())
        self.assertTrue(hasattr(quelle, "Herzschlag"))


def abgleich_abspielen(skript, wirklich, uhr=None, abfrage=None):
    """Skript über die Abgleich-Hülle abspielen; `wirklich` ist der echte Tastaturzustand."""
    uhr = uhr or FesteUhr()
    maschine = zustand.Tastenmaschine(uhr)
    abgleich = quelle.Abgleich(abfrage or (lambda: set(wirklich)), maschine, uhr)
    innen = AttrappenQuelle(uhr, skript)
    huelle = quelle.AbgleichQuelle(innen.ereignis, abgleich)
    ausgabe = []
    lauf.laufen(huelle, maschine, uhr, ausgabe.append)
    return ausgabe, maschine


HAENGT_A, HAENGT_B = 111, 222


class AbgleichTest(unittest.TestCase):
    haengend = [(0.0, ANDERE, True, HAENGT_A), (0.1, ANDERE, True, HAENGT_B)]

    def test_haengende_tasten_werden_bereinigt_und_start_kommt(self):
        skript = self.haengend + druck(10.0, STRG, UMSCHALT) + los(11.0, STRG, UMSCHALT)
        with self.assertLogs("diktat2.taste.zustand", logging.INFO) as mitschnitt:
            ausgabe, maschine = abgleich_abspielen(skript, wirklich=set())
        self.assertEqual(ausgabe, ["START", "STOPP"])
        self.assertEqual(maschine.fremde_anzahl(), 0)
        self.assertIn("Taste: Abgleich, 2 hängende Tasten bereinigt", "\n".join(mitschnitt.output))

    def test_ohne_abgleich_bleibt_die_sperre(self):
        skript = self.haengend + druck(10.0, STRG, UMSCHALT) + los(11.0, STRG, UMSCHALT)
        self.assertEqual(abspielen(skript), [])

    def test_wirklich_gehaltene_fremde_taste_bleibt_und_sperrt(self):
        skript = self.haengend + druck(10.0, STRG, UMSCHALT) + los(11.0, STRG, UMSCHALT)
        ausgabe, maschine = abgleich_abspielen(skript, wirklich={HAENGT_A, HAENGT_B})
        self.assertEqual(ausgabe, [])
        self.assertEqual(maschine.fremde_anzahl(), 2)

    def test_teilweise_wirklichkeit_bereinigt_nur_die_haengende(self):
        uhr = FesteUhr()
        maschine = zustand.Tastenmaschine(uhr)
        maschine.taste(ANDERE, True, HAENGT_A)
        maschine.taste(ANDERE, True, HAENGT_B)
        self.assertEqual(maschine.abgleichen({HAENGT_B}), 1)
        self.assertEqual(maschine.fremde_anzahl(), 1)

    def test_periodischer_abgleich_ohne_ereignisse(self):
        uhr = FesteUhr()
        maschine = zustand.Tastenmaschine(uhr)
        maschine.taste(ANDERE, True, HAENGT_A)
        abgleich = quelle.Abgleich(lambda: set(), maschine, uhr)
        self.assertEqual(abgleich.frist(None), quelle.Abgleich.TAKT)
        self.assertEqual(abgleich.frist(0.25), 0.25)
        uhr.jetzt = 5.0
        abgleich.takt()
        self.assertEqual(maschine.fremde_anzahl(), 0)
        self.assertIsNone(abgleich.frist(None))

    def test_ohne_fremde_tasten_keine_abfrage_und_keine_zusatzfrist(self):
        uhr = FesteUhr()
        maschine = zustand.Tastenmaschine(uhr)
        aufrufe = []
        abgleich = quelle.Abgleich(lambda: aufrufe.append(1) or set(), maschine, uhr)
        abgleich.vor_start()
        uhr.jetzt = 100
        abgleich.takt()
        self.assertEqual(aufrufe, [])
        self.assertIsNone(abgleich.frist(None))

    def test_abfragefehler_warnt_einmal_und_verhaelt_sich_wie_vorher(self):
        def kaputt():
            raise RuntimeError("Verbindung weg Control_L")

        skript = (self.haengend + druck(10.0, STRG, UMSCHALT) + los(11.0, STRG, UMSCHALT)
                  + druck(20.0, STRG, UMSCHALT) + los(21.0, STRG, UMSCHALT))
        with self.assertLogs("diktat2.taste.quelle", logging.WARNING) as mitschnitt:
            ausgabe, maschine = abgleich_abspielen(skript, wirklich=set(), abfrage=kaputt)
        self.assertEqual(ausgabe, [])
        self.assertEqual(maschine.fremde_anzahl(), 2)
        warnungen = [z for z in mitschnitt.output if z.startswith("WARNING")]
        self.assertEqual(len(warnungen), 1)
        self.assertNotIn("Control_L", warnungen[0])

    def test_keine_tastennamen_im_protokoll(self):
        skript = self.haengend + druck(10.0, STRG, UMSCHALT) + los(11.0, STRG, UMSCHALT)
        with self.assertLogs("diktat2.taste", logging.DEBUG) as mitschnitt:
            abgleich_abspielen(skript, wirklich=set())
            quelle.Abgleich(lambda: 1 / 0, zustand.Tastenmaschine(FesteUhr()),
                            FesteUhr())._abgleichen()
        text = "\n".join(z for z in mitschnitt.output if "taste.lauf" not in z).lower()
        self.assertNotIn(str(HAENGT_A), text)
        self.assertNotIn(str(HAENGT_B), text)
        for verboten in ("control", "shift", "return", "escape", "keycode", "keysym",
                         "strg", "umschalt", "ctrl"):
            self.assertNotIn(verboten, text)

    def test_keymap_zu_kennungen(self):
        karte = [0] * 32
        karte[0] = 0b00000010
        karte[3] = 0b10000000
        self.assertEqual(quelle.keymap_zu_kennungen(karte), {1, 31})


if __name__ == "__main__":
    unittest.main()
