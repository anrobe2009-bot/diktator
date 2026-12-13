"""Einstellungen und Motorwahl ohne Desktop, Modelle oder Netzwerk."""

from tests import stille  # noqa: F401

from dataclasses import replace
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from kern import befehl, einstellungen, motor
from steuern.lauf import Steuerung


class SchluesselTest(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(ordner.cleanup)
        home = Path(ordner.name)
        self.pfad = home / ".config" / "diktator" / "schluessel"
        home_mock = patch.object(Path, "home", return_value=home)
        umgebung = patch.dict(motor.os.environ, {motor.SCHLUESSEL_VARIABLE: ""})
        for mock in (home_mock, umgebung):
            mock.start()
            self.addCleanup(mock.stop)

    def test_speichern_laden_rechte_und_umgebungsvorrang(self):
        from kern import schluessel

        attrappe = "datei-attrappe"
        schluessel.speichern(attrappe)
        self.assertTrue(motor.schluessel_lesen() == attrappe)
        self.assertEqual(self.pfad.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.pfad.parent.stat().st_mode & 0o777, 0o700)
        with patch.dict(motor.os.environ, {motor.SCHLUESSEL_VARIABLE: "umgebungs-attrappe"}):
            self.assertTrue(motor.schluessel_lesen() == "umgebungs-attrappe")

    def test_menue_status_und_loeschen_ohne_schluessel_im_text_oder_log(self):
        from kern import schluessel

        attrappe = "datei-attrappe"
        with self.assertNoLogs(schluessel.logger, "DEBUG"):
            self.assertEqual(schluessel.status(), "nicht hinterlegt")
            schluessel.speichern(attrappe)
            self.assertEqual(schluessel.status(), "hinterlegt")
            schluessel.loeschen()
            schluessel.loeschen()
            self.assertFalse(self.pfad.exists())
            self.assertEqual(schluessel.status(), "nicht hinterlegt")
            self.assertFalse(motor.schluessel_lesen())


class EinstellungenTest(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.pfad = Path(ordner.name) / "einstellungen.json"

    def test_motorwechsel_wird_gespeichert(self):
        self.pfad.write_text('{"diagnose": true}', encoding="utf-8")
        for name in ("openai", "lokal"):
            auswahl = replace(einstellungen.STANDARD, motor=name, modell="medium",
                              stil="hoeflich", lautstaerke=0.3)
            einstellungen.speichern(auswahl, self.pfad)
            self.assertEqual(einstellungen.laden(self.pfad), auswahl)
            self.assertIn('"diagnose": true', self.pfad.read_text(encoding="utf-8"))

    def test_standard_bei_kaputter_oder_fehlender_datei(self):
        self.assertEqual(einstellungen.laden(self.pfad), einstellungen.STANDARD)
        for inhalt in ("{", "[]", '{"motor": [], "modell": "falsch", "stil": true,'
                                  ' "openai_modell": {}, "lautstaerke": NaN}'):
            self.pfad.write_text(inhalt, encoding="utf-8")
            self.assertEqual(einstellungen.laden(self.pfad), einstellungen.STANDARD)

    def test_sichere_standardwerte(self):
        auswahl = einstellungen.laden(self.pfad)
        self.assertEqual(auswahl, einstellungen.Einstellungen(
            "lokal", "small", "gpt-transcribe", "normal", 0.4))

    def test_tonlautstaerke_standard_ist_laut(self):
        self.assertEqual(einstellungen.STANDARD_TONSTUFE, "laut")
        self.assertEqual(einstellungen.STANDARD.lautstaerke, einstellungen.TONSTUFEN["laut"])
        self.assertEqual(einstellungen.tonstufe_von(einstellungen.laden(self.pfad).lautstaerke),
                         "laut")

    def test_tonstufen_sind_verschieden_aufsteigend_und_innerhalb_der_pegelgrenze(self):
        self.assertEqual(tuple(einstellungen.TONSTUFEN), ("leise", "mittel", "laut"))
        werte = list(einstellungen.TONSTUFEN.values())
        self.assertEqual(werte, sorted(set(werte)))
        self.assertLessEqual(max(werte), 0.4)
        for name, wert in einstellungen.TONSTUFEN.items():
            self.assertEqual(einstellungen.tonstufe_von(wert), name)
        self.assertEqual(einstellungen.tonstufe_von(0.3), "mittel")
        self.assertEqual(einstellungen.tonstufe_von(0.0), "leise")

    def test_jede_tonstufe_wird_gespeichert_und_geladen(self):
        for name, wert in einstellungen.TONSTUFEN.items():
            auswahl = replace(einstellungen.STANDARD, lautstaerke=wert)
            einstellungen.speichern(auswahl, self.pfad)
            geladen = einstellungen.laden(self.pfad)
            self.assertEqual(geladen.lautstaerke, wert)
            self.assertEqual(einstellungen.tonstufe_von(geladen.lautstaerke), name)

    def test_nur_lautstaerke_speichern_laesst_alles_andere_unveraendert(self):
        self.pfad.write_text('{"diagnose": true}', encoding="utf-8")
        auswahl = replace(einstellungen.STANDARD, motor="openai", modell="medium",
                          stil="perfekt", fuellwoerter_zusaetzlich="tja")
        einstellungen.speichern(auswahl, self.pfad)
        einstellungen.lautstaerke_speichern(einstellungen.TONSTUFEN["leise"], self.pfad)
        self.assertEqual(einstellungen.laden(self.pfad),
                         replace(auswahl, lautstaerke=einstellungen.TONSTUFEN["leise"]))
        self.assertIn('"diagnose": true', self.pfad.read_text(encoding="utf-8"))

    def test_ungueltige_tonlautstaerke_wird_zur_standardstufe(self):
        for inhalt in ('{"lautstaerke": 0.9}', '{"lautstaerke": -1}', '{"lautstaerke": "laut"}'):
            self.pfad.write_text(inhalt, encoding="utf-8")
            with self.assertLogs(einstellungen.logger, "WARNING"):
                self.assertEqual(einstellungen.laden(self.pfad).lautstaerke,
                                 einstellungen.TONSTUFEN["laut"])

    def test_fuellwoerter_standard_und_eigene_werden_gespeichert(self):
        self.assertTrue(einstellungen.STANDARD.fuellwoerter_entfernen)
        self.assertEqual(einstellungen.STANDARD.fuellwoerter_zusaetzlich, "")
        auswahl = replace(einstellungen.STANDARD, fuellwoerter_entfernen=False,
                          fuellwoerter_zusaetzlich="tja, na")
        einstellungen.speichern(auswahl, self.pfad)
        self.assertEqual(einstellungen.laden(self.pfad), auswahl)
        self.pfad.write_text('{"fuellwoerter_entfernen": "ja",'
                             ' "fuellwoerter_zusaetzlich": []}', encoding="utf-8")
        self.assertEqual(einstellungen.laden(self.pfad).fuellwoerter_entfernen, True)
        self.assertEqual(einstellungen.laden(self.pfad).fuellwoerter_zusaetzlich, "")

    def test_kern_verwendet_gespeicherten_motor_und_meldet_rueckfall(self):
        auswahl = replace(einstellungen.STANDARD, motor="openai", erkennung="bisher", modell="medium")
        einstellungen.speichern(auswahl, self.pfad)
        quelle = Path("probe.wav")
        attrappe = "attrappenwert"
        for schluessel, meldung in zip(("", attrappe), motor.RUECKFALL_MELDUNGEN):
            with self.subTest(meldung=meldung), \
                    patch.object(befehl.erkennen, "EINSTELLUNGEN_DATEI", self.pfad), \
                    patch.object(befehl.erkennen, "erkennen", return_value="Lokal") as lokal, \
                    patch.object(befehl.diagnose, "sichern"), \
                    patch.object(befehl.sys, "stderr", new_callable=io.StringIO) as fehler, \
                    patch.object(motor, "schluessel_lesen", return_value=schluessel), \
                    patch.object(motor, "openai_erkennen", side_effect=RuntimeError(attrappe)) as online, \
                    self.assertLogs(motor.logger, "INFO") as protokoll:
                self.assertEqual(befehl._erkennen(quelle, None, None), "Lokal")
                lokal.assert_called_once_with(quelle, modell=None, modellname="medium",
                                              wortliste=None, anfang_verwerfen=0.0)
                self.assertEqual(online.call_count, int(bool(schluessel)))
                self.assertFalse(attrappe in fehler.getvalue())
                self.assertFalse(any(attrappe in zeile for zeile in protokoll.output))
                self.assertIn(meldung, fehler.getvalue())
                if schluessel:
                    self.assertTrue(any("OpenAI-Anfrage gestartet" in zeile
                                        for zeile in protokoll.output))

    def test_ohne_schluessel_lokal(self):
        with patch.object(motor, "schluessel_lesen", return_value=""), \
                patch.object(motor, "openai_erkennen") as online, \
                self.assertLogs(motor.logger, "WARNING"):
            meldungen = []
            text = motor.erkennen(Path("probe.wav"), replace(einstellungen.STANDARD, motor="openai", erkennung="bisher"),
                                  lokal=lambda: "Lokal", melden=meldungen.append)
        self.assertEqual(text, "Lokal")
        self.assertEqual(len(meldungen), 1)
        self.assertIn("Schlüssel fehlt", meldungen[0])
        online.assert_not_called()

    def test_fehler_faellt_zurueck_ohne_schluessel_im_log(self):
        geheim = "attrappenwert"
        with patch.object(motor, "schluessel_lesen", return_value=geheim), \
                patch.object(motor, "openai_erkennen", side_effect=RuntimeError(geheim)), \
                self.assertLogs(motor.logger, "WARNING") as protokoll:
            meldungen = []
            text = motor.erkennen(Path("probe.wav"), replace(einstellungen.STANDARD, motor="openai", erkennung="bisher"),
                                  lokal=lambda: "Lokal", melden=meldungen.append)
        self.assertEqual(text, "Lokal")
        self.assertEqual(len(meldungen), 1)
        self.assertFalse(any(geheim in zeile for zeile in protokoll.output + meldungen))

    def test_openai_erfolg_verwendet_gewaehltes_modell(self):
        auswahl = replace(einstellungen.STANDARD, motor="openai", erkennung="bisher", openai_modell="whisper-1")
        with patch.object(motor, "schluessel_lesen", return_value="attrappe"), \
                patch.object(motor, "openai_erkennen", return_value="Online") as online:
            text = motor.erkennen(Path("probe.wav"), auswahl, lokal=lambda: self.fail())
        self.assertEqual(text, "Online")
        self.assertEqual(online.call_args.args[1], "whisper-1")

    def test_steuerung_meldet_fragmentierten_rueckfall(self):
        hinweise = []
        fehler = io.StringIO()
        steuerung = Steuerung(io.StringIO(), fehler, hinweis=hinweise.append)
        meldung = motor.RUECKFALL_MELDUNGEN[0]
        daten = meldung.encode("utf-8")
        steuerung.kern_hinweise(b"Andere Meldung\n" + daten[:20])
        steuerung.kern_hinweise(daten[20:] + b"\n")
        self.assertEqual(fehler.getvalue(), meldung + "\n")
        self.assertEqual(hinweise, [meldung.removeprefix("Diktator: ")])
