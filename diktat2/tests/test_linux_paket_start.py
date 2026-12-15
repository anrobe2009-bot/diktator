"""Start des gepackten Linux-Programms: Abhängigkeitsprüfung, Ansage, Umgebung, Einzelstart, Pfade."""

from tests import stille  # noqa: F401

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from kern import linux_pruefung, paketpruefung, paketstart, trockenlauf
from plattform import ansage, einzelstart, linux_umgebung, pfade
from steuern import einprozess


def suche_mit(vorhanden):
    return lambda name: f"/usr/bin/{name}" if name in vorhanden else None


ALLES = {"xclip", "xdotool", "pw-play", "pw-record"}


class PruefungTest(unittest.TestCase):
    def test_alles_vorhanden(self):
        self.assertEqual(linux_pruefung.fehlende(suche_mit(ALLES)), [])
        self.assertEqual(linux_pruefung.fehlertext([]), "")

    def test_fehlendes_wird_benannt_mit_installationsbefehl(self):
        fehlt = linux_pruefung.fehlende(suche_mit({"pw-play", "pw-record"}))
        self.assertEqual([n for n, _p, _w in fehlt], ["xclip", "xdotool"])
        text = linux_pruefung.fehlertext(fehlt)
        self.assertIn("Es fehlt: xclip, xdotool.", text)
        self.assertIn("sudo apt install xclip xdotool", text)

    def test_ohne_abspieler_und_aufnahme(self):
        fehlt = linux_pruefung.fehlende(suche_mit({"xclip", "xdotool"}))
        text = linux_pruefung.fehlertext(fehlt)
        self.assertIn("pw-play oder paplay", text)
        self.assertIn("pw-record oder parecord oder arecord", text)
        self.assertEqual(text.count("pipewire-bin"), 1)         # kein doppelter Paketname

    def test_paplay_und_arecord_genuegen(self):
        self.assertEqual(linux_pruefung.fehlende(
            suche_mit({"xclip", "xdotool", "paplay", "arecord"})), [])

    def test_pruefen_wirft_mit_ansagbarem_satz(self):
        with self.assertRaises(paketpruefung.PaketFehler) as ausnahme:
            linux_pruefung.pruefen(Mock(), suche=suche_mit({"xclip"}), umgebung={"DISPLAY": ":0"})
        self.assertIn("Diktator kann nicht starten", str(ausnahme.exception))

    def test_sitzungshinweise(self):
        self.assertEqual(linux_pruefung.sitzung_hinweis({"DISPLAY": ":0"}), "")
        self.assertIn("Wayland", linux_pruefung.sitzung_hinweis(
            {"DISPLAY": ":0", "XDG_SESSION_TYPE": "wayland"}))
        self.assertIn("keine grafische", linux_pruefung.sitzung_hinweis({}))

    def test_mikrofonhinweis_nur_bei_sicherem_befund(self):
        def lauf(ausgabe, code=0):
            return lambda *a, **k: Mock(returncode=code, stdout=ausgabe)
        suche = suche_mit({"pactl"})
        self.assertEqual(linux_pruefung.mikrofon_hinweis(suche, lauf("1\talsa_input.x\tm\n")), "")
        self.assertIn("kein Mikrofon", linux_pruefung.mikrofon_hinweis(
            suche, lauf("1\talsa_output.x.monitor\tm\n")))
        self.assertEqual(linux_pruefung.mikrofon_hinweis(suche, lauf("", code=1)), "")
        self.assertEqual(linux_pruefung.mikrofon_hinweis(suche_mit(set()), lauf("")), "")

        def kaputt(*a, **k):
            raise OSError("weg")
        self.assertEqual(linux_pruefung.mikrofon_hinweis(suche, kaputt), "")

    def test_hinweise_werden_angesagt_und_verhindern_den_start_nicht(self):
        gesagt = []
        hinweise = linux_pruefung.pruefen(
            gesagt.append, suche=suche_mit(ALLES),
            umgebung={"DISPLAY": ":0", "XDG_SESSION_TYPE": "wayland"})
        self.assertEqual(gesagt, hinweise)
        self.assertEqual(len(gesagt), 1)

    def test_linux_vorstart_prueft_erst_die_programme_dann_das_modell(self):
        reihenfolge = []
        ablauf = Mock()
        with patch.object(linux_pruefung, "pruefen", lambda *a, **k: reihenfolge.append("prog")), \
                patch.object(paketstart, "vorstart", lambda a: reihenfolge.append("modell")):
            paketstart.linux_vorstart(ablauf)
        self.assertEqual(reihenfolge, ["prog", "modell"])

    def test_linux_vorstart_bricht_vor_dem_modell_ab(self):
        with patch.object(linux_pruefung, "pruefen",
                          side_effect=paketpruefung.PaketFehler("fehlt")), \
                patch.object(paketstart, "vorstart") as modell:
            with self.assertRaises(paketpruefung.PaketFehler):
                paketstart.linux_vorstart(Mock())
        modell.assert_not_called()

    def test_trockenlauf_meldet_systemprogramme_unter_linux(self):
        with patch.object(sys, "platform", "linux"), \
                patch.object(linux_pruefung, "fehlende", return_value=[("xclip", "xclip", "x")]):
            zeilen = {n: (ok, t) for n, ok, t in trockenlauf.pruefungen()}
        self.assertFalse(zeilen["Systemprogramme"][0])
        self.assertIn("xclip", zeilen["Systemprogramme"][1])
        self.assertNotIn("sounddevice", zeilen)


class AnsageTest(unittest.TestCase):
    def test_spd_say_hat_vorrang_und_text_steht_nach_doppelstrich(self):
        popen = Mock()
        weg = ansage.linux_sprechen("Hallo", suche=suche_mit({"spd-say", "espeak-ng"}), popen=popen)
        self.assertEqual(weg, "spd-say")
        self.assertEqual(popen.call_args.args[0], ["spd-say", "--", "Hallo"])

    def test_espeak_dann_signalton_dann_keine(self):
        popen = Mock()
        self.assertEqual(ansage.linux_sprechen("x", suche=suche_mit({"espeak-ng"}), popen=popen),
                         "espeak-ng")
        with patch.object(ansage, "LINUX_SIGNALTON", Path(__file__)):
            self.assertEqual(ansage.linux_sprechen("x", suche=suche_mit({"paplay"}), popen=popen),
                             "paplay")
        self.assertEqual(ansage.linux_sprechen("x", suche=suche_mit(set()), popen=popen), "keine")

    def test_startfehler_geht_zum_naechsten_weg(self):
        popen = Mock(side_effect=[OSError("x"), Mock()])
        self.assertEqual(ansage.linux_sprechen(
            "x", suche=suche_mit({"spd-say", "espeak-ng"}), popen=popen), "espeak-ng")

    def test_leerer_text_und_unter_linux_bleibt_die_windows_schicht_still(self):
        self.assertEqual(ansage.linux_sprechen("  ", suche=suche_mit({"spd-say"}), popen=Mock()),
                         "keine")
        self.assertEqual(ansage.sprechen("x"), "keine")


class UmgebungTest(unittest.TestCase):
    def test_bibliothekspfad_wird_zurueckgesetzt(self):
        self.assertEqual(linux_umgebung.bereinigt(
            {"LD_LIBRARY_PATH": "/opt/x", "LD_LIBRARY_PATH_ORIG": "/alt", "A": "1"}),
            {"LD_LIBRARY_PATH": "/alt", "A": "1"})
        self.assertEqual(linux_umgebung.bereinigt(
            {"LD_LIBRARY_PATH": "/opt/x", "LD_LIBRARY_PATH_ORIG": ""}), {})
        self.assertEqual(linux_umgebung.bereinigt({"LD_LIBRARY_PATH": "/opt/x"}), {})

    def test_im_quelltextbetrieb_geschieht_nichts(self):
        vorher = subprocess.Popen
        self.assertFalse(linux_umgebung.installieren(gepackt=False))
        self.assertIs(subprocess.Popen, vorher)

    def test_gepackt_ersetzt_popen_einmalig_und_gibt_saubere_umgebung_weiter(self):
        original = subprocess.Popen
        try:
            with patch.object(linux_umgebung, "_installiert", []), \
                    patch.dict(os.environ, {"LD_LIBRARY_PATH": "/opt/x",
                                            "LD_LIBRARY_PATH_ORIG": "/alt"}):
                self.assertTrue(linux_umgebung.installieren(gepackt=True))
                self.assertFalse(linux_umgebung.installieren(gepackt=True))
                ergebnis = subprocess.run(
                    [sys.executable, "-c", "import os; print(os.environ.get('LD_LIBRARY_PATH'))"],
                    capture_output=True, text=True, check=True)
                self.assertEqual(ergebnis.stdout.strip(), "/alt")
        finally:
            subprocess.Popen = original


class EinzelstartTest(unittest.TestCase):
    def test_zweiter_start_wird_abgewiesen_und_nach_freigabe_geht_es_wieder(self):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "a" / "sperre"
            erster, zweiter = einzelstart.DateiEinzelstart(pfad), einzelstart.DateiEinzelstart(pfad)
            self.assertTrue(erster.belegen())
            self.assertFalse(zweiter.belegen())
            self.assertTrue(zweiter.schon_aktiv)
            erster.freigeben()
            self.assertTrue(zweiter.belegen())
            zweiter.freigeben()

    def test_nicht_anlegbarer_ordner_ist_kein_absturz(self):
        e = einzelstart.DateiEinzelstart(Path("/proc/gibt/es/nicht/sperre"))
        self.assertFalse(e.belegen())
        self.assertFalse(e.schon_aktiv)


class PfadeTest(unittest.TestCase):
    def test_gepackt_liegen_die_einstellungen_im_konfigordner_des_nutzers(self):
        projekt = Path("/opt/diktator/einstellungen.json")
        self.assertEqual(pfade.einstellungen_datei(projekt), projekt)
        with patch.object(pfade, "ist_gepackt", return_value=True):
            self.assertEqual(pfade.einstellungen_datei(projekt),
                             pfade.konfig_ordner() / "einstellungen.json")


class FensterTest(unittest.TestCase):
    def test_starten_und_beenden_nutzen_im_gepackten_programm_den_eigenen_befehl(self):
        quelle = (Path(__file__).resolve().parents[1] / "einstellungsmenue.py").read_text(
            encoding="utf-8")
        self.assertEqual(quelle.count("plattform.ist_windows() or plattform.ist_gepackt()"), 2)

    def test_gepackter_befehl_ist_das_programm_selbst(self):
        import plattform
        with patch.object(sys, "frozen", True, create=True):
            self.assertEqual(plattform.programm_befehl("aus"), [sys.executable, "aus"])


class StartWahlTest(unittest.TestCase):
    def test_starten_nimmt_unter_linux_den_faedenweg(self):
        with patch.object(einprozess.plattform, "ist_windows", return_value=False), \
                patch.object(einprozess, "linux_starten", return_value=0) as linux:
            self.assertEqual(einprozess.starten(), 0)
        linux.assert_called_once()

    def test_ohne_wiedergabewerkzeug_gibt_es_einen_klartextfehler(self):
        with self.assertRaises(OSError) as ausnahme:
            einprozess.linux_ton_fabrik(Mock(), suche=lambda name: None)
        self.assertIn("pw-play oder paplay", str(ausnahme.exception))


if __name__ == "__main__":
    unittest.main()
