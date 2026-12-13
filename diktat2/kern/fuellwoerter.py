"""Füllwörter aus erkanntem Text entfernen, ohne Netz oder KI."""

import logging
import re
import unicodedata

logger = logging.getLogger("diktat2.fuellwoerter")

STANDARD_WOERTER = ("ä", "äh", "ähh", "ähm", "ähem", "öh", "öhm",
                    "hm", "hmm", "mhm", "mmh")
_MARKER = "\x00"
_SATZANFANG = "\x01"
_RESTE = r",\-‐‑‒–—"
_UMGEBUNG = re.compile(
    rf"(?:[ \t]*[{_RESTE}])*[ \t]*{_MARKER}(?:[ \t]*[{_RESTE}])*")
_SATZBEGINN = re.compile(r"[.!?…][\s\]\"”»’)\]]*$")
_OEFFNEND = re.compile(r"[\s\"“„'‘‚(\[]+$")


def _muster(zusaetzlich):
    eigene = [wort for wort in re.split(r"[\s,;]+", zusaetzlich.strip()) if wort]
    if not eigene:
        woerter = STANDARD_WOERTER
    else:
        nach_kleinschreibung = {wort.casefold(): wort for wort in STANDARD_WOERTER + tuple(eigene)}
        woerter = tuple(nach_kleinschreibung.values())
    alternativen = "|".join(re.escape(wort) for wort in sorted(woerter, key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{alternativen})(?!\w)", re.IGNORECASE)


def _ist_satzanfang(vortext):
    vortext = _OEFFNEND.sub("", vortext.rstrip())
    return not vortext or bool(_SATZBEGINN.search(vortext))


def _nur_satzzeichen(text):
    return not text or all(zeichen.isspace() or unicodedata.category(zeichen).startswith("P")
                           for zeichen in text)


def entfernen(text, zusaetzlich=""):
    """Bereinigten Text liefern und ausschließlich die Anzahl protokollieren."""
    markiert, anzahl = _muster(zusaetzlich).subn(_MARKER, text)
    logger.info("Füllwörter entfernt: %d", anzahl)
    if not anzahl:
        return text

    def umgebung_entfernen(treffer):
        vortext = treffer.string[:treffer.start()]
        return _SATZANFANG if _ist_satzanfang(vortext) else ""

    bereinigt = _UMGEBUNG.sub(umgebung_entfernen, markiert)
    bereinigt = re.sub(r"[ \t]+", " ", bereinigt)
    bereinigt = re.sub(r",[ \t]*(?=,)", "", bereinigt)
    bereinigt = re.sub(r"[ \t]*,[ \t]*(?=$|[.!?…])", "", bereinigt)
    bereinigt = re.sub(r"(^|[.!?…][ \t]+),[ \t]*", r"\1", bereinigt)
    bereinigt = re.sub(r"[ \t]+([,.!?;:…])", r"\1", bereinigt)

    def grossschreiben(treffer):
        return treffer.group(1) + treffer.group(2).upper()

    bereinigt = re.sub(rf"{_SATZANFANG}([ \t\"“„'‘‚(\[]*)([^\W\d_])",
                       grossschreiben, bereinigt)
    bereinigt = bereinigt.replace(_SATZANFANG, "").strip()
    return "" if _nur_satzzeichen(bereinigt) else bereinigt
