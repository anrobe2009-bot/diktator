from tests import stille  # noqa: F401

import logging
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from kern.protokoll import protokoll_einrichten


class ProtokollTest(unittest.TestCase):
    def tearDown(self):
        logger = logging.getLogger("diktat2")
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()

    def test_datei_und_wiederholter_aufruf(self):
        datei = Path(os.environ["DIKTAT2_LOG_DATEI"])
        logger = protokoll_einrichten()
        self.assertIs(logger, protokoll_einrichten())
        logger.error("Prüfung mit Umlaut")
        self.assertEqual(datei.read_text(encoding="utf-8").count("Prüfung mit Umlaut"), 1)

    def test_standardpfad_ohne_zugriff_auf_echtes_home(self):
        zuhause = Path(os.environ["DIKTAT2_LOG_DATEI"]).parent / "zuhause"
        with patch.dict(os.environ), patch("kern.protokoll.Path.home", return_value=zuhause):
            os.environ.pop("DIKTAT2_LOG_DATEI", None)
            protokoll_einrichten().info("Standardpfad")
        self.assertIn("Standardpfad", (zuhause / ".local/share/diktat2/diktat2.log").read_text())

    def test_rechte_und_rotation(self):
        import stat
        import tempfile
        with tempfile.TemporaryDirectory() as ordner, patch.dict(os.environ):
            datei = Path(ordner) / "neu" / "diktat2.log"
            os.environ["DIKTAT2_LOG_DATEI"] = str(datei)
            logger = protokoll_einrichten()
            handler = next(h for h in logger.handlers if h.name == "diktat2.datei")
            self.assertEqual(handler.maxBytes, 1_000_000)
            self.assertEqual(handler.backupCount, 3)
            logger.info("x")
            self.assertEqual(stat.S_IMODE(datei.parent.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(datei.stat().st_mode), 0o600)
            handler.doRollover()
            logger.info("y")
            self.assertTrue(datei.with_name("diktat2.log.1").exists())
            self.assertEqual(stat.S_IMODE(datei.stat().st_mode), 0o600)

    def test_stille_umgebung(self):
        self.assertEqual(os.environ["QT_QPA_PLATFORM"], "offscreen")
        self.assertEqual(os.environ["NO_AT_BRIDGE"], "1")
        self.assertEqual(os.environ["QT_ACCESSIBILITY"], "0")
        self.assertNotIn("DISPLAY", os.environ)
        self.assertNotIn("WAYLAND_DISPLAY", os.environ)
