"""Eigenständiges Einstellungsfenster. Der Diktierkern lädt Qt nur hierfür.

Bedienung nur mit der Tastatur ist die Hauptsache: jedes Element hat Namen und Beschreibung,
die Tab-Reihenfolge wird ausdrücklich gesetzt, Meldungen stehen zusätzlich in einem
fokussierbaren, schreibgeschützten Statusfeld (nicht nur in einem Ansage-Ereignis).
"""

import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

import plattform
from plattform import autostart as autostart_modul
from kern import ausgaenge, einstellungen, hilfe, openrouter, schluessel as schluesselablage
from kern import letzter_motor, schluesselpruefung, tastenbelegung, ueber_text, vorleser
try:
    from .steuern import STAND, VERSION, VERSION_TEXT
except ImportError:     # gepacktes Windows-Paket: die Module liegen ohne Paket "diktat2" nebeneinander
    from steuern import STAND, VERSION, VERSION_TEXT

logger = logging.getLogger("diktat2.einstellungsmenue")
# Dasselbe Skript wie der Starter "Diktator aus": beendet alle Prozesse der Kette hörbar.
STOPP_SKRIPT = Path(__file__).resolve().parents[1] / "tools" / "diktator_stop.sh"
STIL_DATEI = Path(__file__).resolve().with_name("einstellungen.qss")
HAKEN_BILD = Path(__file__).resolve().with_name("haken.svg")
BEENDEN_FRIST_MS = 20000
# Farben des Fensters; die Kontrastprüfung im Test liest genau diese Werte (WCAG AA, 4,5:1).
FARBEN = {
    "Window": "#16212d", "WindowText": "#ffffff", "Base": "#0c141e",
    "AlternateBase": "#16212d", "Text": "#ffffff", "Button": "#26394e",
    "ButtonText": "#ffffff", "Highlight": "#a8ddff", "HighlightedText": "#0c141e",
    "PlaceholderText": "#ccd7e4",
}
FARBEN_DEAKTIVIERT = {"WindowText": "#b5c3d3", "Text": "#b5c3d3", "ButtonText": "#b5c3d3"}
FOKUSFARBE = "#ffd479"
# Motorzeile: Hintergrund, Schrift (auch Rahmen). Ruhig auf dunklem Grund; Art steht zusätzlich
# als Wort und Symbol im Text, die Farbe ist nur Zugabe.
MOTOR_FARBEN = {"ki": ("#0c141e", "#ffd479"), "lokal": ("#0c141e", "#a8ddff"),
                "rueckfall": ("#0c141e", "#ffb3b3"), "leer": ("#0c141e", "#ccd7e4")}


def alt_taste(text):
    """Der Alt-Buchstabe einer Beschriftung mit &, klein; leer ohne Kürzel."""
    stelle = text.find("&")
    return text[stelle + 1].lower() if 0 <= stelle < len(text) - 1 else ""


def leuchtdichte(farbe):
    """Relative Leuchtdichte einer Farbe #rrggbb nach WCAG."""
    teile = []
    for stelle in (1, 3, 5):
        wert = int(farbe[stelle:stelle + 2], 16) / 255
        teile.append(wert / 12.92 if wert <= 0.03928 else ((wert + 0.055) / 1.055) ** 2.4)
    return 0.2126 * teile[0] + 0.7152 * teile[1] + 0.0722 * teile[2]


def kontrast(vordergrund, hintergrund):
    hell, dunkel = sorted((leuchtdichte(vordergrund), leuchtdichte(hintergrund)), reverse=True)
    return (hell + 0.05) / (dunkel + 0.05)


def _abspielen(werte, ziel=None):
    """Spielt Töne über pw-play oder paplay, optional auf einem bestimmten Ausgang."""
    from ton import klang, wiedergabe
    if plattform.ist_windows():
        import winsound
        winsound.PlaySound(klang.wav_aus(werte), winsound.SND_MEMORY)   # nur das Standardgerät
        return True
    werkzeug = wiedergabe.werkzeug_suchen()
    if werkzeug is None:
        return False
    ziel = wiedergabe.ziel_pruefen(ziel)
    with tempfile.NamedTemporaryFile(suffix=".wav") as datei:
        datei.write(klang.wav_aus(werte))
        datei.flush()
        befehl = [werkzeug]
        if ziel:
            befehl.append("--target" if werkzeug == "pw-play" else f"--device={ziel}")
            if werkzeug == "pw-play":
                befehl.append(ziel)
        subprocess.run(befehl + [datei.name], timeout=5, check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def ton_spielen(gut):
    """Kurzer Ton für gut oder Fehler; ohne Abspielwerkzeug bleibt es still."""
    try:
        from ton import klang
        lautstaerke = klang.lautstaerke_lesen()
        _abspielen(klang.werte_start(lautstaerke) if gut else klang.werte_fehler(lautstaerke))
    except (ImportError, OSError, subprocess.SubprocessError):
        logger.exception("Ton für die Schlüsselprüfung nicht abspielbar.")


def ton_probe(lautstaerke, ziel=None):
    """Probeton: der bestehende Startton in gewählter Lautstärke auf dem gewählten Ausgang.

    Läuft in einem eigenen Faden, damit die Bedienung nicht wartet.
    """
    def lauf():
        try:
            from ton import klang
            _abspielen(klang.werte_start(lautstaerke), ziel)
        except (ImportError, OSError, subprocess.SubprocessError):
            logger.exception("Probeton nicht abspielbar.")

    threading.Thread(target=lauf, daemon=True).start()


def oeffnen():
    try:
        from PySide6 import QtCore, QtGui, QtWidgets
    except ImportError:
        logger.error("Einstellungsfenster benötigt PySide6.")
        print("Das Einstellungsfenster benötigt PySide6.", file=sys.stderr)
        return 1
    if not any(os.environ.get(name) for name in ("DISPLAY", "WAYLAND_DISPLAY")):
        logger.error("Einstellungsfenster benötigt eine grafische Sitzung.")
        print("Das Einstellungsfenster benötigt eine grafische Sitzung.", file=sys.stderr)
        return 1

    app = QtCore.QCoreApplication.instance()
    if app is None:
        app = QtWidgets.QApplication(["Diktator Einstellungen"])
        app.setStyle("Fusion")
        schrift = app.font()
        schrift.setPointSizeF(max(16.0, schrift.pointSizeF() * 1.8))
        app.setFont(schrift)
        palette = QtGui.QPalette()
        for rolle, farbe in FARBEN.items():
            palette.setColor(getattr(QtGui.QPalette.ColorRole, rolle), QtGui.QColor(farbe))
        for rolle, farbe in FARBEN_DEAKTIVIERT.items():
            palette.setColor(QtGui.QPalette.ColorGroup.Disabled,
                             getattr(QtGui.QPalette.ColorRole, rolle), QtGui.QColor(farbe))
        app.setPalette(palette)
    if app.property("diktatBasisPunkt") is None:
        app.setProperty("diktatBasisPunkt", app.font().pointSizeF())
    basis_punkt = float(app.property("diktatBasisPunkt"))

    def stil_anwenden(punkt):
        """Stildatei laden; die Grundschrift (SCHRIFT_PT) steht nur hier, der Rest in der Datei."""
        try:
            vorlage = STIL_DATEI.read_text(encoding="utf-8")
        except OSError:
            logger.exception("Stildatei des Einstellungsfensters nicht lesbar.")
            return
        app.setStyleSheet(vorlage.replace("HAKEN_BILD", HAKEN_BILD.as_posix())
                          .replace("SCHRIFT_PT pt", f"{punkt:.1f}pt"))

    stil_anwenden(basis_punkt)
    logger.info("Einstellungsfenster geöffnet.")

    auswahl = einstellungen.laden()
    pruefer = {"schliessen": None, "skalieren": None}

    class Fenster(QtWidgets.QDialog):
        def reject(self):
            """Esc, Fensterkreuz und Schließen fragen bei ungespeicherten Änderungen nach."""
            if pruefer["schliessen"] is None or pruefer["schliessen"]():
                super().reject()

        def resizeEvent(self, ereignis):
            super().resizeEvent(ereignis)
            if pruefer["skalieren"] is not None:
                pruefer["skalieren"](ereignis.size())

    dialog = Fenster()
    dialog.setWindowTitle(f"Diktator – Einstellungen, Version {VERSION}")
    dialog.setAccessibleName("Diktator – Einstellungen")
    dialog.setAccessibleDescription(
        "Einstellungen des Diktators. F1 liest die Hilfe, Escape schließt.")
    dialog.setWindowFlag(QtCore.Qt.WindowType.WindowMaximizeButtonHint, True)   # Vollbild-Knopf
    dialog.setSizeGripEnabled(True)
    layout = QtWidgets.QVBoxLayout(dialog)
    seitenlayouts = []
    knopfzeilen = []
    basis = {"punkt": basis_punkt, "faktor": 1.0, "standard": None}

    def abstaende_anpassen():
        """Abstände als Bruchteile der Zeilenhöhe: sie wachsen mit der Schrift, keine Pixelwerte."""
        zeile = dialog.fontMetrics().lineSpacing()
        layout.setContentsMargins(zeile // 2, zeile // 3, zeile // 2, zeile // 3)
        layout.setSpacing(zeile // 3)
        for spalte, formular in seitenlayouts:
            spalte.setContentsMargins(zeile // 2, zeile // 3, zeile // 2, zeile // 3)
            spalte.setSpacing(zeile // 2)
            formular.setVerticalSpacing(zeile * 2 // 3)
            formular.setHorizontalSpacing(zeile)
        for reihe in knopfzeilen:
            reihe.setSpacing(zeile // 2)

    def zeilenhoehe(widget, zeilen):
        """Höhe für ein paar Textzeilen, aus der Schrift berechnet statt in Pixeln festgelegt."""
        rahmen = widget.frameWidth() * 2 + widget.document().documentMargin() * 2
        return int(widget.fontMetrics().lineSpacing() * zeilen + rahmen) + 8

    def lesefeld(name, beschreibung, zeilen):
        """Schreibgeschütztes, fokussierbares Textfeld: Screenreader lesen Name und Inhalt."""
        feld_ = QtWidgets.QPlainTextEdit()
        feld_.setReadOnly(True)
        feld_.setTabChangesFocus(True)
        feld_.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        feld_.setAccessibleName(name)
        feld_.setAccessibleDescription(beschreibung)
        feld_.setMaximumHeight(zeilenhoehe(feld_, zeilen))
        return feld_

    # Ganz oben, einzeilig, immer sichtbar: womit zuletzt geschrieben wurde.
    motor_anzeige = QtWidgets.QLineEdit()
    motor_anzeige.setObjectName("motoranzeige")
    motor_anzeige.setReadOnly(True)
    motor_anzeige.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
    motor_anzeige.setAccessibleName("Aktueller Motor")
    motor_anzeige.setAccessibleDescription(
        "Zeigt, womit zuletzt geschrieben wurde. Mit Tab erreichbar.")
    layout.addWidget(motor_anzeige)
    tabs = QtWidgets.QTabWidget()
    tabs.setAccessibleName("Einstellungskategorien")
    tabs.setAccessibleDescription("Mit den Pfeiltasten oder Strg+Tab die Kategorie wechseln.")
    tabs.tabBar().setAccessibleName("Einstellungskategorien")
    tabs.setDocumentMode(True)
    # Keine Bildlaufknöpfe in der Reiterleiste (sie wären zusätzliche Tab-Halte): auf schmalen
    # Fenstern werden die Reiter schmaler und kürzen den Text, die Namen bleiben vollständig.
    tabs.setUsesScrollButtons(False)
    tabs.setElideMode(QtCore.Qt.TextElideMode.ElideRight)
    layout.addWidget(tabs, 1)
    status = lesefeld(
        "Status", "Meldungen der Einstellungen. Mit den Pfeiltasten lesen, Tab geht weiter.", 2)
    status.setObjectName("status")
    status.setPlainText("Bereit. F1 öffnet die Hilfe.")
    layout.addWidget(status)

    def motor_aktualisieren():
        """Eine Zeile: „Motor: Symbol Name“. Art steht in Text und Symbol, die Farbe ist Zugabe."""
        zustand = letzter_motor.lesen()
        a = letzter_motor.anzeige(zustand)
        if motor_anzeige.property("motorart") != a["art"]:
            # Die Farben stehen in einstellungen.qss (Eigenschaft motorart), nicht im Code.
            motor_anzeige.setProperty("motorart", a["art"])
            motor_anzeige.style().unpolish(motor_anzeige)
            motor_anzeige.style().polish(motor_anzeige)
        text = f"Motor: {a['form']} {a['text']}"
        if a["hinweis"]:
            text += f" – {a['hinweis']}"
        if motor_anzeige.text() != text:
            motor_anzeige.setText(text)
            motor_anzeige.setCursorPosition(0)
            motor_anzeige.setAccessibleDescription(letzter_motor.ansage_text(zustand))

    def meldung(text, fokus=False):
        """Meldung im Statusfeld und als Ansage-Ereignis; `fokus` legt den Fokus ins Statusfeld.

        Das Ereignis erreicht nicht jeden Screenreader. Das Statusfeld ist der sichere Weg:
        wer den Fokus dort hat, hört den Text, und er bleibt mit Tab nachlesbar.
        """
        status.setPlainText(text)
        if hasattr(QtGui, "QAccessibleAnnouncementEvent"):
            QtGui.QAccessible.updateAccessibility(QtGui.QAccessibleAnnouncementEvent(status, text))
        if fokus:
            status.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)

    class Seite(QtWidgets.QScrollArea):
        """Eine Reiterseite. Sie meldet ihre volle Inhaltsgröße; nur bei kleinem Fenster scrollt sie."""

        def sizeHint(self):
            inhalt = self.widget()
            if inhalt is None:
                return super().sizeHint()
            rahmen = self.frameWidth() * 2
            return inhalt.sizeHint() + QtCore.QSize(rahmen, rahmen)

    def seite(name, titel, untertitel, dehnen=False):
        """Neue Seite mit Überschrift und einem Satz; gibt das Formular für die Elemente zurück."""
        klar = name.replace("&", "")
        inhalt = QtWidgets.QWidget()
        inhalt.setObjectName("seite")
        inhalt.setAccessibleName(klar)
        spalte = QtWidgets.QVBoxLayout(inhalt)
        kopf_ = QtWidgets.QLabel(titel)
        kopf_.setObjectName("seitenkopf")
        text_ = QtWidgets.QLabel(untertitel)
        text_.setObjectName("seitentext")
        text_.setWordWrap(True)
        formular = QtWidgets.QFormLayout()
        formular.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        formular.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        spalte.addWidget(kopf_)
        spalte.addWidget(text_)
        spalte.addLayout(formular, 1 if dehnen else 0)
        if not dehnen:
            spalte.addStretch(1)
        seitenlayouts.append((spalte, formular))
        scroll = Seite()
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)   # kein Tab-Halt ohne Namen
        scroll.setAccessibleName(klar)
        scroll.setWidget(inhalt)
        tabs.addTab(scroll, name)
        tabs.tabBar().setAccessibleTabName(tabs.count() - 1, klar)
        return formular

    def fokus_sichtbar(_vorher, widget):
        bereich = tabs.currentWidget()
        if widget is not None and bereich is not None and bereich.widget().isAncestorOf(widget):
            bereich.ensureWidgetVisible(widget)

    def hinweis(formular, text):
        """Sichtbarer Hinweis; der gleiche Text steht in der Beschreibung des Elements."""
        zeile = QtWidgets.QLabel(text)
        zeile.setObjectName("seitentext")
        zeile.setWordWrap(True)
        formular.addRow(zeile)
        return zeile

    def feld(formular, name, widget, beschreibung=""):
        beschriftung = QtWidgets.QLabel(name)
        beschriftung.setBuddy(widget)
        widget.setAccessibleName(name.replace("&", ""))
        if beschreibung:
            widget.setAccessibleDescription(beschreibung)
        formular.addRow(beschriftung, widget)
        return widget

    def kaestchen(formular, text, beschreibung):
        """Kontrollkästchen mit eigenem Text: ein Klick auf den Text schaltet um."""
        box = QtWidgets.QCheckBox(text)
        box.setAccessibleName(text.replace("&", ""))
        box.setAccessibleDescription(beschreibung)
        formular.addRow(box)
        return box

    def knopf(text, beschreibung):
        schalter = QtWidgets.QPushButton(text)
        schalter.setAutoDefault(False)
        schalter.setAccessibleName(text.replace("&", ""))
        schalter.setAccessibleDescription(beschreibung)
        return schalter

    def knopfzeile(formular, *knoepfe_):
        """Knöpfe nebeneinander, linksbündig, nicht über die ganze Breite gezogen."""
        zeile = QtWidgets.QHBoxLayout()
        knopfzeilen.append(zeile)
        for schalter in knoepfe_:
            zeile.addWidget(schalter)
        zeile.addStretch(1)
        formular.addRow(zeile)

    def auswahlfeld(formular, name, werte, gewaehlt, beschreibung=""):
        box = feld(formular, name, QtWidgets.QComboBox(), beschreibung)
        for wert, titel in werte:
            box.addItem(titel, wert)
        box.setCurrentIndex(max(0, box.findData(gewaehlt)))
        return box

    # ---- Reiter Motor ----
    motorseite = seite("&Motor", "Motor", "Womit der Diktator Ihre Sprache erkennt.")
    openrouter_status = openrouter.schluesselstatus()
    erkennungsfeld = auswahlfeld(motorseite, "S&pracherkennung", (
        ("openrouter", "OpenRouter (KI, Aufnahme geht ins Netz)"),
        ("openai", "OpenAI (KI, Aufnahme geht ins Netz)"),
        ("lokal", "Lokal mit Whisper (nichts geht ins Netz)"),
    ), einstellungen.wahl_von(auswahl),
        f"OpenRouter: {openrouter_status}. Bei einem Fehler übernimmt lokales Whisper. "
        "OpenRouter und OpenAI erhalten die Aufnahme zur Transkription, lokal bleibt alles auf "
        "diesem Rechner. Ein gesetzter Umgebungsschlüssel hat Vorrang vor dem gespeicherten. "
        "Das OpenAI-Modell ist nur bei OpenAI wählbar.")
    modelle = [(name, name) for name in einstellungen.LOKALE_MODELLE]
    if auswahl.modell in einstellungen.ALTE_MODELLE:
        modelle.append((auswahl.modell, f"{auswahl.modell} (bisherige Einstellung)"))
    lokal = auswahlfeld(motorseite, "&Lokales Modell", modelle, auswahl.modell,
                        "Whisper-Modell, das ohne Netz arbeitet, auch als Rückfall.")
    online = auswahlfeld(motorseite, "&OpenAI-Modell",
                         [(m, m) for m in einstellungen.OPENAI_MODELLE], auswahl.openai_modell,
                         "Nur wählbar, wenn OpenAI als Spracherkennung gewählt ist.")
    hinweis(motorseite, f"OpenRouter: {openrouter_status}. Bei einem Fehler übernimmt lokales "
                        "Whisper.")
    ansagen_knopf = knopf("Motor &ansagen", "Liest vor, womit zuletzt geschrieben wurde.")

    def motor_ansagen():
        satz = letzter_motor.ansage_text(letzter_motor.lesen())
        meldung(satz)
        letzter_motor.ansagen(satz)

    ansagen_knopf.clicked.connect(motor_ansagen)
    dauer_ansage = kaestchen(
        motorseite, "Motor &bei jedem Diktat ansagen",
        "Standardmäßig aus. Sagt nach jedem Diktat an, womit geschrieben wurde.")
    dauer_ansage.setChecked(auswahl.motor_ansagen)
    starten_knopf = knopf("Speichern &und Diktator starten",
                          "Speichert alle Einstellungen und startet den Diktator neu.")
    knopfzeile(motorseite, ansagen_knopf)
    knopfzeile(motorseite, starten_knopf)

    # ---- Reiter Schlüssel ----
    schluesselseite = seite("&Schlüssel", "Schlüssel",
                            "Schlüssel für die Online-Erkennung eintragen, prüfen und testen.")
    eintrag = feld(schluesselseite, "Schlüss&el eintragen", QtWidgets.QLineEdit())
    eintrag.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
    eintrag.setPlaceholderText("Mit Strg+V einfügen, dann Eingabe drücken")
    schluessel_status = QtWidgets.QLabel()
    schluessel_status.setObjectName("seitentext")
    schluessel_status.setWordWrap(True)
    schluesselseite.addRow(schluessel_status)
    offen = {"ergebnisse": [], "laeuft": False}
    eintragen_knopf = knopf(
        "Schlüssel prüfen un&d ablegen",
        "Prüft den eingefügten Schlüssel, testet ihn und legt ihn sicher ab.")
    testen_knopf = knopf(
        "Fu&nktion testen", "Testet die abgelegten Schlüssel mit einem echten Aufruf.")
    ersetzen_knopf = knopf(
        "E&rsetzen bestätigen",
        "Nur nach einer Meldung, die das Ersetzen eines abgelegten Schlüssels verlangt.")
    ersetzen_knopf.setEnabled(False)
    loeschen = knopf("Schlüssel l&öschen", "Löscht den gespeicherten Schlüssel von diesem Rechner.")
    knopfzeile(schluesselseite, eintragen_knopf, testen_knopf)
    knopfzeile(schluesselseite, ersetzen_knopf, loeschen)

    def schluessel_status_aktualisieren():
        text = f"Gespeicherter Schlüssel: {schluesselablage.status()}"
        schluessel_status.setText(text)
        eintrag.setAccessibleDescription(
            f"{text}. Beliebigen API-Schlüssel einfügen, auch mehrere nacheinander. Eingabe "
            "prüft, testet und legt sicher ab. Der Schlüssel wird nie angezeigt.")

    def schluessel_loeschen():
        try:
            schluesselablage.loeschen()
        except (OSError, RuntimeError):
            logger.error("Schlüssel konnte nicht gelöscht werden.")
            meldung("Schlüssel konnte nicht gelöscht werden.", fokus=True)
            return
        eintrag.clear()
        schluessel_status_aktualisieren()
        logger.info("Schlüsselablage gelöscht.")
        meldung("Gespeicherter Schlüssel gelöscht.", fokus=True)

    loeschen.clicked.connect(schluessel_loeschen)
    schluessel_status_aktualisieren()

    # ---- Reiter Füllwörter ----
    fuellseite = seite("&Füllwörter", "Füllwörter",
                       "Zögerlaute wie „äh“ und „ähm“ aus dem Text entfernen.")
    fuellwoerter = kaestchen(
        fuellseite, "Füll&wörter entfernen",
        "Standardmäßig eingeschaltet. Entfernt ä, äh, ähh, ähm, ähem, öh, öhm, hm, hmm, mhm "
        "und mmh.")
    fuellwoerter.setChecked(auswahl.fuellwoerter_entfernen)
    eigene_fuellwoerter = feld(
        fuellseite, "&Zusätzliche Füllwörter", QtWidgets.QLineEdit(),
        "Optional. Eigene zusätzliche Wörter, mit Komma oder Leerzeichen getrennt.")
    eigene_fuellwoerter.setText(auswahl.fuellwoerter_zusaetzlich)
    eigene_fuellwoerter.setPlaceholderText("Optional, mit Komma getrennt")
    hinweis(fuellseite, "Standardliste: ä, äh, ähh, ähm, ähem, öh, öhm, hm, hmm, mhm, mmh.")

    def im_hintergrund(arbeit, danach):
        if offen["laeuft"]:
            return
        offen["laeuft"] = True
        for schalter in (eintragen_knopf, testen_knopf, ersetzen_knopf):
            schalter.setEnabled(False)
        meldung("Prüfe, einen Moment.")
        box = {}

        def lauf():
            try:
                box["wert"] = arbeit()
            except Exception:
                logger.exception("Schlüsselprüfung abgestürzt.")
                box["wert"] = None

        faden = threading.Thread(target=lauf, daemon=True)
        faden.start()

        def warten():
            if faden.is_alive():
                QtCore.QTimer.singleShot(150, warten)
                return
            offen["laeuft"] = False
            eintragen_knopf.setEnabled(True)
            testen_knopf.setEnabled(True)
            danach(box.get("wert"))

        QtCore.QTimer.singleShot(150, warten)

    def ergebnisse_zeigen(ergebnisse):
        if not ergebnisse:
            ergebnisse = [schluesselpruefung.Ergebnis(
                schluesselpruefung.NETZ, "Prüfung fehlgeschlagen.")]
        offen["ergebnisse"] = ergebnisse
        ersetzen_knopf.setEnabled(any(e.ersetzen_noetig for e in ergebnisse))
        text = " ".join(e.satz for e in ergebnisse)
        if ersetzen_knopf.isEnabled():
            text += (" Zum Ersetzen Alt plus "
                     f"{alt_taste(ersetzen_knopf.text()).upper()} drücken.")
        schluessel_status_aktualisieren()
        # Fokus ins Statusfeld: Der Screenreader liest das Ergebnis sicher vor.
        meldung(text, fokus=True)
        ton_spielen(all(e.gut for e in ergebnisse))

    def schluessel_eintragen():
        text = eintrag.text()
        eintrag.clear()
        im_hintergrund(lambda: schluesselpruefung.eintragen(text), ergebnisse_zeigen)

    def schluessel_ersetzen():
        gemerkt = offen["ergebnisse"]
        im_hintergrund(lambda: schluesselpruefung.ersetzen_bestaetigt(gemerkt),
                       ergebnisse_zeigen)

    eintrag.returnPressed.connect(schluessel_eintragen)
    eintragen_knopf.clicked.connect(schluessel_eintragen)
    ersetzen_knopf.clicked.connect(schluessel_ersetzen)
    testen_knopf.clicked.connect(
        lambda: im_hintergrund(schluesselpruefung.funktion_testen, ergebnisse_zeigen))

    # ---- Reiter Töne ----
    tonseite = seite("&Töne", "Töne", "Lautstärke und Ausgabegerät der Signaltöne.")
    ton = auswahlfeld(tonseite, "Tonlautst&ärke", (
        ("leise", "Leise"), ("mittel", "Mittel"), ("laut", "Laut"),
    ), einstellungen.tonstufe_von(auswahl.lautstaerke),
        "Leise, mittel oder laut. Mit den Pfeiltasten wählen, mit Eingabe übernehmen und "
        "einen Probeton hören. Speichern übernimmt die Wahl ebenfalls. Standard ist laut.")
    vorhandene = ausgaenge.liste()
    ausgang_werte = [("", "Wie das System (Standard)")] + vorhandene
    if auswahl.ton_ausgang and auswahl.ton_ausgang not in dict(vorhandene):
        ausgang_werte.append((auswahl.ton_ausgang, f"{auswahl.ton_ausgang} (nicht vorhanden)"))
    ausgang = auswahlfeld(
        tonseite, "Tonaus&gabe", ausgang_werte, auswahl.ton_ausgang,
        "Ausgabegerät nur für die Töne. Mit den Pfeiltasten wählen, mit Eingabe übernehmen und "
        "einen Probeton hören. Speichern übernimmt die Wahl ebenfalls. Ein Kabel-Kopfhörer "
        "oder die eingebauten Lautsprecher haben keine Bluetooth-Verzögerung.")
    hinweis(tonseite, "Pfeiltasten wählen nur aus. Eingabe übernimmt die Wahl und spielt einen "
                      "Probeton, Speichern übernimmt alles.")
    # ---- Reiter System (nur Windows): Autostart und Mikrofon ----
    system_elemente = []
    autostart_feld = mikrofon_feld = None
    if plattform.ist_windows():
        from kern import aufnahme_windows
        systemseite = seite("S&ystem", "System", "Autostart und Mikrofon unter Windows.")
        autostart_feld = kaestchen(
            systemseite, "Diktator beim Anmelden automatisch starten",
            "Standard ist aus. Legt beim Speichern einen Eintrag für Ihr Benutzerkonto an, "
            "ohne Administratorrechte.")
        autostart_feld.setChecked(autostart_modul.ist_an())
        geraete = [("", "Standardmikrofon von Windows")] + [
            (name, name) for _nummer, name in aufnahme_windows.eingabegeraete()]
        gewaehlt = einstellungen.zusatz_lesen("mikrofon", "")
        if gewaehlt and gewaehlt not in dict(geraete):
            geraete.append((gewaehlt, f"{gewaehlt} (nicht vorhanden)"))
        mikrofon_feld = auswahlfeld(
            systemseite, "Mikrofon", geraete, gewaehlt,
            "Mikrofon für das Diktat. Speichern übernimmt die Wahl.")
        hinweis(systemseite, "Die Windows-Fassung ist ungetestet. Die Tonausgabe nutzt "
                             "immer das Standardgerät von Windows.")
        system_elemente = [autostart_feld, mikrofon_feld]
    stand = {}

    def werte():
        """Alles, was Speichern übernimmt; Vergleich mit `stand` zeigt ungespeicherte Änderungen."""
        return {
            "erkennung": erkennungsfeld.currentData(), "lokal": lokal.currentData(),
            "online": online.currentData(), "fuellwoerter": fuellwoerter.isChecked(),
            "zusaetzlich": eigene_fuellwoerter.text().strip(),
            "dauer": dauer_ansage.isChecked(), "ton": ton.currentData(),
            "ausgang": ausgang.currentData(),
            "diktiertaste": tastenfeld.currentData(),
            **({"autostart": autostart_feld.isChecked(),
                "mikrofon": mikrofon_feld.currentData()} if autostart_feld else {}),
        }

    def ton_uebernehmen():
        stufe = ton.currentData()
        try:
            einstellungen.lautstaerke_speichern(einstellungen.TONSTUFEN[stufe])
        except OSError:
            logger.error("Tonlautstärke konnte nicht gespeichert werden.")
            meldung("Tonlautstärke konnte nicht gespeichert werden.", fokus=True)
            return
        stand["werte"] = {**stand["werte"], "ton": stufe}
        logger.info("Tonlautstärke im Einstellungsfenster übernommen: %s.", stufe)
        meldung(f"Tonlautstärke {ton.currentText().lower()} übernommen. Probeton gespielt.")
        ton_probe(einstellungen.TONSTUFEN[stufe], ausgang.currentData())

    def ausgang_uebernehmen():
        try:
            einstellungen.ton_ausgang_speichern(ausgang.currentData())
        except OSError:
            logger.error("Tonausgabe konnte nicht gespeichert werden.")
            meldung("Tonausgabe konnte nicht gespeichert werden.", fokus=True)
            return
        stand["werte"] = {**stand["werte"], "ausgang": ausgang.currentData()}
        logger.info("Tonausgabe im Einstellungsfenster übernommen.")
        meldung(f"Tonausgabe {ausgang.currentText()} übernommen. Probeton gespielt. "
                "Sie gilt in etwa einer Sekunde.")
        ton_probe(einstellungen.TONSTUFEN[ton.currentData()], ausgang.currentData())

    class EingabeUebernimmt(QtCore.QObject):
        """Eingabetaste auf einem Auswahlfeld übernimmt die Wahl (Pfeiltasten wählen nur aus)."""

        def __init__(self, box, aktion):
            super().__init__(box)
            self.aktion = aktion
            box.installEventFilter(self)

        def eventFilter(self, objekt, ereignis):
            if (ereignis.type() == QtCore.QEvent.Type.KeyPress
                    and ereignis.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter)
                    and not objekt.view().isVisible()):
                self.aktion()
                return True
            return False

    uebernehmen = [EingabeUebernimmt(ton, ton_uebernehmen),
                   EingabeUebernimmt(ausgang, ausgang_uebernehmen)]

    # ---- Reiter Diktiertaste ----
    # Alle Buchstaben für Alt-Kürzel sind vergeben; frei blieb nur x, daher der Zusatz im Reitertext.
    tasteseite = seite("Taste (&x)", "Diktiertaste",
                       "Mit welcher Taste Sie das Diktieren starten und beenden.")
    tasten_reiter = tabs.count() - 1
    tabs.tabBar().setAccessibleTabName(tasten_reiter, "Taste")      # der Screenreader hört nur „Taste“
    tabs.widget(tasten_reiter).setAccessibleName("Taste")
    aktuelle_taste = tastenbelegung.pruefen(auswahl.diktiertaste)[0] or tastenbelegung.standard()
    tastenfeld = auswahlfeld(
        tasteseite, "Diktiertaste", [(w, n) for w, n, _b in tastenbelegung.VORSCHLAEGE],
        aktuelle_taste.wert,
        "Auswahlliste mit den Pfeiltasten. Speichern übernimmt die Wahl, sie gilt nach einem "
        "Neustart des Diktators. Die Taste wird nicht abgefangen, sie geht auch an das aktive "
        "Programm.")
    eigene_taste = {"wert": None}

    def taste_in_liste(belegung):
        """Wählt die Belegung in der Liste; eine eigene Belegung steht als letzter Eintrag."""
        if tastenfeld.findData(belegung.wert) < 0:
            alt = tastenfeld.findData(eigene_taste["wert"]) if eigene_taste["wert"] else -1
            if alt >= 0:
                tastenfeld.removeItem(alt)
            tastenfeld.addItem(f"Eigene Belegung: {belegung.anzeige}", belegung.wert)
            eigene_taste["wert"] = belegung.wert
        tastenfeld.setCurrentIndex(tastenfeld.findData(belegung.wert))

    taste_in_liste(aktuelle_taste)
    aufnehmen_knopf = knopf(
        "Taste &jetzt aufnehmen",
        "Drücken Sie danach die gewünschte Tastenkombination, sie wird in die Liste übernommen. "
        "Escape bricht ab. Das Ergebnis steht im Feld Status.")
    knopfzeile(tasteseite, aufnehmen_knopf)
    hinweis(tasteseite,
            "Die Liste nennt Belegungen, die unter Windows und Linux gleich erkannt werden. "
            "Die neue Taste gilt nach Speichern und einem Neustart des Diktators. "
            "Nicht möglich sind Einfügen, Feststelltaste, der Num-Block, Tab, Eingabe, Escape, "
            "einzelne Buchstaben, Ziffern oder Satzzeichen, die Windows-Taste und die Leertaste "
            "allein. Zur Aufnahme: Escape bricht ab, ein anderes Element mit Tab oder Maus "
            "beendet sie auch, nach 15 Sekunden endet sie von selbst.")
    aufnahme = {"aktiv": False, "mods": set(), "hoechst": set(), "rechts": False}
    aufnahme_zeit = QtCore.QTimer(dialog)
    aufnahme_zeit.setSingleShot(True)
    aufnahme_zeit.setInterval(15000)
    Qt_ = QtCore.Qt.Key
    MODIFIKATOR_TASTEN = {Qt_.Key_Control: "strg", Qt_.Key_Shift: "umschalt", Qt_.Key_Alt: "alt"}
    RECHTS_STRG = (0xA3, 0xFFE4)      # Windows-VK_RCONTROL, X11-Keysym Control_R

    def qt_taste_name(ereignis):
        """Neutraler Name der Haupttaste eines Qt-Tastenereignisses (siehe tastenbelegung)."""
        taste = ereignis.key()
        feste = {Qt_.Key_Escape: "esc", Qt_.Key_Tab: "tab", Qt_.Key_Backtab: "tab",
                 Qt_.Key_Return: "enter", Qt_.Key_Enter: "enter", Qt_.Key_Insert: "einfuegen",
                 Qt_.Key_CapsLock: "feststell", Qt_.Key_NumLock: "numblock",
                 Qt_.Key_Meta: "windows", Qt_.Key_Space: "leertaste"}
        if taste in feste:
            return feste[taste]
        if ereignis.modifiers() & QtCore.Qt.KeyboardModifier.KeypadModifier:
            return "numblock"
        if Qt_.Key_A <= taste <= Qt_.Key_Z:
            return chr(int(taste)).lower()
        if Qt_.Key_0 <= taste <= Qt_.Key_9:
            return chr(int(taste))
        if Qt_.Key_F1 <= taste <= Qt_.Key_F12:
            return f"f{int(taste) - int(Qt_.Key_F1) + 1}"
        if 0x20 < int(taste) < 0x7F or ereignis.text().strip():
            return "satzzeichen"
        return "unbekannt"

    def aufnahme_ende(text=None, fokus=False):
        aufnahme.update(aktiv=False, mods=set(), hoechst=set(), rechts=False)
        aufnahme_zeit.stop()
        aufnehmen_knopf.setProperty("tastenAufnahme", False)
        aufnehmen_knopf.setText("Taste &jetzt aufnehmen")
        if text:
            meldung(text, fokus=fokus)

    def aufnahme_ergebnis(mods, haupt):
        if mods == {"strg"} and aufnahme["rechts"] and haupt is None:
            mods = {tastenbelegung.STRG_RECHTS}
        belegung, grund = tastenbelegung.aus_teilen(mods, haupt)
        if belegung is None:
            logger.info("Diktiertaste aufgenommen, aber abgelehnt.")
            aufnahme_ende(f"Diese Taste geht nicht. {grund} Die bisherige Wahl bleibt.", fokus=True)
            return
        taste_in_liste(belegung)
        logger.info("Diktiertaste aufgenommen: %s.", belegung.wert)
        aufnahme_ende(f"Taste aufgenommen: {belegung.anzeige}. Speichern übernimmt sie, "
                      "danach den Diktator neu starten.", fokus=True)

    def aufnahme_starten():
        aufnahme.update(aktiv=True, mods=set(), hoechst=set(), rechts=False)
        aufnehmen_knopf.setProperty("tastenAufnahme", True)
        aufnehmen_knopf.setText("Aufnahme läuft, Escape bricht ab")
        aufnahme_zeit.start()
        meldung("Aufnahme läuft. Drücken Sie jetzt die gewünschte Tastenkombination. "
                "Escape bricht ab.")

    class TasteAufnehmen(QtCore.QObject):
        """Fängt, solange die Aufnahme läuft, alle Tasten des Knopfes; Escape oder Fokuswechsel enden sie."""

        def eventFilter(self, objekt, ereignis):
            if not aufnahme["aktiv"]:
                return False
            art = ereignis.type()
            if art == QtCore.QEvent.Type.FocusOut:
                aufnahme_ende("Aufnahme abgebrochen, der Fokus hat den Knopf verlassen.")
                return False
            if art == QtCore.QEvent.Type.ShortcutOverride:
                ereignis.accept()          # Alt+Buchstabe, F1 und Co. sollen hier ankommen
                return True
            if art not in (QtCore.QEvent.Type.KeyPress, QtCore.QEvent.Type.KeyRelease):
                return False
            if ereignis.isAutoRepeat():
                return True
            taste = ereignis.key()
            gedrueckt = art == QtCore.QEvent.Type.KeyPress
            if taste in MODIFIKATOR_TASTEN:
                name = MODIFIKATOR_TASTEN[taste]
                if gedrueckt:
                    aufnahme["mods"].add(name)
                    aufnahme["hoechst"].add(name)
                    if name == "strg" and ereignis.nativeVirtualKey() in RECHTS_STRG:
                        aufnahme["rechts"] = True
                elif aufnahme["hoechst"]:
                    aufnahme_ergebnis(set(aufnahme["hoechst"]), None)
                return True
            if not gedrueckt:
                return True
            if taste == Qt_.Key_Escape:
                aufnahme_ende("Aufnahme abgebrochen. Die bisherige Wahl bleibt.", fokus=True)
                return True
            aufnahme_ergebnis(set(aufnahme["hoechst"]), qt_taste_name(ereignis))
            return True

    aufnahme_filter = TasteAufnehmen(dialog)
    aufnehmen_knopf.installEventFilter(aufnahme_filter)
    aufnehmen_knopf.clicked.connect(aufnahme_starten)
    aufnahme_zeit.timeout.connect(lambda: aufnahme["aktiv"] and aufnahme_ende(
        "Aufnahme beendet, es wurde keine Taste gedrückt.", fokus=True))

    # ---- Reiter Über ----
    ueber_seite = seite("&Über", "Über den Diktator", "Version, Bedienung und Datenschutz.",
                        dehnen=True)
    ueber_feld = QtWidgets.QTextEdit()
    ueber_feld.setReadOnly(True)
    ueber_feld.setTabChangesFocus(True)
    ueber_feld.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
    ueber_feld.setTextInteractionFlags(
        QtCore.Qt.TextInteractionFlag.TextSelectableByKeyboard
        | QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
    ueber_feld.setAccessibleName("Über den Diktator")
    ueber_feld.setAccessibleDescription(
        "Schreibgeschützter Text. Mit den Pfeiltasten lesen, mit Tab weitergehen.")
    ueber_feld.setHtml(ueber_text.als_html(VERSION, STAND))
    ueber_feld.setMinimumHeight(ueber_feld.fontMetrics().height() * 12)
    ueber_feld.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                             QtWidgets.QSizePolicy.Policy.Expanding)
    ueber_seite.addRow(ueber_feld)
    vorlesen_knopf = knopf(
        "Über &vorlesen", "Liest den Text Abschnitt für Abschnitt vor. Escape hält an.")
    version_knopf = knopf("Vers&ion ansagen", "Liest die Programmversion vor.")
    knopfzeile(ueber_seite, vorlesen_knopf, version_knopf)

    def version_ansagen():
        meldung(VERSION_TEXT)
        letzter_motor.ansagen(VERSION_TEXT)

    version_knopf.clicked.connect(version_ansagen)
    leser = {"objekt": None}
    vorlese_zeit = QtCore.QTimer(dialog)
    vorlese_zeit.setInterval(200)
    stopp_taste = QtGui.QShortcut(QtGui.QKeySequence("Esc"), dialog)
    stopp_taste.setContext(QtCore.Qt.ShortcutContext.WindowShortcut)
    stopp_taste.setEnabled(False)

    def vorlesen_beenden(text=None):
        vorlese_zeit.stop()
        stopp_taste.setEnabled(False)
        if text:
            meldung(text)

    def vorlesen_schritt():
        objekt = leser["objekt"]
        if objekt is None or not objekt.schritt():
            vorlesen_beenden("Vorlesen beendet.")

    def vorlesen_starten():
        if leser["objekt"] is not None and leser["objekt"].stoppen():
            vorlesen_beenden("Vorlesen angehalten.")
            return
        objekt = vorleser.Vorleser(ueber_text.vorlese_stuecke(VERSION, STAND))
        if not objekt.starten():
            meldung("Vorlesen nicht möglich, keine Sprachausgabe gefunden.")
            return
        leser["objekt"] = objekt
        stopp_taste.setEnabled(True)
        vorlese_zeit.start()
        meldung("Vorlesen gestartet. Escape hält an.")

    def vorlesen_stoppen():
        if leser["objekt"] is not None:
            leser["objekt"].stoppen()
        vorlesen_beenden("Vorlesen angehalten.")

    vorlese_zeit.timeout.connect(vorlesen_schritt)
    stopp_taste.activated.connect(vorlesen_stoppen)
    vorlesen_knopf.clicked.connect(vorlesen_starten)
    dialog.finished.connect(lambda _code: leser["objekt"] and leser["objekt"].stoppen())

    # ---- Speichern, Starten, Beenden ----
    def speichern():
        try:
            einstellungen.speichern(einstellungen.mit_wahl(einstellungen.Einstellungen(
                auswahl.motor, lokal.currentData(), online.currentData(),
                auswahl.stil, einstellungen.TONSTUFEN[ton.currentData()],
                auswahl.erkennung, fuellwoerter.isChecked(),
                eigene_fuellwoerter.text().strip(), dauer_ansage.isChecked(),
                ausgang.currentData(), tastenfeld.currentData()),
                erkennungsfeld.currentData()))
            if autostart_feld is not None:
                einstellungen.zusatz_speichern("mikrofon", mikrofon_feld.currentData())
                einstellungen.zusatz_speichern("autostart", autostart_feld.isChecked())
                if not autostart_modul.setzen(autostart_feld.isChecked()):
                    meldung("Der Autostart ließ sich nicht ändern.", fokus=True)
        except OSError:
            logger.error("Einstellungen konnten nicht gespeichert werden.")
            meldung("Einstellungen konnten nicht gespeichert werden.", fokus=True)
            return False
        stand["werte"] = werte()
        schluessel_status_aktualisieren()
        return True

    def normal_speichern():
        vorher = stand["werte"].get("diktiertaste")
        if speichern():
            neu_taste = ("" if stand["werte"].get("diktiertaste") == vorher else
                         " Die neue Diktiertaste gilt nach einem Neustart des Diktators.")
            meldung(f"Einstellungen gespeichert. {schluessel_status.text()}.{neu_taste}",
                    fokus=True)

    def starten():
        if not speichern():
            return
        wurzel = Path(__file__).resolve().parents[1]
        prozess = QtCore.QProcess()
        if plattform.ist_windows() or plattform.ist_gepackt():    # gepacktes Programm: kein Skriptordner
            befehl = plattform.programm_befehl("starten")
            prozess.setProgram(befehl[0])
            prozess.setArguments(befehl[1:])
        else:
            prozess.setProgram("/bin/bash")
            prozess.setArguments([str(wurzel / "tools" / "diktator_start.sh")])
        prozess.setWorkingDirectory(str(wurzel))
        gestartet, _ = prozess.startDetached()
        if gestartet:
            logger.info("Diktator-Start aus den Einstellungen angefordert.")
            meldung("Gespeichert. Diktator-Start angefordert.", fokus=True)
        else:
            logger.error("Diktator-Start aus den Einstellungen fehlgeschlagen.")
            meldung("Gespeichert. Diktator konnte nicht gestartet werden.", fokus=True)

    starten_knopf.clicked.connect(starten)

    def erkennung_gewaehlt():
        wahl = erkennungsfeld.currentData()
        online.setEnabled(wahl == "openai")
        name = einstellungen.WAHL_NAMEN[wahl]
        logger.info("Spracherkennung im Einstellungsfenster gewählt: %s.", name)
        rueckfall = einstellungen.rueckfall_text(einstellungen.mit_wahl(auswahl, wahl))
        meldung(f"Gewählte Spracherkennung: {name}. {rueckfall}")

    erkennungsfeld.currentIndexChanged.connect(erkennung_gewaehlt)
    online.setEnabled(erkennungsfeld.currentData() == "openai")
    # Knopfleiste: sichtbare Reihenfolge = Tab-Reihenfolge (Speichern, Diktator beenden, Schließen).
    knoepfe = QtWidgets.QHBoxLayout()
    knoepfe.addStretch(1)
    speichern_knopf = QtWidgets.QPushButton("Spei&chern")
    knoepfe.addWidget(speichern_knopf)
    speichern_knopf.setAutoDefault(False)
    speichern_knopf.setAccessibleName("Speichern")
    speichern_knopf.setAccessibleDescription("Speichert alle Einstellungen.")
    speichern_knopf.clicked.connect(normal_speichern)
    beenden_knopf = QtWidgets.QPushButton("Di&ktator beenden")
    knoepfe.addWidget(beenden_knopf)
    beenden_knopf.setAutoDefault(False)
    beenden_knopf.setAccessibleName("Diktator beenden")
    beenden_knopf.setAccessibleDescription(
        "Beendet den Diktator mit allen Prozessen und schließt dieses Fenster. "
        "Vorher kommt eine Rückfrage, der Fokus liegt auf Nein.")

    def beenden_fertig(prozess, code, status_):
        if (status_ == QtCore.QProcess.ExitStatus.NormalExit and code == 0):
            logger.info("Diktator aus den Einstellungen beendet.")
            dialog.accept()
            return
        logger.error("Diktator beenden aus den Einstellungen fehlgeschlagen (Code %s).", code)
        beenden_knopf.setEnabled(True)
        meldung("Diktator konnte nicht beendet werden.", fokus=True)

    def beenden_fehler(_fehler):
        logger.error("Das Stoppskript lässt sich nicht starten.")
        beenden_knopf.setEnabled(True)
        meldung("Diktator konnte nicht beendet werden.", fokus=True)

    def beenden_ausfuehren():
        prozess = QtCore.QProcess(dialog)
        if plattform.ist_windows() or plattform.ist_gepackt():
            befehl = plattform.programm_befehl("aus")
            prozess.setProgram(befehl[0])
            prozess.setArguments(befehl[1:])
        else:
            prozess.setProgram("/bin/sh")
            prozess.setArguments([str(STOPP_SKRIPT)])
        prozess.finished.connect(
            lambda code, status_: beenden_fertig(prozess, code, status_))
        prozess.errorOccurred.connect(beenden_fehler)
        beenden_knopf.setEnabled(False)
        meldung("Diktator wird beendet.")
        prozess.start()
        QtCore.QTimer.singleShot(
            BEENDEN_FRIST_MS,
            lambda: prozess.state() != QtCore.QProcess.ProcessState.NotRunning
            and prozess.kill())
        return prozess

    def beenden_fragen():
        frage = QtWidgets.QMessageBox(dialog)
        frage.setIcon(QtWidgets.QMessageBox.Icon.Question)
        frage.setWindowTitle("Diktator beenden")
        frage.setText("Diktator wirklich beenden?")
        frage.setAccessibleName("Diktator wirklich beenden?")
        ja = frage.addButton("&Ja", QtWidgets.QMessageBox.ButtonRole.YesRole)
        nein = frage.addButton("&Nein", QtWidgets.QMessageBox.ButtonRole.NoRole)
        ja.setAccessibleName("Ja")
        ja.setAccessibleDescription("Beendet den Diktator und dieses Fenster.")
        nein.setAccessibleName("Nein")
        nein.setAccessibleDescription("Bricht ab, der Diktator läuft weiter.")
        frage.setDefaultButton(nein)
        frage.setEscapeButton(nein)
        nein.setFocus()
        frage.exec()
        if frage.clickedButton() is ja:
            beenden_ausfuehren()
        else:
            meldung("Abgebrochen, der Diktator läuft weiter.", fokus=True)

    beenden_knopf.clicked.connect(beenden_fragen)
    schliessen = QtWidgets.QPushButton("Sc&hließen")
    knoepfe.addWidget(schliessen)
    schliessen.setAutoDefault(False)
    schliessen.setAccessibleName("Schließen")
    schliessen.setAccessibleDescription(
        "Schließt das Fenster. Bei ungespeicherten Änderungen kommt eine Rückfrage.")
    schliessen.clicked.connect(dialog.reject)
    layout.addLayout(knoepfe)
    knopfzeilen.append(knoepfe)

    def schliessen_erlaubt():
        """Esc und Schließen verwerfen nie still: ungespeicherte Änderungen werden erfragt."""
        if werte() == stand["werte"]:
            return True
        frage = QtWidgets.QMessageBox(dialog)
        frage.setIcon(QtWidgets.QMessageBox.Icon.Question)
        frage.setWindowTitle("Änderungen speichern?")
        frage.setText("Änderungen speichern?")
        frage.setAccessibleName("Änderungen speichern?")
        frage.setAccessibleDescription(
            "Es gibt ungespeicherte Änderungen. Speichern, Verwerfen oder Abbrechen.")
        speichern_ = frage.addButton("&Speichern", QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        verwerfen = frage.addButton("&Verwerfen", QtWidgets.QMessageBox.ButtonRole.DestructiveRole)
        abbrechen = frage.addButton("&Abbrechen", QtWidgets.QMessageBox.ButtonRole.RejectRole)
        speichern_.setAccessibleDescription("Speichert die Änderungen und schließt das Fenster.")
        verwerfen.setAccessibleDescription("Schließt das Fenster ohne zu speichern.")
        abbrechen.setAccessibleDescription("Das Fenster bleibt offen.")
        frage.setDefaultButton(abbrechen)
        frage.setEscapeButton(abbrechen)
        abbrechen.setFocus()
        frage.exec()
        gewaehlt = frage.clickedButton()
        if gewaehlt is speichern_:
            return speichern()
        if gewaehlt is verwerfen:
            logger.info("Änderungen im Einstellungsfenster verworfen.")
            return True
        meldung("Abgebrochen, das Fenster bleibt offen.", fokus=True)
        return False

    pruefer["schliessen"] = schliessen_erlaubt

    def hilfe_zeigen():
        meldung(hilfe.HILFE_TEXT, fokus=True)

    hilfe_taste = QtGui.QShortcut(QtGui.QKeySequence("F1"), dialog)
    hilfe_taste.setContext(QtCore.Qt.ShortcutContext.WindowShortcut)
    hilfe_taste.activated.connect(hilfe_zeigen)

    class EingabeLoestKnopfAus(QtCore.QObject):
        """Eingabetaste (auch im Zahlenblock) löst einen fokussierten Knopf aus.

        Die Knöpfe sind nicht autoDefault, damit Enter in einem Textfeld keinen Knopf drückt;
        Qt löst dann mit Enter nichts aus, nur mit der Leertaste.
        """

        def eventFilter(self, objekt, ereignis):
            if (ereignis.type() == QtCore.QEvent.Type.KeyPress
                    and ereignis.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter)
                    and isinstance(objekt, QtWidgets.QPushButton)
                    and not objekt.property("tastenAufnahme")     # die Aufnahme fängt Enter selbst
                    and objekt.isEnabled() and not ereignis.isAutoRepeat()):
                objekt.click()
                return True
            return False

    knopf_filter = EingabeLoestKnopfAus(dialog)
    for schalter in dialog.findChildren(QtWidgets.QPushButton):
        schalter.installEventFilter(knopf_filter)

    # ---- Tab-Reihenfolge: ausdrücklich, von oben nach unten wie auf dem Bildschirm ----
    def reihenfolge(*elemente):
        for erstes, zweites in zip(elemente, elemente[1:]):
            QtWidgets.QWidget.setTabOrder(erstes, zweites)

    seiten_elemente = {
        "Motor": [erkennungsfeld, lokal, online, dauer_ansage, ansagen_knopf, starten_knopf],
        "Schlüssel": [eintrag, eintragen_knopf, testen_knopf, ersetzen_knopf, loeschen],
        "Füllwörter": [fuellwoerter, eigene_fuellwoerter],
        "Töne": [ton, ausgang],
        "Taste": [tastenfeld, aufnehmen_knopf],
        **({"System": system_elemente} if system_elemente else {}),
        "Über": [ueber_feld, vorlesen_knopf, version_knopf],
    }
    # Einstieg ist die Reiterleiste (Qt springt beim Umlauf dorthin, nicht zur Motorzeile). Die
    # Motorzeile liegt oben und ist der zweite Halt: erst Ort (Reiter), dann Zustand (Motor),
    # dann die Elemente des Reiters. So ist sie mit Tab im Ring und nicht nur rückwärts erreichbar.
    reihenfolge(tabs.tabBar(), motor_anzeige,
                *[w for liste in seiten_elemente.values() for w in liste],
                status, speichern_knopf, beenden_knopf, schliessen)
    dialog.seiten_elemente = seiten_elemente      # für die Schutztests
    dialog.bedienelemente = {"status": status, "tabs": tabs, "motor": motor_anzeige,
                             "ton": ton, "ausgang": ausgang, "erkennung": erkennungsfeld,
                             "lokal": lokal, "einstieg": tabs.tabBar(),
                             "speichern": speichern_knopf, "hilfe": hilfe_taste,
                             "uebernehmen": uebernehmen,
                             "schliessen": schliessen}

    def standardgroesse(verfuegbar):
        """Fenstergröße ohne Bildlauf: so groß wie der größte Reiter braucht, höchstens 95 % des Schirms."""
        wunsch = dialog.sizeHint()
        return QtCore.QSize(min(wunsch.width(), int(verfuegbar.width() * 0.95)),
                            min(wunsch.height(), int(verfuegbar.height() * 0.95)))

    def skalieren(groesse):
        """Schrift und Abstände wachsen mit dem Fenster (höchstens 1,5-fach, nie unter Standard)."""
        standard = basis["standard"]
        if standard is None or standard.width() <= 0 or standard.height() <= 0:
            return
        faktor = min(groesse.width() / standard.width(), groesse.height() / standard.height())
        faktor = round(min(1.5, max(1.0, faktor)) * 10) / 10
        if faktor == basis["faktor"]:
            return
        basis["faktor"] = faktor
        stil_anwenden(basis["punkt"] * faktor)
        abstaende_anpassen()

    dialog.standardgroesse = standardgroesse
    dialog.skalierung = lambda: basis["faktor"]
    abstaende_anpassen()
    bildschirm = app.primaryScreen() if hasattr(app, "primaryScreen") else None
    verfuegbar = (bildschirm.availableGeometry() if bildschirm is not None
                  else QtCore.QRect(0, 0, 1366, 768))
    # Bezugsgröße der Skalierung ist die volle Inhaltsgröße; ein auf kleinem Schirm gekapptes
    # Fenster bleibt dadurch bei Faktor 1 und scrollt.
    basis["standard"] = dialog.sizeHint()
    dialog.resize(standardgroesse(verfuegbar))
    pruefer["skalieren"] = skalieren

    app.focusChanged.connect(fokus_sichtbar)
    motor_aktualisieren()
    motor_zeit = QtCore.QTimer(dialog)
    motor_zeit.setInterval(2000)
    motor_zeit.timeout.connect(motor_aktualisieren)
    motor_zeit.start()
    stand["werte"] = werte()
    # Einstieg: Fokus auf die Reiterleiste. Der Screenreader nennt Fenstername und Reiter,
    # also wo man ist; Tab führt von dort ins erste Feld des Reiters.
    tabs.tabBar().setFocus()
    if hilfe.erster_start():
        meldung(hilfe.HILFE_TEXT)
        letzter_motor.ansagen(hilfe.HILFE_TEXT)
    try:
        dialog.exec()
    finally:
        app.focusChanged.disconnect(fokus_sichtbar)
    logger.info("Einstellungsfenster geschlossen.")
    return 0
