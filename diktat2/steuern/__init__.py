"""Steuerprozess für Diktator."""

import logging

logger = logging.getLogger("diktat2.steuern")
# Einzige Quelle der Version. Jede nutzerwirksame Änderung erhöht sie (Patch, bei neuen
# Funktionen Minor) und bekommt eine Zeile in CHANGELOG.md. Alle anderen Stellen lesen von hier.
VERSION = "0.6.1"
STAND = "13.12.2026"
VERSION_TEXT = f"Diktator Version {VERSION}, Stand {STAND}"
