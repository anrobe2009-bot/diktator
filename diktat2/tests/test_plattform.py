"""Plattform-Schicht: Pfade, Rechte, DPAPI, Mutex, Autostart, Ansage, Cloud ohne curl.

Alles läuft unter Linux: Windows wird über sys.platform und Attrappen vorgestellt.
"""

from tests import stille  # noqa: F401

import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import plattform
from kern import (aufnahme, einstellungen, erkennen, http_windows, motor, openrouter, schluessel,
                  schluesselpruefung)
from plattform import ansage, autostart, dpapi, einzelstart, pfade, rechte


def windows():
    return patch.object(sys, "platform", "win32")


class PfadeTest(unittest.TestCase):
    def test_linux_wie_bisher(self):
        self.assertEqual(pfade.konfig_ordner(), Path.home() / ".config" / "diktator")
        self.assertEqual(pfade.daten_ordner(), Path.home() / ".local" / "share" / "diktat2")
        self.assertEqual(pfade.protokoll_datei(), Path.home() / ".local/share/diktat2/diktat2.log")
        projekt = Path("/projekt/einstellungen.json")
        self.assertEqual(pfade.einstellungen_datei(projekt), projekt)

    def test_windows_im_benutzerprofil(self):
        umgebung = {"APPDATA": "C:/Benutzer/R/AppData/Roaming",
                    "LOCALAPPDATA": "C:/Benutzer/R/AppData/Local"}
        with windows(), patch.dict(os.environ, umgebung):
            self.assertEqual(pfade.konfig_ordner(), Path("C:/Benutzer/R/AppData/Roaming/Diktator"))
            self.assertEqual(pfade.daten_ordner(), Path("C:/Benutzer/R/AppData/Local/Diktator"))
            self.assertEqual(pfade.einstellungen_datei(Path("/x")).name, "einstellungen.json")
            self.assertEqual(pfade.einstellungen_datei(Path("/x")).parent,
                             pfade.konfig_ordner())
            self.assertEqual(pfade.laufzeit_ordner().name, "laufzeit")

    def test_windows_ohne_umgebung_faellt_auf_das_profil_zurueck(self):
        with windows(), patch.dict(os.environ, {}, clear=False):
            os.environ.pop("APPDATA", None)
            self.assertEqual(pfade.konfig_ordner(),
                             Path.home() / "AppData" / "Roaming" / "Diktator")

    def test_name(self):
        self.assertEqual(plattform.name(), "linux")
        with windows():
            self.assertEqual(plattform.name(), "windows")

    def test_programm_befehl(self):
        self.assertEqual(plattform.programm_befehl("aus"), [sys.executable, "-m", "diktat2", "aus"])
        with patch.object(sys, "frozen", True, create=True):
            self.assertEqual(plattform.programm_befehl("aus"), [sys.executable, "aus"])


class RechteTest(unittest.TestCase):
    def test_linux_chmod(self):
        with tempfile.TemporaryDirectory() as ordner:
            datei = Path(ordner) / "a"
            datei.write_text("x")
            rechte.pfad_privat(datei)
            self.assertEqual(datei.stat().st_mode & 0o777, 0o600)

    def test_windows_icacls_nur_fuer_den_benutzer(self):
        ausfuehrer = Mock(return_value=Mock(returncode=0))
        with windows(), patch.dict(os.environ, {"USERNAME": "nutzer"}):
            self.assertTrue(rechte.pfad_privat("C:/x/datei", ausfuehrer=ausfuehrer))
        befehl = ausfuehrer.call_args.args[0]
        self.assertEqual(befehl[0], "icacls")
        self.assertIn("/inheritance:r", befehl)
        self.assertIn("nutzer:F", befehl)

    def test_windows_fehlschlag_wird_gemeldet_nicht_geworfen(self):
        with windows(), patch.dict(os.environ, {"USERNAME": "nutzer"}):
            self.assertFalse(rechte.pfad_privat("x", ausfuehrer=Mock(side_effect=OSError)))
            self.assertFalse(rechte.pfad_privat("x", ausfuehrer=Mock(return_value=Mock(returncode=5))))
        with windows(), patch.dict(os.environ, {"USERNAME": 'a";b'}):
            self.assertFalse(rechte.pfad_privat("x", ausfuehrer=Mock()))

    def test_fd_privat_unter_windows_ohne_fchmod(self):
        with windows(), patch.object(os, "fchmod", side_effect=AssertionError, create=True):
            rechte.fd_privat(3)


class DpapiTest(unittest.TestCase):
    """Attrappen-DPAPI: Umkehrbar, aber nie im Klartext in der Datei."""

    api = (lambda d: b"GESCHUETZT:" + base64.b64encode(d),
           lambda d: base64.b64decode(d.removeprefix(b"GESCHUETZT:")))

    def test_rundreise_ohne_klartext_auf_der_platte(self):
        with tempfile.TemporaryDirectory() as ordner, windows():
            dpapi.speichern("sk-or-geheim", "openrouter.key", ordner, api=self.api)
            roh = (Path(ordner) / "openrouter.key.dpapi").read_bytes()
            self.assertNotIn(b"sk-or-geheim", roh)
            self.assertEqual(dpapi.lesen("openrouter.key", ordner, api=self.api), "sk-or-geheim")
            dpapi.loeschen("openrouter.key", ordner)
            self.assertEqual(dpapi.lesen("openrouter.key", ordner, api=self.api), "")

    def test_fehlende_oder_fremde_datei_gibt_leeren_text(self):
        with tempfile.TemporaryDirectory() as ordner:
            self.assertEqual(dpapi.lesen("schluessel", ordner, api=self.api), "")
            (Path(ordner) / "schluessel.dpapi").write_bytes(b"kaputt")
            kaputt = (self.api[0], Mock(side_effect=OSError("anderes Konto")))
            self.assertEqual(dpapi.lesen("schluessel", ordner, api=kaputt), "")

    def test_ungueltiger_name(self):
        with tempfile.TemporaryDirectory() as ordner:
            with self.assertRaises(ValueError):
                dpapi.speichern("x", "../boese", ordner, api=self.api)
            self.assertEqual(dpapi.lesen("../boese", ordner, api=self.api), "")

    def test_schluesselmodul_nutzt_unter_windows_dpapi(self):
        with tempfile.TemporaryDirectory() as ordner, windows(), \
                patch.object(pfade, "konfig_ordner", return_value=Path(ordner)), \
                patch.object(dpapi, "_echte_api", return_value=self.api), \
                patch.object(rechte, "pfad_privat", return_value=True):
            schluessel.speichern("sk-or-abc", "openrouter.key")
            self.assertEqual(schluessel.openrouter_lesen(), "sk-or-abc")
            self.assertEqual(schluessel.lesen_von("openrouter.key"), "sk-or-abc")
            self.assertEqual(schluessel.status(), "nicht hinterlegt")


class EinzelstartTest(unittest.TestCase):
    def api(self):
        belegt = set()

        def erzeugen(name):
            vorhanden = name in belegt
            belegt.add(name)
            return name, vorhanden
        return (erzeugen, belegt.discard)

    def test_zweiter_start_scheitert(self):
        api = self.api()
        erster, zweiter = einzelstart.Einzelstart(api=api), einzelstart.Einzelstart(api=api)
        self.assertTrue(erster.belegen())
        self.assertFalse(zweiter.belegen())
        self.assertTrue(zweiter.schon_aktiv)
        erster.freigeben()
        self.assertTrue(einzelstart.Einzelstart(api=api).belegen())

    def test_fehler_der_api_ist_kein_absturz(self):
        e = einzelstart.Einzelstart(api=(Mock(side_effect=OSError), Mock()))
        self.assertFalse(e.belegen())


class AutostartTest(unittest.TestCase):
    class Registry:
        def __init__(self):
            self.werte = {}

        def lesen(self, name):
            return self.werte.get(name)

        def schreiben(self, name, wert):
            self.werte[name] = wert

        def loeschen(self, name):
            self.werte.pop(name, None)

    def test_standard_aus_dann_an_und_aus(self):
        reg = self.Registry()
        self.assertFalse(autostart.ist_an(reg))
        self.assertTrue(autostart.setzen(True, reg, befehl='"C:/D iktator.exe" starten'))
        self.assertTrue(autostart.ist_an(reg))
        self.assertTrue(autostart.setzen(False, reg))
        self.assertFalse(autostart.ist_an(reg))

    def test_befehl_mit_leerzeichen_im_pfad(self):
        self.assertEqual(autostart.befehl_text("C:/Programme/Diktator/diktator.exe"),
                         "C:/Programme/Diktator/diktator.exe starten")
        self.assertTrue(autostart.befehl_text("C:/Pro gramme/d.exe").startswith('"C:/Pro'))

    def test_fehler_wird_gemeldet(self):
        reg = Mock()
        reg.schreiben.side_effect = OSError
        self.assertFalse(autostart.setzen(True, reg))


class AnsageTest(unittest.TestCase):
    def nvda(self, laeuft=True, spricht=True):
        n = Mock()
        n.laeuft.return_value = laeuft
        n.sprechen.return_value = spricht
        return n

    def test_nvda_zuerst_und_dann_nicht_sapi(self):
        sapi, ton = Mock(return_value=object()), Mock(return_value=True)
        a = ansage.Ansager(self.nvda(), sapi, ton)
        self.assertEqual(a.sprechen("Hallo"), "nvda")
        sapi.assert_not_called()

    def test_ohne_nvda_sapi_dann_tonfolge(self):
        sapi, ton = Mock(return_value=object()), Mock(return_value=True)
        self.assertEqual(ansage.Ansager(self.nvda(False), sapi, ton).sprechen("x"), "sapi")
        sapi = Mock(return_value=None)
        self.assertEqual(ansage.Ansager(self.nvda(False), sapi, ton).sprechen("x"), "ton")
        ton = Mock(return_value=False)
        self.assertEqual(ansage.Ansager(self.nvda(False), sapi, ton).sprechen("x"), "keine")

    def test_nvda_spricht_nicht_dann_sapi(self):
        sapi = Mock(return_value=object())
        self.assertEqual(ansage.Ansager(self.nvda(True, False), sapi, Mock()).sprechen("x"), "sapi")

    def test_sapi_befehl_enthaelt_den_text_nur_als_base64(self):
        text = "Hallo'; Remove-Item -Recurse C:\\ #"
        befehl = ansage.sapi_befehl(text)
        self.assertEqual(befehl[:4], ["powershell", "-NoProfile", "-NonInteractive",
                                      "-EncodedCommand"])
        skript = base64.b64decode(befehl[4]).decode("utf-16-le")
        self.assertNotIn("Remove-Item", skript)
        self.assertIn(base64.b64encode(text.encode()).decode(), skript)

    def test_nvda_client_mit_attrappen_dll(self):
        dll = Mock()
        dll.nvdaController_testIfRunning.return_value = 0
        dll.nvdaController_speakText.return_value = 0
        with tempfile.TemporaryDirectory() as ordner:
            datei = Path(ordner) / "nvdaControllerClient64.dll"
            datei.write_bytes(b"x")
            client = ansage.NvdaClient(lader=lambda pfad: dll, kandidaten=[datei])
            self.assertTrue(client.laeuft())
            self.assertTrue(client.sprechen("Hallo"))
            dll.nvdaController_speakText.assert_called_with("Hallo")
        leer = ansage.NvdaClient(lader=lambda pfad: dll, kandidaten=[Path("/gibt/es/nicht")])
        self.assertFalse(leer.laeuft())
        self.assertFalse(leer.sprechen("x"))

    def test_unter_linux_keine_ansage_ueber_diese_schicht(self):
        self.assertEqual(ansage.sprechen("x"), "keine")

    def test_tonfolge(self):
        beep = Mock()
        self.assertTrue(ansage.tonfolge(beep))
        self.assertEqual(beep.call_count, 3)


class CloudOhneCurlTest(unittest.TestCase):
    def test_formular(self):
        typ, koerper = http_windows.formular([("model", "m")], ("file", "a.wav", "audio/wav", b"RIFF"))
        grenze = typ.split("boundary=")[1]
        self.assertIn(f"--{grenze}".encode(), koerper)
        self.assertIn(b'name="model"\r\n\r\nm', koerper)
        self.assertIn(b'filename="a.wav"', koerper)
        self.assertIn(b"RIFF", koerper)
        self.assertTrue(koerper.endswith(f"--{grenze}--\r\n".encode()))

    def test_openrouter_unter_windows_ohne_curl_und_memfd(self):
        geheim = "sk-or-testgeheim"
        antwort = (200, json.dumps({"text": " Hallo Welt "}).encode())
        with windows(), patch.object(http_windows, "senden", return_value=antwort) as senden, \
                patch.object(subprocess, "run", side_effect=AssertionError("curl")), \
                patch.object(os, "memfd_create", side_effect=AssertionError, create=True):
            self.assertEqual(openrouter.transkribieren(b"RIFF", geheim), "Hallo Welt")
        args = senden.call_args.args
        self.assertEqual(args[0], "openrouter.ai")
        self.assertEqual(args[2], {"Authorization": f"Bearer {geheim}"})
        self.assertNotIn(geheim.encode(), args[4])         # nie im Körper

    def test_openrouter_fehlerklassen(self):
        with windows():
            with patch.object(http_windows, "senden", return_value=(401, b"")):
                with self.assertRaises(openrouter.HTTPFehler) as f:
                    openrouter.transkribieren(b"x", "abc")
                self.assertEqual(f.exception.status, 401)
            with patch.object(http_windows, "senden", side_effect=OSError("ssl")):
                with self.assertRaises(openrouter.TransportFehler):
                    openrouter.transkribieren(b"x", "abc")
            with patch.object(http_windows, "senden", return_value=(200, b"{}")):
                with self.assertRaises(openrouter.LeereAntwort):
                    openrouter.transkribieren(b"x", "abc")
            with patch.object(http_windows, "senden",
                              return_value=(200, b'{"text": "mein abc geheim"}')):
                with self.assertRaises(ValueError):
                    openrouter.transkribieren(b"x", "abc")

    def test_schluesselpruefung_unter_windows(self):
        anbieter = schluesselpruefung.muster.erkennen("sk-or-v1-" + "a" * 40)
        self.assertIsNotNone(anbieter)
        with windows(), patch.object(http_windows, "senden", return_value=(200, b"{}")) as s, \
                patch.object(subprocess, "run", side_effect=AssertionError("curl")):
            self.assertEqual(schluesselpruefung._gueltig(anbieter, "sk-or-v1-" + "a" * 40),
                             schluesselpruefung.FUNKTIONIERT)
            self.assertEqual(
                schluesselpruefung._erkennungstest(anbieter, "sk-or-v1-" + "a" * 40),
                schluesselpruefung.FUNKTIONIERT)
        self.assertEqual(s.call_args.args[0], anbieter.host)

    def test_zeitgeber_schliesst_haengende_verbindung(self):
        verbindung = Mock()
        verbindung.getresponse.side_effect = OSError("zu langsam")
        with self.assertRaises(OSError):
            http_windows.senden("h", "/", {}, frist=5, verbindung=verbindung)
        verbindung.close.assert_called()


class RueckfallOhneModellTest(unittest.TestCase):
    def test_ohne_lokales_modell_klartext_statt_stillem_scheitern(self):
        lokal = Mock(return_value="lokal")
        auswahl = einstellungen.STANDARD
        with tempfile.TemporaryDirectory() as ordner:
            wav = Path(ordner) / "a.wav"
            import wave
            with wave.open(str(wav), "wb") as w:
                w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                w.writeframes(b"\x00\x40" * 16000)
            with windows(), patch.object(openrouter, "schluessel_lesen", return_value=""), \
                    patch.object(erkennen, "modell_vorhanden", return_value=False):
                with self.assertRaises(erkennen.ModellFehlt) as f:
                    motor.erkennen(wav, auswahl, lokal=lokal)
            self.assertIn("kein lokales Modell", str(f.exception))
            lokal.assert_not_called()
            with windows(), patch.object(openrouter, "schluessel_lesen", return_value=""), \
                    patch.object(erkennen, "modell_vorhanden", return_value=True):
                self.assertEqual(motor.erkennen(wav, auswahl, lokal=lokal), "lokal")

    def test_mitgeliefertes_modell_hat_vorrang(self):
        with tempfile.TemporaryDirectory() as ordner:
            (Path(ordner) / "small").mkdir()
            (Path(ordner) / "small" / "model.bin").write_bytes(b"x")
            with patch.dict(os.environ, {"DIKTAT2_MODELL_ORDNER": ordner}):
                self.assertEqual(erkennen.modell_quelle("small"), str(Path(ordner) / "small"))
                self.assertTrue(erkennen.modell_vorhanden("small"))
            self.assertEqual(erkennen.modell_quelle("tiny"), "tiny")


class ZusatzEinstellungTest(unittest.TestCase):
    def test_autostart_und_mikrofon_bleiben_beim_speichern_erhalten(self):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "e.json"
            self.assertFalse(einstellungen.zusatz_lesen("autostart", False, pfad))
            einstellungen.zusatz_speichern("autostart", True, pfad)
            einstellungen.zusatz_speichern("mikrofon", "Headset", pfad)
            einstellungen.speichern(einstellungen.laden(pfad), pfad)
            self.assertTrue(einstellungen.zusatz_lesen("autostart", False, pfad))
            self.assertEqual(einstellungen.zusatz_lesen("mikrofon", "", pfad), "Headset")
            with self.assertRaises(ValueError):
                einstellungen.zusatz_speichern("autostart", "ja", pfad)

    def test_falscher_typ_gibt_standard(self):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "e.json"
            pfad.write_text('{"autostart": "ja"}')
            self.assertFalse(einstellungen.zusatz_lesen("autostart", False, pfad))


if __name__ == "__main__":
    unittest.main()
