"""Modellprüfung des Windows-Pakets: vorhanden, Größe, Prüfsumme, Klartext-Ansagen."""

from tests import stille  # noqa: F401

import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from kern import erkennen, paketpruefung

NAME = "faster-whisper-small"


def modell_anlegen(basis, mit_summen=True, inhalt=b"modelldaten"):
    ordner = Path(basis) / NAME
    ordner.mkdir(parents=True)
    dateien = {"model.bin": inhalt * 50, "config.json": b"{}"}
    summen = {}
    for name, daten in dateien.items():
        (ordner / name).write_bytes(daten)
        summen[f"{NAME}/{name}"] = (len(daten), hashlib.sha256(daten).hexdigest())
    if mit_summen:
        (Path(basis) / paketpruefung.PRUEFSUMMEN_NAME).write_text(
            paketpruefung.summen_text(summen, ("Test",)), encoding="utf-8")
    return ordner, summen


class PruefungTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.basis = Path(temp.name)

    def test_vollstaendiges_modell_ist_ok(self):
        ordner, _ = modell_anlegen(self.basis)
        self.assertEqual(paketpruefung.pruefen(basis=self.basis), ordner)

    def test_modell_fehlt_sagt_klartext(self):
        with self.assertRaises(paketpruefung.PaketFehler) as f:
            paketpruefung.pruefen(basis=self.basis)
        self.assertEqual(str(f.exception),
                         "Das Spracherkennungsmodell fehlt. Bitte Diktator neu installieren.")

    def test_modelldatei_fehlt(self):
        ordner, _ = modell_anlegen(self.basis)
        (ordner / "model.bin").unlink()
        with self.assertRaises(paketpruefung.PaketFehler) as f:
            paketpruefung.pruefen(basis=self.basis)
        self.assertIn("fehlt", str(f.exception))

    def test_nebendatei_fehlt(self):
        ordner, _ = modell_anlegen(self.basis)
        (ordner / "config.json").unlink()
        with self.assertRaises(paketpruefung.PaketFehler) as f:
            paketpruefung.pruefen(basis=self.basis)
        self.assertIn("fehlt", str(f.exception))

    def test_falsche_groesse(self):
        ordner, _ = modell_anlegen(self.basis)
        (ordner / "model.bin").write_bytes(b"zu kurz")
        with self.assertRaises(paketpruefung.PaketFehler) as f:
            paketpruefung.pruefen(basis=self.basis)
        self.assertEqual(str(f.exception), paketpruefung.TEXT_DEFEKT)

    def test_falsche_pruefsumme_bei_gleicher_groesse(self):
        ordner, _ = modell_anlegen(self.basis)
        daten = bytearray((ordner / "model.bin").read_bytes())
        daten[0] ^= 0xFF
        (ordner / "model.bin").write_bytes(bytes(daten))
        with self.assertRaises(paketpruefung.PaketFehler) as f:
            paketpruefung.pruefen(basis=self.basis)
        self.assertEqual(str(f.exception), paketpruefung.TEXT_DEFEKT)
        paketpruefung.pruefen(basis=self.basis, mit_summe=False)     # nur Größe: gleiche Länge fällt nicht auf

    def test_pruefsummen_fehlen(self):
        modell_anlegen(self.basis, mit_summen=False)
        with self.assertRaises(paketpruefung.PaketFehler) as f:
            paketpruefung.pruefen(basis=self.basis)
        self.assertEqual(str(f.exception), paketpruefung.TEXT_SUMMEN)

    def test_pruefsummen_kaputt_oder_leer(self):
        modell_anlegen(self.basis)
        datei = self.basis / paketpruefung.PRUEFSUMMEN_NAME
        for text in ("", "# nur Kommentar\n", "zzzz 5 a\n", "abc\n",
                     f"{'0' * 64}  -3  {NAME}/model.bin\n", f"{'0' * 64}  3  ../x\n"):
            datei.write_text(text, encoding="utf-8")
            with self.assertRaises(paketpruefung.PaketFehler, msg=text):
                paketpruefung.pruefen(basis=self.basis)

    def test_summen_ohne_eintrag_fuer_das_modell(self):
        modell_anlegen(self.basis)
        (self.basis / paketpruefung.PRUEFSUMMEN_NAME).write_text(
            f"{'0' * 64}  3  anderes/model.bin\n", encoding="utf-8")
        with self.assertRaises(paketpruefung.PaketFehler):
            paketpruefung.pruefen(basis=self.basis)

    def test_abbruch_waehrend_der_summe(self):
        modell_anlegen(self.basis)
        with self.assertRaises(paketpruefung.PaketFehler):
            paketpruefung.pruefen(basis=self.basis, abbruch=lambda: True)

    def test_summen_roundtrip(self):
        _, summen = modell_anlegen(self.basis)
        self.assertEqual(paketpruefung.summen_lesen(self.basis / paketpruefung.PRUEFSUMMEN_NAME),
                         summen)

    def test_feste_revision_und_sollwerte(self):
        self.assertRegex(paketpruefung.MODELL_REVISION, r"^[0-9a-f]{40}$")
        self.assertIn("model.bin", paketpruefung.MODELL_DATEIEN)
        for groesse, summe in paketpruefung.MODELL_DATEIEN.values():
            self.assertGreater(groesse, 0)
            self.assertRegex(summe, r"^[0-9a-f]{64}$")


class ModellOrdnerTest(unittest.TestCase):
    def test_paketname_wird_gefunden_und_alter_name_hat_vorrang(self):
        with tempfile.TemporaryDirectory() as ordner, \
                patch.dict(os.environ, {"DIKTAT2_MODELL_ORDNER": ordner}):
            modell_anlegen(ordner, mit_summen=False)
            self.assertEqual(erkennen.modell_quelle("small"), str(Path(ordner) / NAME))
            self.assertTrue(erkennen.modell_vorhanden("small"))
            (Path(ordner) / "small").mkdir()
            (Path(ordner) / "small" / "model.bin").write_bytes(b"x")
            self.assertEqual(erkennen.modell_quelle("small"), str(Path(ordner) / "small"))

    def test_ist_paket_mit_pruefsummen_oder_gepackt(self):
        with tempfile.TemporaryDirectory() as ordner, \
                patch.dict(os.environ, {"DIKTAT2_MODELL_ORDNER": ordner}):
            self.assertFalse(paketpruefung.ist_paket())
            (Path(ordner) / paketpruefung.PRUEFSUMMEN_NAME).write_text("x", encoding="utf-8")
            self.assertTrue(paketpruefung.ist_paket())
        with patch.object(paketpruefung.sys, "frozen", True, create=True):
            self.assertTrue(paketpruefung.ist_paket())
            self.assertEqual(paketpruefung.paket_basis(),
                             Path(paketpruefung.sys.executable).resolve().parent)


if __name__ == "__main__":
    unittest.main()
