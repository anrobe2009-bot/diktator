"""Auswertung der Tonmessung mit künstlichen Aufnahmen, ganz ohne Audiogerät."""

from tests import stille  # noqa: F401

import unittest
from unittest.mock import patch

import numpy as np

from ton import klang
from tools import tonmessung


def aufnahme(ton, vor=0.2, nach=0.2, faktor=1.0):
    stille_vor = np.zeros(int(vor * klang.ABTASTRATE))
    stille_nach = np.zeros(int(nach * klang.ABTASTRATE))
    return np.concatenate([stille_vor, np.asarray(ton, dtype=float) * faktor / 32768.0,
                           stille_nach])


class AuswertungTest(unittest.TestCase):
    def setUp(self):
        self.start = klang.werte_start()
        self.ende = klang.werte_fertig()

    def test_sauberer_ton_hat_sollwerte(self):
        werte = tonmessung.auswerten(aufnahme(self.start), self.start)
        self.assertAlmostEqual(werte["spitze_db"], werte["soll_spitze_db"], delta=0.1)
        self.assertEqual(werte["aussetzer"], 0)
        self.assertLess(werte["anfang_fehlt_ms"], 1.0)
        self.assertAlmostEqual(werte["onset_ms"], 200, delta=2)
        self.assertLess(werte["thd_n_db"], -60)

    def test_leiserer_ton_wird_in_db_erkannt(self):
        laut = tonmessung.auswerten(aufnahme(self.start), self.start)
        leise = tonmessung.auswerten(aufnahme(self.start, faktor=0.5), self.start)
        self.assertAlmostEqual(laut["rms_db"] - leise["rms_db"], 6.02, delta=0.2)

    def test_abgeschnittener_anfang_wird_gemeldet(self):
        kurz = self.start[len(self.start) // 4:]
        werte = tonmessung.auswerten(aufnahme(kurz), self.start)
        self.assertGreater(werte["anfang_fehlt_ms"], 40)

    def test_aussetzer_werden_gezaehlt(self):
        kaputt = np.array(self.start, dtype=float)
        mitte = len(kaputt) // 2
        kaputt[mitte:mitte + 96] = 0  # 2 ms Stille mitten im Ton
        werte = tonmessung.auswerten(aufnahme(kaputt), self.start)
        self.assertGreaterEqual(werte["aussetzer"], 1)

    def test_verzerrung_wird_erkannt(self):
        verzerrt = np.clip(np.array(self.ende, dtype=float) * 3, -0.4 * 32767, 0.4 * 32767)
        sauber = tonmessung.auswerten(aufnahme(self.ende), self.ende)
        schlecht = tonmessung.auswerten(aufnahme(verzerrt), self.ende)
        self.assertGreater(schlecht["thd_n_db"], sauber["thd_n_db"] + 20)

    def test_rauschen_vor_dem_ton(self):
        x = aufnahme(self.start)
        x[:8000] += np.random.default_rng(1).normal(0, 0.001, 8000)
        werte = tonmessung.auswerten(x, self.start)
        self.assertGreater(werte["rauschen_db"], -70)
        self.assertLess(werte["rauschen_db"], -50)

    def test_klick_nach_dem_ton_ist_eine_stoerung_und_verfaelscht_den_ton_nicht(self):
        x = aufnahme(self.start, nach=0.4)
        x[-6000] = 0.03  # Klick 125 ms vor dem Ende, außerhalb des Tons
        werte = tonmessung.auswerten(x, self.start)
        self.assertEqual(werte["stoerungen"], 1)
        self.assertGreater(werte["stoerung_db"], -35)
        self.assertLess(werte["laenge_ms"], 210)
        self.assertEqual(werte["aussetzer"], 0)
        sauber = tonmessung.auswerten(aufnahme(self.start), self.start)
        self.assertEqual(sauber["stoerungen"], 0)

    def test_ausklang_und_endsprung_werden_gemessen(self):
        lang = klang.sinus(klang.START_HZ, klang.START_DAUER, 0.4, lang_ausklingen=True)
        sanft = tonmessung.auswerten(aufnahme(lang), lang)
        self.assertGreater(sanft["ausklang_ms"], 20)       # 50-ms-Hann-Ausblendung
        standard = tonmessung.auswerten(aufnahme(self.start), self.start)
        self.assertLess(standard["ausklang_ms"], 12)        # abgenommener Standard: 15-ms-Kante
        self.assertLess(sanft["endsprung"], 0.05)
        t = np.arange(7200) / klang.ABTASTRATE
        hart = 12000 * np.sin(2 * np.pi * 1000 * (t + 0.00025))   # 150 ms, ohne Ausblendung
        w = tonmessung.auswerten(aufnahme(hart), self.start)
        self.assertLess(w["ausklang_ms"], sanft["ausklang_ms"] / 2)
        self.assertGreater(w["endsprung"], 0.2)

    def test_stille_aufnahme_ist_kein_signal(self):
        werte = tonmessung.auswerten(np.zeros(48000), self.start)
        self.assertIsNone(werte["onset_ms"])
        self.assertGreater(werte["anfang_fehlt_ms"], 100)

    def test_start_nicht_leiser_als_ende_auf_dem_papier(self):
        s = tonmessung.auswerten(aufnahme(self.start), self.start)
        e = tonmessung.auswerten(aufnahme(self.ende), self.ende)
        self.assertGreaterEqual(s["rms_db"], e["rms_db"] - 1.0)

    def test_tabelle_und_ohne_ausgang_keine_messung(self):
        w = tonmessung.auswerten(aufnahme(self.start), self.start)
        w["verzug_ms"] = 10.0
        text = tonmessung.tabelle({("START", "kalt"): [w], ("ENDE", "warm"): [w]})
        self.assertIn("START", text)
        self.assertIn("ENDE", text)
        with patch.object(tonmessung, "standard_ausgang", return_value=None), \
                patch("builtins.print") as ausgabe:
            self.assertEqual(tonmessung.messen(1, 0), 2)
        self.assertIn("NICHT GEMESSEN", ausgabe.call_args[0][0])


class PlayerBefehlTest(unittest.TestCase):
    """pw-play liest Mono von stdin sonst als Stereo (doppelte Frequenz, halbe Länge)."""

    def test_pw_play_bekommt_mono_ausdruecklich(self):
        from ton import wiedergabe
        import struct
        befehl = wiedergabe.befehl_fuer("pw-play", False)
        self.assertEqual(befehl[-1], "-")
        zahl = befehl.index("--channels")
        self.assertEqual(befehl[zahl + 1], "1")
        kopf = klang.wav_kopf(1000)
        kanaele = struct.unpack("<H", kopf[22:24])[0]
        self.assertEqual(kanaele, 1)  # Kopf und Player-Befehl nennen beide Mono


if __name__ == "__main__":
    unittest.main()
