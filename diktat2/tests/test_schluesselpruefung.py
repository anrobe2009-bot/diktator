"""Schlüsselfeld mit nachgebautem Netz: keine echten Schlüssel, keine echten Aufrufe."""

from tests import stille  # noqa: F401

import logging
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from kern import schluesselmuster as muster
from kern import schluesselpruefung as pruefung

BEISPIELE = {
    "openrouter": "sk-or-v1-" + "a1b2c3d4" * 8,
    "openai": "sk-proj-" + "Ab1_-" * 8,
    "openai_alt": "sk-" + "Zy9" * 16,
    "anthropic": "sk-ant-api03-" + "Qw3-_" * 8,
    "gemini": "AIza" + "Xy1_-" * 7,
    "groq": "gsk_" + "Ab12" * 8,
    "xai": "xai-" + "Cd34" * 8,
    "deepseek": "sk-" + "0f1e" * 8,
    "elevenlabs": "sk_" + "ab12" * 12,
}
HOSTS = {"openrouter": "openrouter.ai", "openai": "api.openai.com",
         "openai_alt": "api.openai.com", "anthropic": "api.anthropic.com",
         "gemini": "generativelanguage.googleapis.com", "groq": "api.groq.com",
         "xai": "api.x.ai", "deepseek": "api.deepseek.com",
         "elevenlabs": "api.elevenlabs.io"}


class Netz:
    """Ersetzt subprocess.run. `antwort(host, pfad, schluessel)` liefert Status oder Fehler."""

    def __init__(self, antwort):
        self.antwort = antwort
        self.aufrufe = []

    def __call__(self, befehl, **optionen):
        url = befehl[-1]
        schluessel = optionen["input"].decode().split(" ")[-1].strip('"\n')
        if "Bearer" not in optionen["input"].decode():
            schluessel = optionen["input"].decode().split(": ")[1].split("\n")[0].strip('"')
        host, _, pfad = url.removeprefix("https://").partition("/")
        self.aufrufe.append((host, "/" + pfad, befehl, optionen["input"].decode()))
        status = self.antwort(host, "/" + pfad, schluessel)
        if isinstance(status, Exception):
            raise status
        return subprocess.CompletedProcess(befehl, 0 if status else 6,
                                           stdout=str(status or 0).encode())


class Grundlage(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(ordner.cleanup)
        self.home = Path(ordner.name)
        patcher = patch.object(Path, "home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)

    def mit_netz(self, antwort):
        netz = Netz(antwort)
        patcher = patch.object(pruefung.subprocess, "run", netz)
        patcher.start()
        self.addCleanup(patcher.stop)
        return netz

    def ablage(self, name):
        return self.home / ".config" / "diktator" / name


class ErkennungTest(Grundlage):
    def test_muster_je_anbieter(self):
        for name, wert in BEISPIELE.items():
            anbieter = muster.erkennen(wert)
            self.assertIsNotNone(anbieter, name)
            self.assertEqual(anbieter.host, HOSTS[name], name)
            self.assertEqual(anbieter.kennung, name.removesuffix("_alt"), name)

    def test_unklare_formate(self):
        self.assertIsNone(muster.erkennen("a" * 32))
        self.assertTrue(muster.UNKLAR.fullmatch("a" * 32))
        self.assertTrue(muster.UNKLAR.fullmatch("0123456789abcdef" * 2 + "01234567"))
        self.assertFalse(muster.UNKLAR.fullmatch("kurz"))

    def test_teilen(self):
        a, b = BEISPIELE["groq"], BEISPIELE["xai"]
        self.assertEqual(pruefung.teilen(f"  {a}\n\n{b}, {a} \r\n"), [a, b])
        self.assertEqual(pruefung.teilen(f'GROQ_API_KEY="{a}"'), [a])
        self.assertEqual(pruefung.teilen(f"Bearer {a}"), [a])
        self.assertEqual(pruefung.teilen("  \n "), [])

    def test_unklarer_schluessel_wird_nur_bei_genutzten_probiert(self):
        wert = "A" * 32
        netz = self.mit_netz(lambda h, p, s: 401)
        erg = pruefung.pruefen(wert)
        self.assertEqual(erg.stufe, pruefung.UNGUELTIG)
        self.assertEqual({a[0] for a in netz.aufrufe}, {"openrouter.ai", "api.openai.com"})
        self.assertFalse(self.ablage("openrouter.key").exists())

    def test_unklarer_schluessel_wird_bei_treffer_erkannt(self):
        wert = "B" * 32
        self.mit_netz(lambda h, p, s: 200 if h == "api.openai.com" else 401)
        erg = pruefung.pruefen(wert, testen=False)
        self.assertEqual(erg.anbieter, "openai")
        self.assertTrue(erg.gespeichert)

    def test_formatfehler_ohne_netz(self):
        netz = self.mit_netz(lambda h, p, s: 200)
        for text in ("kurz", "mit\"anfuehrung" + "x" * 20, "ä" * 30, "sk-or-v1-%%%" + "a" * 30):
            self.assertEqual(pruefung.pruefen(text).stufe, pruefung.FORMAT, text)
        self.assertEqual(pruefung.pruefen("Q" * 20 + "!").stufe, pruefung.FORMAT)
        self.assertEqual(netz.aufrufe, [])


class PruefenTest(Grundlage):
    def test_jeder_anbieter_geht_nur_an_den_eigenen_host(self):
        for name, wert in BEISPIELE.items():
            with self.subTest(name):
                netz = self.mit_netz(lambda h, p, s: 200)
                erg = pruefung.pruefen(wert, testen=False)
                self.assertTrue(erg.gut, erg.satz)
                self.assertTrue(netz.aufrufe)
                self.assertEqual({a[0] for a in netz.aufrufe}, {HOSTS[name]})
                for _, _, befehl, _ in netz.aufrufe:
                    self.assertIn("--proto", befehl)
                    self.assertIn("=https", befehl)
                    self.assertTrue(befehl[-1].startswith("https://"))
                    self.assertNotIn(wert, befehl)  # nur über stdin

    def test_nicht_genutzter_anbieter(self):
        self.mit_netz(lambda h, p, s: 200)
        erg = pruefung.pruefen(BEISPIELE["groq"])
        self.assertEqual(erg.stufe, pruefung.NICHT_GENUTZT)
        self.assertIn("wird vom Diktator nicht genutzt", erg.satz)
        self.assertTrue(self.ablage("groq.key").read_text() == BEISPIELE["groq"])

    def test_openrouter_funktioniert_mit_erkennungstest(self):
        netz = self.mit_netz(lambda h, p, s: 200)
        erg = pruefung.pruefen(BEISPIELE["openrouter"])
        self.assertEqual(erg.stufe, pruefung.FUNKTIONIERT)
        self.assertIn("gültig und funktioniert", erg.satz)
        pfade = [a[1] for a in netz.aufrufe]
        self.assertEqual(pfade, ["/api/v1/key", "/api/v1/audio/transcriptions"])
        self.assertEqual(self.ablage("openrouter.key").read_text(),
                         BEISPIELE["openrouter"])

    def test_openai_wird_in_bestehender_ablage_gespeichert(self):
        self.mit_netz(lambda h, p, s: 200)
        pruefung.pruefen(BEISPIELE["openai"])
        self.assertEqual(self.ablage("schluessel").read_text(), BEISPIELE["openai"])

    def test_ohne_guthaben(self):
        self.mit_netz(lambda h, p, s: 402 if "audio" in p else 200)
        erg = pruefung.pruefen(BEISPIELE["openrouter"])
        self.assertEqual(erg.stufe, pruefung.OHNE_GUTHABEN)
        self.assertIn("ohne Guthaben", erg.satz)
        self.assertTrue(erg.gespeichert)

    def test_ungueltig_wird_nicht_abgelegt(self):
        for status in (401, 403, 400):
            self.mit_netz(lambda h, p, s, st=status: st)
            erg = pruefung.pruefen(BEISPIELE["anthropic"])
            self.assertEqual(erg.stufe, pruefung.UNGUELTIG)
            self.assertFalse(erg.gespeichert)
        self.assertFalse(self.ablage("anthropic.key").exists())

    def test_netzfehler_wird_nicht_abgelegt(self):
        for antwort in (0, OSError("kein Netz"), subprocess.TimeoutExpired("curl", 1), 503):
            self.mit_netz(lambda h, p, s, a=antwort: a)
            erg = pruefung.pruefen(BEISPIELE["openrouter"])
            self.assertEqual(erg.stufe, pruefung.NETZ, antwort)
            self.assertFalse(erg.gespeichert)
            self.assertIn("Netz nicht erreichbar", erg.satz)
        self.assertFalse(self.ablage("openrouter.key").exists())

    def test_netzfehler_im_erkennungstest_legt_trotzdem_ab(self):
        self.mit_netz(lambda h, p, s: 0 if "audio" in p else 200)
        erg = pruefung.pruefen(BEISPIELE["openrouter"])
        self.assertTrue(erg.gespeichert)
        self.assertIn("Erkennungstest war nicht möglich", erg.satz)

    def test_mehrfacheinfuegen(self):
        self.mit_netz(lambda h, p, s: 401 if s == BEISPIELE["xai"] else 200)
        text = "\n".join([BEISPIELE["openrouter"], BEISPIELE["groq"], BEISPIELE["xai"],
                          BEISPIELE["groq"]])
        ergebnisse = pruefung.eintragen(text)
        self.assertEqual([e.stufe for e in ergebnisse],
                         [pruefung.FUNKTIONIERT, pruefung.NICHT_GENUTZT, pruefung.UNGUELTIG])
        self.assertTrue(self.ablage("groq.key").exists())
        self.assertFalse(self.ablage("xai.key").exists())

    def test_nur_testen_ohne_erkennungsaufruf_auf_wunsch(self):
        netz = self.mit_netz(lambda h, p, s: 200)
        pruefung.pruefen(BEISPIELE["openrouter"], testen=False)
        self.assertEqual([a[1] for a in netz.aufrufe], ["/api/v1/key"])

    def test_funktion_testen_nutzt_abgelegte_schluessel(self):
        self.mit_netz(lambda h, p, s: 200)
        pruefung.pruefen(BEISPIELE["openrouter"], testen=False)
        netz = self.mit_netz(lambda h, p, s: 200)
        ergebnisse = pruefung.funktion_testen()
        self.assertEqual([e.anbieter for e in ergebnisse], ["openrouter", "openai"])
        self.assertEqual(ergebnisse[0].stufe, pruefung.FUNKTIONIERT)
        self.assertIn("kein Schlüssel abgelegt", ergebnisse[1].satz)
        self.assertEqual({a[0] for a in netz.aufrufe}, {"openrouter.ai"})

    def test_testaufnahme_ist_kurz_und_gueltig(self):
        import io
        import wave
        with wave.open(io.BytesIO(pruefung.testaufnahme())) as wav:
            self.assertEqual((wav.getnchannels(), wav.getframerate()), (1, 16000))
            self.assertLessEqual(wav.getnframes() / 16000, 1.0)


class AblageTest(Grundlage):
    def setUp(self):
        super().setUp()
        self.mit_netz(lambda h, p, s: 200)

    def test_rechte_600_und_700(self):
        pruefung.pruefen(BEISPIELE["groq"])
        datei = self.ablage("groq.key")
        self.assertEqual(datei.stat().st_mode & 0o777, 0o600)
        self.assertEqual(datei.parent.stat().st_mode & 0o777, 0o700)

    def test_ersetzen_nur_nach_ansage(self):
        pruefung.pruefen(BEISPIELE["groq"])
        neu = "gsk_" + "Zz99" * 8
        erg = pruefung.pruefen(neu)
        self.assertTrue(erg.ersetzen_noetig)
        self.assertFalse(erg.gespeichert)
        self.assertIn("Ersetzen bestätigen", erg.satz)
        self.assertIn("Endung " + BEISPIELE["groq"][-4:], erg.satz)
        self.assertEqual(self.ablage("groq.key").read_text(), BEISPIELE["groq"])
        self.assertNotIn(BEISPIELE["groq"], erg.satz)
        erledigt = pruefung.ersetzen_bestaetigt([erg])
        self.assertTrue(erledigt[0].gespeichert)
        self.assertEqual(self.ablage("groq.key").read_text(), neu)
        self.assertEqual(self.ablage("groq.key").stat().st_mode & 0o777, 0o600)

    def test_gleicher_schluessel_wird_nicht_neu_gefragt(self):
        pruefung.pruefen(BEISPIELE["groq"])
        erg = pruefung.pruefen(BEISPIELE["groq"])
        self.assertFalse(erg.ersetzen_noetig)
        self.assertIn("Schon abgelegt", erg.satz)

    def test_nie_klartext_in_meldung(self):
        for name, wert in BEISPIELE.items():
            for status in (200, 401, 0):
                self.mit_netz(lambda h, p, s, st=status: st)
                erg = pruefung.pruefen(wert)
                self.assertNotIn(wert, erg.satz)
                self.assertNotIn(wert[:-4], erg.satz)
                if erg.stufe != pruefung.FORMAT:
                    self.assertIn(wert[-4:], erg.satz, name)

    def test_kein_schluessel_im_protokoll(self):
        with self.assertLogs("diktat2", logging.DEBUG) as log:
            logging.getLogger("diktat2.schluesselpruefung").info("Start")
            for wert in BEISPIELE.values():
                for status in (200, 401, 0):
                    self.mit_netz(lambda h, p, s, st=status: st)
                    pruefung.pruefen(wert)
            self.mit_netz(lambda h, p, s: OSError(f"Fehler mit {s}"))
            pruefung.pruefen(BEISPIELE["openrouter"])
        text = "\n".join(log.output)
        for wert in BEISPIELE.values():
            self.assertNotIn(wert, text)
            self.assertNotIn(wert[:-4], text)


if __name__ == "__main__":
    unittest.main()
