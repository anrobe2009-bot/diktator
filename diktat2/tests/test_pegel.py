from tests import stille  # noqa: F401

import unittest

import numpy as np

from kern import erkennen


def sprache(spitze, sekunden=2.0):
    t = np.arange(int(16000 * sekunden)) / 16000
    return (spitze * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


class PegelTest(unittest.TestCase):
    def test_leise_wird_auf_0_7_angehoben(self):
        neu, db = erkennen.pegel_normalisieren(sprache(0.15))
        self.assertAlmostEqual(float(np.max(np.abs(neu))), 0.7, places=2)
        self.assertGreater(db, 0)

    def test_verstaerkung_hoechstens_18_db(self):
        neu, db = erkennen.pegel_normalisieren(sprache(0.04))
        self.assertAlmostEqual(db, 18.0, places=3)
        self.assertLess(float(np.max(np.abs(neu))), 0.7)

    def test_normaler_pegel_bleibt_unveraendert(self):
        daten = sprache(0.5)
        neu, db = erkennen.pegel_normalisieren(daten)
        self.assertEqual(db, 0.0)
        self.assertTrue(np.array_equal(neu, daten))

    def test_rauschen_wird_nicht_verstaerkt(self):
        daten = sprache(0.004)
        neu, db = erkennen.pegel_normalisieren(daten)
        self.assertEqual(db, 0.0)
        self.assertTrue(np.array_equal(neu, daten))

    def test_nie_ueber_begrenzer(self):
        daten = sprache(0.2)
        daten[10] = 0.29
        neu, _ = erkennen.pegel_normalisieren(daten)
        self.assertLessEqual(float(np.max(np.abs(neu))), erkennen.BEGRENZER)

    def test_leer(self):
        neu, db = erkennen.pegel_normalisieren(np.zeros(0, dtype=np.float32))
        self.assertEqual(db, 0.0)

    def test_protokoll_ohne_text(self):
        with self.assertLogs("diktat2.erkennen", "INFO") as log:
            erkennen.pegel_normalisieren(sprache(0.1))
        self.assertIn("Verstärkung", log.output[0])


if __name__ == "__main__":
    unittest.main()
