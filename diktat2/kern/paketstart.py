"""Startschritte des Windows-Pakets: Modell prüfen und laden, jeweils mit Frist und Ansage."""

import logging

from kern import einstellungen, erkennen, linux_pruefung, paketpruefung

logger = logging.getLogger("diktat2.paketstart")
FRIST_PRUEFUNG = 30.0    # Größe und SHA-256 von rund 484 MB
FRIST_LADEN = 40.0       # Whisper small auf der CPU
TEXT_PRUEFUNG_ZEIT = ("Die Prüfung des Spracherkennungsmodells dauert zu lange. "
                      "Bitte Diktator neu starten oder neu installieren.")
TEXT_LADEN_ZEIT = ("Das Spracherkennungsmodell lädt zu langsam. "
                   "Bitte Diktator neu starten.")


def _laden(modellname):
    try:
        erkennen.modell_laden(modellname)
    except erkennen.ErkennungsFehler:
        raise paketpruefung.PaketFehler(
            f"Das Spracherkennungsmodell {modellname} lässt sich nicht laden. "
            "Bitte in den Einstellungen small wählen oder Diktator neu installieren.") from None


def vorstart(ablauf):
    """Läuft nur im Paket; wirft PaketFehler oder StartFehler (beide schon hörbar gemacht)."""
    if not paketpruefung.ist_paket():
        return
    ablauf.ausfuehren("modellpruefung",
                      lambda abbruch: paketpruefung.pruefen(abbruch=abbruch),
                      FRIST_PRUEFUNG, TEXT_PRUEFUNG_ZEIT)
    try:
        name = einstellungen.laden(erkennen.EINSTELLUNGEN_DATEI).modell
    except Exception:
        logger.exception("Einstellungen nicht lesbar, Modell small wird geladen")
        name = paketpruefung.MODELL_NAME
    ablauf.ausfuehren("modellladen", lambda _abbruch: _laden(name),
                      FRIST_LADEN, TEXT_LADEN_ZEIT)


def linux_vorstart(ablauf):
    """Vorstart des Linux-Pakets: erst Systemprogramme (mit Ansage), dann Modell prüfen und laden."""
    linux_pruefung.pruefen(ablauf.ansage)
    vorstart(ablauf)
