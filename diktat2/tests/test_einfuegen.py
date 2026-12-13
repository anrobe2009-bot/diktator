from tests import stille  # noqa: F401

import contextlib
import io
import unittest

from einfuegen import ablauf
from einfuegen import __main__ as einstieg

GEHEIM = "Geheimer Diktattext 4711"


class Ausfuehrer:
    """Ersatz für den Systemaufruf: merkt sich alle Aufrufe, startet nichts Echtes."""

    def __init__(self, zwischenablage=b"alt", scheitert=()):
        self.aufrufe = []
        self.zwischenablage = zwischenablage
        self.scheitert = tuple(scheitert)
        self.gesetzt = []

    def __call__(self, befehl, eingabe=None):
        self.aufrufe.append((list(befehl), eingabe))
        if befehl[0] in self.scheitert or (befehl[0], befehl[-1]) in self.scheitert:
            return 1, b""
        if befehl == ablauf.LESEN:
            return 0, self.zwischenablage
        if befehl == ablauf.SCHREIBEN:
            self.gesetzt.append(eingabe)
        return 0, b""

    def befehle(self):
        return [aufruf[0] for aufruf in self.aufrufe]


def einfuegen_mit(text, terminal=False, ausfuehrer=None):
    ausfuehrer = ausfuehrer if ausfuehrer is not None else Ausfuehrer()
    pausen = []
    erfolg = ablauf.einfuegen(text, terminal, ausfuehrer, schlafen=pausen.append)
    return erfolg, ausfuehrer, pausen


class EinfuegenTest(unittest.TestCase):
    def test_reihenfolge_der_aufrufe(self):
        erfolg, aus, pausen = einfuegen_mit("Hallo Welt")
        self.assertTrue(erfolg)
        self.assertEqual(aus.befehle(),
                         [ablauf.ZIELE, ablauf.LESEN, ablauf.SCHREIBEN, ablauf.TASTE,
                          ablauf.SCHREIBEN])
        self.assertEqual(aus.gesetzt, ["Hallo Welt".encode(), b"alt"])
        self.assertEqual(pausen, [ablauf.WARTEZEIT])
        self.assertEqual(ablauf.WARTEZEIT, 0.5)

    def test_normale_taste(self):
        _, aus, _ = einfuegen_mit("Hallo")
        self.assertIn("ctrl+v", aus.befehle()[3])
        self.assertEqual(aus.befehle()[3][:2], ["xdotool", "key"])

    def test_terminal_nimmt_strg_umschalt_v(self):
        erfolg, aus, _ = einfuegen_mit("Hallo", terminal=True)
        self.assertTrue(erfolg)
        self.assertIn("ctrl+shift+v", aus.befehle()[3])
        self.assertNotIn("ctrl+v", aus.befehle()[3])

    def test_leerer_text_tut_nichts(self):
        erfolg, aus, pausen = einfuegen_mit("")
        self.assertFalse(erfolg)
        self.assertEqual(aus.aufrufe, [])
        self.assertEqual(pausen, [])

    def test_leere_zwischenablage_wird_nicht_zurueckgesetzt(self):
        erfolg, aus, _ = einfuegen_mit("Hallo", ausfuehrer=Ausfuehrer(zwischenablage=b""))
        self.assertTrue(erfolg)
        self.assertEqual(aus.befehle(),
                         [ablauf.ZIELE, ablauf.LESEN, ablauf.SCHREIBEN, ablauf.TASTE])

    def test_sicherung_scheitert_ist_kein_abbruch(self):
        erfolg, aus, _ = einfuegen_mit("Hallo", ausfuehrer=Ausfuehrer(scheitert=[("xclip", "-o")]))
        self.assertTrue(erfolg)
        self.assertEqual(aus.gesetzt, [b"Hallo"])

    def test_fehler_beim_setzen_stellt_zwischenablage_wieder_her(self):
        aus = Ausfuehrer(zwischenablage=b"alt")

        def ausfuehrer(befehl, eingabe=None):
            if befehl == ablauf.SCHREIBEN and eingabe != b"alt":
                aus.aufrufe.append((list(befehl), eingabe))
                return 1, b""
            return aus(befehl, eingabe)

        with self.assertLogs("diktat2.einfuegen.ablauf", "ERROR"):
            erfolg = ablauf.einfuegen("Hallo", False, ausfuehrer, schlafen=lambda _: None)
        self.assertFalse(erfolg)
        self.assertNotIn(ablauf.TASTE, aus.befehle())
        self.assertEqual(aus.aufrufe[-1], (ablauf.SCHREIBEN, b"alt"))

    def test_fehler_bei_taste_stellt_zwischenablage_wieder_her(self):
        aus = Ausfuehrer(zwischenablage=b"alt", scheitert=["xdotool"])
        with self.assertLogs("diktat2.einfuegen.ablauf", "ERROR"):
            erfolg, _, pausen = einfuegen_mit("Hallo", ausfuehrer=aus)
        self.assertFalse(erfolg)
        self.assertEqual(pausen, [])
        self.assertEqual(aus.aufrufe[-1], (ablauf.SCHREIBEN, b"alt"))

    def test_ausnahme_stellt_zwischenablage_wieder_her(self):
        aus = Ausfuehrer(zwischenablage=b"alt")

        def ausfuehrer(befehl, eingabe=None):
            if befehl[0] == "xdotool":
                raise RuntimeError("kaputt")
            return aus(befehl, eingabe)

        with self.assertLogs("diktat2.einfuegen.ablauf", "ERROR"):
            erfolg = ablauf.einfuegen("Hallo", False, ausfuehrer, schlafen=lambda _: None)
        self.assertFalse(erfolg)
        self.assertEqual(aus.aufrufe[-1], (ablauf.SCHREIBEN, b"alt"))

    def test_kein_text_im_protokoll(self):
        with self.assertLogs("diktat2.einfuegen.ablauf", "INFO") as erfasst:
            einfuegen_mit(GEHEIM)
        with self.assertLogs("diktat2.einfuegen.ablauf", "INFO") as erfasst_fehler:
            einfuegen_mit(GEHEIM, ausfuehrer=Ausfuehrer(scheitert=["xdotool"]))
        for eintrag in erfasst.output + erfasst_fehler.output:
            self.assertNotIn("Geheim", eintrag)
            self.assertNotIn("4711", eintrag.replace(str(len(GEHEIM)), ""))
        self.assertTrue(any(str(len(GEHEIM)) in zeile for zeile in erfasst.output))


class MehrformatTest(unittest.TestCase):
    """Bild und Dateiliste überstehen das Einfügen; Rücksetzfehler sind kein FEHLER."""

    def ablage(self, ziele, daten, rueck_code=0, rueck_ausnahme=False):
        aufrufe = []

        def ausfuehrer(befehl, eingabe=None):
            aufrufe.append((list(befehl), eingabe))
            if befehl == ablauf.ZIELE:
                return 0, ziele
            if befehl[:4] == ablauf.LESEN and "-t" in befehl:
                return 0, daten.get(befehl[-1], b"")
            if befehl == ablauf.LESEN:
                return 0, daten.get("text", b"")
            if befehl[0] == "xclip" and eingabe is not None and eingabe != b"Hallo":
                if rueck_ausnahme:
                    raise OSError("kaputt")
                return rueck_code, b""
            return 0, b""

        return ausfuehrer, aufrufe

    def test_bild_wird_als_png_zurueckgesetzt(self):
        ausfuehrer, aufrufe = self.ablage(b"TARGETS\nimage/png\ntext/html\n",
                                          {"image/png": b"\x89PNGdaten"})
        self.assertTrue(ablauf.einfuegen("Hallo", False, ausfuehrer, schlafen=lambda _: None))
        self.assertEqual(aufrufe[-1], (ablauf.SCHREIBEN + ["-t", "image/png"], b"\x89PNGdaten"))

    def test_dateiliste_wird_als_uri_liste_zurueckgesetzt(self):
        ausfuehrer, aufrufe = self.ablage(b"TARGETS\ntext/uri-list\nUTF8_STRING\n",
                                          {"text/uri-list": b"file:///tmp/a\r\n"})
        self.assertTrue(ablauf.einfuegen("Hallo", False, ausfuehrer, schlafen=lambda _: None))
        self.assertEqual(aufrufe[-1][0], ablauf.SCHREIBEN + ["-t", "text/uri-list"])
        self.assertEqual(aufrufe[-1][1], b"file:///tmp/a\r\n")

    def test_nur_text_bleibt_beim_alten_weg(self):
        ausfuehrer, aufrufe = self.ablage(b"TARGETS\nUTF8_STRING\ntext/plain\n",
                                          {"text": b"alt"})
        self.assertTrue(ablauf.einfuegen("Hallo", False, ausfuehrer, schlafen=lambda _: None))
        self.assertEqual(aufrufe[-1], (ablauf.SCHREIBEN, b"alt"))

    def test_ungueltiger_formatname_wird_nicht_an_xclip_gegeben(self):
        ausfuehrer, aufrufe = self.ablage(b"image/png; rm -rf\n", {"text": b"alt"})
        ablauf.einfuegen("Hallo", False, ausfuehrer, schlafen=lambda _: None)
        self.assertTrue(all("rm -rf" not in " ".join(a[0]) for a in aufrufe))

    def test_ruecksetzfehler_ist_kein_fehler_nur_log(self):
        ausfuehrer, _ = self.ablage(b"", {"text": b"alt"}, rueck_code=1)
        with self.assertLogs("diktat2.einfuegen.ablauf", "ERROR") as erfasst:
            erfolg = ablauf.einfuegen("Hallo", False, ausfuehrer, schlafen=lambda _: None)
        self.assertTrue(erfolg)
        self.assertTrue(any("nicht zurückgesetzt" in z for z in erfasst.output))

    def test_ruecksetzausnahme_ist_kein_fehler_nur_log(self):
        ausfuehrer, _ = self.ablage(b"", {"text": b"alt"}, rueck_ausnahme=True)
        with self.assertLogs("diktat2.einfuegen.ablauf", "ERROR"):
            erfolg = ablauf.einfuegen("Hallo", False, ausfuehrer, schlafen=lambda _: None)
        self.assertTrue(erfolg)

    def test_einstieg_meldet_fertig_trotz_ruecksetzfehler(self):
        ausfuehrer, _ = self.ablage(b"", {"text": b"alt"}, rueck_code=1)
        ausgang = io.StringIO()
        with contextlib.redirect_stderr(io.StringIO()), \
                self.assertLogs("diktat2.einfuegen.ablauf", "ERROR"):
            code = einstieg.haupt([], io.StringIO("Hallo\n"), ausgang, ausfuehrer)
        self.assertEqual((code, ausgang.getvalue()), (0, "FERTIG\n"))


class EinstiegTest(unittest.TestCase):
    def lauf(self, text, argumente=(), ausfuehrer=None):
        ausgang = io.StringIO()
        with contextlib.redirect_stderr(io.StringIO()):
            code = einstieg.haupt(list(argumente), io.StringIO(text), ausgang,
                                  ausfuehrer or Ausfuehrer())
        return code, ausgang.getvalue()

    def test_erfolg_schreibt_fertig(self):
        code, ausgabe = self.lauf("Hallo\n")
        self.assertEqual((code, ausgabe), (0, "FERTIG\n"))

    def test_fehler_schreibt_fehler(self):
        with self.assertLogs("diktat2.einfuegen.ablauf", "ERROR"):
            code, ausgabe = self.lauf("Hallo", ausfuehrer=Ausfuehrer(scheitert=["xdotool"]))
        self.assertEqual((code, ausgabe), (1, "FEHLER\n"))

    def test_leere_eingabe_schreibt_fehler(self):
        code, ausgabe = self.lauf("\n")
        self.assertEqual((code, ausgabe), (1, "FEHLER\n"))

    def test_option_terminal_und_abschliessender_umbruch(self):
        aus = Ausfuehrer()
        code, _ = self.lauf("Hallo\n", ["--terminal"], aus)
        self.assertEqual(code, 0)
        self.assertIn("ctrl+shift+v", aus.befehle()[3])
        self.assertEqual(aus.gesetzt[0], b"Hallo")


if __name__ == "__main__":
    unittest.main()
