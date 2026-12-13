"""Echtlauf: Wortfehlerrate mit dem echten Modell; nur mit DIKTAT2_ECHT=1.

Aufruf (Speichergrenze der Weiche beachten: turbo und medium brauchen etwa 1,6 GB,
dort DIKTAT2_ECHT_MODELL=small, sonst ohne Weiche):
DIKTAT2_ECHT=1 DIKTAT2_ECHT_MODELL=turbo python3 -m unittest tests.echt_genauigkeit
"""

from tests import stille  # noqa: F401

import logging
import os
import unittest

from kern import erkennen
from tests import wer
from tests.test_genauigkeit import DATEN, GRENZEN, saetze

logger = logging.getLogger("diktat2.test.echt_genauigkeit")


@unittest.skipUnless(os.environ.get("DIKTAT2_ECHT") == "1", "nur mit DIKTAT2_ECHT=1")
class EchtGenauigkeitTest(unittest.TestCase):
    def test_wortfehlerrate_unter_der_grenze(self):
        name = os.environ.get("DIKTAT2_ECHT_MODELL", erkennen.MODELLNAME)
        modell = erkennen.modell_laden(name)  # ausschließlich lokal
        paare = []
        for nummer, satz in enumerate(saetze()):
            try:
                text = erkennen.erkennen(DATEN / f"s{nummer:02d}.wav", modell=modell,
                                         modellname=name)
            except erkennen.LeereAufnahme:
                text = ""
            paare.append((wer.ziffernform(satz), text))
        ergebnis = wer.rate(paare)
        logger.info("WER Modell=%s: %.1f %% (Grenze %.1f %%)", name, ergebnis, GRENZEN[name])
        ausgabe = os.environ.get("DIKTAT2_ECHT_AUSGABE")
        if ausgabe:  # nur das Ergebnis (Modell und Rate), nie Text
            with open(ausgabe, "a", encoding="utf-8") as datei:
                datei.write(f"{name} {ergebnis:.1f}\n")
        self.assertLessEqual(ergebnis, GRENZEN[name])


if __name__ == "__main__":
    unittest.main()
