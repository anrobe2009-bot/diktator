"""Die globale Diktiertaste: erlaubte Belegungen, Prüfung, Namen. Ohne Systemzugriff.

Eine Belegung ist ein Text wie "strg+umschalt", "strg+alt+d", "f9" oder "strg_rechts".
Die Tastenquellen (X11, Windows) übersetzen ihre Tastencodes in die neutralen Namen unten;
die Belegung sagt, welche Namen zur Kombination gehören. Alles andere zählt als fremde Taste.
Beide Systeme liefern dieselben Namen, deshalb gilt eine Belegung auf Windows und Linux gleich.

Abgelehnt werden (mit verständlicher Meldung): Einfügen, Feststelltaste, Num-Block, Tab,
Eingabe, Esc, einzelne Buchstaben-, Ziffern- und Satzzeichentasten ohne Strg oder Alt
(WCAG 2.1.4), die Windows-/Super-Taste allein und die Leertaste allein.
"""

import logging

logger = logging.getLogger("diktat2.tastenbelegung")

STANDARD_WERT = "strg+umschalt"

# Namen der Kombinationsteile (zugleich die "Art" in der Tastenmaschine).
STRG, UMSCHALT, ALT, STRG_RECHTS = "strg", "umschalt", "alt", "strg_rechts"
MODIFIKATOREN = (STRG, UMSCHALT, ALT)
BUCHSTABEN = tuple("abcdefghijklmnopqrstuvwxyz")
ZIFFERN = tuple("0123456789")
F_TASTEN = tuple(f"f{n}" for n in range(1, 13))
LEERTASTE = "leertaste"
HAUPTTASTEN = BUCHSTABEN + ZIFFERN + F_TASTEN + (LEERTASTE,)

# Neutrale Namen, die eine Quelle liefert. Die Seitenangabe bleibt erhalten, damit
# "rechte Strg-Taste" von der linken unterscheidbar ist.
NEUTRAL_MODIFIKATOREN = {
    "strg_l": STRG, "strg_r": STRG, "umschalt_l": UMSCHALT, "umschalt_r": UMSCHALT,
    "alt_l": ALT, "alt_r": ALT,
}

# Gängige Vorschläge für die Auswahlliste: (Wert, Anzeigename, Beschreibung).
VORSCHLAEGE = (
    ("strg+umschalt", "Strg+Umschalt (Voreinstellung)",
     "Beide Tasten halten und sprechen, loslassen beendet. Zweimal kurz tippen schaltet um."),
    ("strg+umschalt+d", "Strg+Umschalt+D", "Drei Tasten gleichzeitig halten."),
    ("strg+alt+d", "Strg+Alt+D", "Drei Tasten gleichzeitig halten."),
    ("f9", "F9", "Eine einzelne Funktionstaste halten. Sie geht auch an das aktive Programm."),
    ("f8", "F8", "Eine einzelne Funktionstaste halten. Sie geht auch an das aktive Programm."),
    ("strg_rechts", "Rechte Strg-Taste",
     "Die rechte Strg-Taste halten, oder zweimal kurz tippen zum Umschalten."),
)
VORSCHLAG_WERTE = tuple(v[0] for v in VORSCHLAEGE)

_ANZEIGE = {STRG: "Strg", UMSCHALT: "Umschalt", ALT: "Alt", STRG_RECHTS: "Rechte Strg-Taste",
            LEERTASTE: "Leertaste"}

# Namen verbotener Tasten, wie die Aufnahme und die Einstellungsdatei sie nennen.
VERBOTEN = {
    "einfuegen": "Die Einfügen-Taste (Insert) ist die Bedientaste von NVDA, JAWS und Orca "
                 "und kann nicht belegt werden.",
    "feststell": "Die Feststelltaste ist die Bedientaste von Screenreadern und kann nicht "
                 "belegt werden.",
    "numblock": "Tasten des Num-Blocks (auch Num-Taste) sind Bedientasten von Screenreadern "
                "und können nicht belegt werden.",
    "tab": "Die Tab-Taste ist zum Navigieren nötig und kann nicht belegt werden.",
    "enter": "Die Eingabetaste kann nicht belegt werden.",
    "esc": "Die Esc-Taste bricht ab und kann nicht belegt werden.",
}
MELDUNG_EINZELTASTE = ("Eine einzelne Buchstaben-, Ziffern- oder Satzzeichentaste ist nicht "
                       "erlaubt, sie stört beim Schreiben. Nehmen Sie Strg oder Alt dazu, "
                       "oder wählen Sie eine Funktionstaste.")
MELDUNG_WINDOWS = ("Die Windows-Taste (Super) allein kann nicht belegt werden. Wählen Sie "
                   "eine andere Kombination.")
MELDUNG_LEERTASTE = "Die Leertaste allein kann nicht belegt werden."
MELDUNG_UNBEKANNT = ("Diese Taste wird nicht unterstützt. Erlaubt sind Buchstaben, Ziffern, "
                     "Funktionstasten F1 bis F12 und die Leertaste, mit Strg oder Alt.")
MELDUNG_NUR_UMSCHALT = ("Umschalt mit einer Buchstabentaste tippt nur einen Großbuchstaben. "
                        "Nehmen Sie Strg oder Alt dazu.")
MELDUNG_NUR_MODIFIKATOR = ("Eine Umschalttaste allein ist nicht möglich. Erlaubt sind Strg und "
                           "Umschalt zusammen, oder wählen Sie die rechte Strg-Taste in der "
                           "Liste. Strg und Alt zusammen entsprechen AltGr, Alt und Umschalt "
                           "wechselt unter Windows die Tastatursprache.")
MELDUNG_LEER = "Es wurde keine Taste gedrückt."
MELDUNG_UNGUELTIG = "Diese Belegung ist ungültig."
# Strg+Buchstabe, die in fast jedem Programm etwas anderes bedeuten; Strg+V sendet der Diktator selbst.
STRG_GESPERRT = frozenset("acvxyz")


class Belegung:
    """Eine geprüfte Belegung: Teile (Art -> neutrale Namen) und Anzeige."""

    def __init__(self, wert, teile):
        self.wert = wert
        self.teile = teile                       # {art: frozenset(neutrale Namen)}
        self.kombination = tuple(teile)          # alle Arten, die zugleich gehalten sein müssen
        self._rueck = {name: art for art, namen in teile.items() for name in namen}

    def art_von(self, name):
        """Art einer Taste (neutraler Name): ein Teil der Kombination oder 'andere'."""
        return self._rueck.get(name, "andere")

    @property
    def anzeige(self):
        return anzeige(self.wert)

    def ansage(self):
        """Der Satz nach dem Start; die Voreinstellung bleibt wörtlich wie bisher."""
        if self.wert == STANDARD_WERT:
            return "Diktator ist bereit, mit Strg und Umschalt halten und sprechen."
        if self.wert == STRG_RECHTS:
            return "Diktator ist bereit, mit der rechten Strg-Taste halten und sprechen."
        teile = [_ANZEIGE.get(t, t.upper()) for t in self.wert.split("+")]
        return f"Diktator ist bereit, mit {' und '.join(teile)} halten und sprechen."

    def __eq__(self, andere):
        return isinstance(andere, Belegung) and andere.wert == self.wert

    def __hash__(self):
        return hash(self.wert)


def anzeige(wert):
    """Lesbarer Name: 'strg+alt+d' wird 'Strg+Alt+D'."""
    if wert == STRG_RECHTS:
        return _ANZEIGE[STRG_RECHTS]
    return "+".join(_ANZEIGE.get(t, t.upper()) for t in wert.split("+"))


def _teile(modifikatoren, taste):
    teile = {}
    if STRG_RECHTS in modifikatoren:
        teile[STRG_RECHTS] = frozenset({"strg_r"})
    for art in MODIFIKATOREN:
        if art in modifikatoren:
            namen = [n for n, a in NEUTRAL_MODIFIKATOREN.items() if a == art]
            teile[art] = frozenset(namen)
    if taste is not None:
        teile[taste] = frozenset({taste})
    return teile


def aus_teilen(modifikatoren, taste=None):
    """Prüft Modifikatoren (Menge von 'strg', 'umschalt', 'alt', 'strg_rechts') und eine Taste.

    `taste` ist ein Name aus HAUPTTASTEN oder ein Name aus VERBOTEN, 'windows', 'satzzeichen',
    'unbekannt' oder None. Rückgabe (Belegung, "") oder (None, Meldung).
    """
    mods = set(modifikatoren)
    if taste in VERBOTEN:
        return None, VERBOTEN[taste]
    if taste in ("windows", "meta"):
        return None, MELDUNG_WINDOWS
    if taste == "satzzeichen" and not mods & {STRG, ALT}:
        return None, MELDUNG_EINZELTASTE
    if taste in ("satzzeichen", "unbekannt"):
        return None, MELDUNG_UNBEKANNT
    if taste is not None and taste not in HAUPTTASTEN:
        return None, MELDUNG_UNBEKANNT
    if taste is None:
        if not mods:
            return None, MELDUNG_LEER
        if mods == {STRG_RECHTS}:
            return Belegung(STRG_RECHTS, _teile(mods, None)), ""
        if mods == {STRG, UMSCHALT}:
            return Belegung(STANDARD_WERT, _teile(mods, None)), ""
        return None, MELDUNG_NUR_MODIFIKATOR
    if STRG_RECHTS in mods:
        return None, MELDUNG_UNBEKANNT
    if taste in F_TASTEN:
        wert = "+".join([m for m in MODIFIKATOREN if m in mods] + [taste])
        return Belegung(wert, _teile(mods, taste)), ""
    # Buchstabe, Ziffer oder Leertaste: nur mit Strg oder Alt (WCAG 2.1.4).
    if not mods:
        return None, (MELDUNG_LEERTASTE if taste == LEERTASTE else MELDUNG_EINZELTASTE)
    if not mods & {STRG, ALT}:
        return None, MELDUNG_NUR_UMSCHALT
    if mods == {STRG} and taste in STRG_GESPERRT:
        return None, (f"Strg+{taste.upper()} ist in fast jedem Programm belegt "
                      "(Strg+V sendet der Diktator selbst). Nehmen Sie Alt oder Umschalt dazu.")
    wert = "+".join([m for m in MODIFIKATOREN if m in mods] + [taste])
    if "strg" in mods and "umschalt" in mods and taste == "v":
        return None, "Strg+Umschalt+V sendet der Diktator selbst im Terminal und kann nicht belegt werden."
    return Belegung(wert, _teile(mods, taste)), ""


_ALIASE = {"insert": "einfuegen", "einfügen": "einfuegen", "einfg": "einfuegen",
           "capslock": "feststell", "caps_lock": "feststell", "feststelltaste": "feststell",
           "numlock": "numblock", "num_lock": "numblock", "return": "enter", "eingabe": "enter",
           "escape": "esc", "super": "windows", "win": "windows", "space": LEERTASTE}


def _alias(token):
    if token.startswith(("kp_", "num", "numpad")):
        return "numblock"
    return _ALIASE.get(token, token)


def pruefen(wert):
    """Prüft einen gespeicherten Text. Rückgabe (Belegung, "") oder (None, Meldung)."""
    if not isinstance(wert, str):
        return None, MELDUNG_UNGUELTIG
    text = wert.strip().lower()
    if text == STRG_RECHTS:
        return aus_teilen({STRG_RECHTS})
    teile = text.split("+") if text else []
    if not teile or len(set(teile)) != len(teile):
        return None, MELDUNG_UNGUELTIG
    mods = {t for t in teile if t in MODIFIKATOREN}
    rest = [_alias(t) for t in teile if t not in MODIFIKATOREN]
    if len(rest) > 1:
        return None, MELDUNG_UNGUELTIG
    return aus_teilen(mods, rest[0] if rest else None)


def standard():
    belegung, _ = pruefen(STANDARD_WERT)
    return belegung


def aus_einstellungen(pfad=None):
    """Die gespeicherte Belegung; fehlt der Schlüssel oder ist er ungültig, die Voreinstellung."""
    from kern import einstellungen
    try:
        wert = einstellungen.laden(pfad).diktiertaste
        belegung, meldung = pruefen(wert)
    except Exception:
        logger.exception("Diktiertaste nicht lesbar, Voreinstellung wird verwendet")
        return standard()
    if belegung is None:
        logger.warning("Diktiertaste ungültig (%s), Voreinstellung wird verwendet", meldung)
        return standard()
    return belegung


# ---- Übersetzung der Systemcodes in neutrale Namen (rein, mit Tabellen) ----

def name_von_keysym(symbol):
    """Neutraler Name zu einem X11-Keysym (Zahl) oder None, wenn die Taste keinen hat."""
    tabelle = _KEYSYM
    if symbol in tabelle:
        return tabelle[symbol]
    if 0x61 <= symbol <= 0x7A:
        return chr(symbol)
    if 0x41 <= symbol <= 0x5A:
        return chr(symbol).lower()
    if 0x30 <= symbol <= 0x39:
        return chr(symbol)
    if 0xFFBE <= symbol <= 0xFFC9:
        return f"f{symbol - 0xFFBE + 1}"
    return None


_KEYSYM = {0xFFE3: "strg_l", 0xFFE4: "strg_r", 0xFFE1: "umschalt_l", 0xFFE2: "umschalt_r",
           0xFFE9: "alt_l", 0xFFEA: "alt_r", 0x20: LEERTASTE}


def name_von_vk(vk):
    """Neutraler Name zu einem Windows-Tastencode oder None."""
    if vk in _VK:
        return _VK[vk]
    if 0x41 <= vk <= 0x5A:
        return chr(vk).lower()
    if 0x30 <= vk <= 0x39:
        return chr(vk)
    if 0x70 <= vk <= 0x7B:
        return f"f{vk - 0x70 + 1}"
    return None


_VK = {0x11: "strg_l", 0xA2: "strg_l", 0xA3: "strg_r", 0x10: "umschalt_l", 0xA0: "umschalt_l",
       0xA1: "umschalt_r", 0x12: "alt_l", 0xA4: "alt_l", 0xA5: "alt_r", 0x20: LEERTASTE}
