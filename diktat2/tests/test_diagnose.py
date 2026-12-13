from tests import stille  # noqa: F401

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from kern import diagnose
from tests.attrappen import TON, wav_schreiben


class DiagnoseTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="diagnose-test-")
        self.addCleanup(t.cleanup)
        self.ordner = Path(t.name)
        self.wav = self.ordner / "a.wav"
        wav_schreiben(self.wav, TON)
        self.einst = self.ordner / "einstellungen.json"
        self.ziel = self.ordner / "ziel"

    def test_standard_aus_schreibt_nichts(self):
        self.einst.write_text(json.dumps({"modell": "small"}))
        self.assertFalse(diagnose.sichern(self.wav, "text", self.einst, self.ziel))
        self.assertFalse(self.ziel.exists())
        self.assertFalse(diagnose.sichern(self.wav, "text", self.ordner / "fehlt", self.ziel))

    def test_an_speichert_wav_und_rohtext_privat(self):
        self.einst.write_text(json.dumps({"diagnose": True}))
        self.assertTrue(diagnose.sichern(self.wav, "hallo", self.einst, self.ziel))
        txt = next(self.ziel.glob("*.txt"))
        self.assertEqual(txt.read_text().strip(), "hallo")
        self.assertEqual(os.stat(txt).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(self.ziel).st_mode & 0o777, 0o700)

    def test_nur_fuenf_und_nichts_aelter_als_24_stunden(self):
        self.ziel.mkdir()
        jetzt = time.time()
        for i in range(8):
            w = self.ziel / f"{i}.wav"
            wav_schreiben(w, TON)
            w.with_suffix(".txt").write_text("x")
            os.utime(w, (jetzt - i * 3600 * 4,) * 2)
        diagnose.aufraeumen(self.ziel, jetzt)
        self.assertEqual(sorted(p.name for p in self.ziel.glob("*.wav")),
                         ["0.wav", "1.wav", "2.wav", "3.wav", "4.wav"][:5 - 0])
        self.assertEqual(len(list(self.ziel.glob("*.txt"))), 5)

    def test_fehler_stoert_nicht(self):
        self.einst.write_text(json.dumps({"diagnose": True}))
        self.assertFalse(diagnose.sichern(self.ordner / "fehlt.wav", "t", self.einst, self.ziel))


if __name__ == "__main__":
    unittest.main()
