"""Kurztext für die Seite „Über“ der Einstellungen, ohne Qt.

Der Text wird aus den echten Einstellungen gebaut (Spracherkennung, Tonstufen,
lokale Modelle). `BEDIENELEMENTE` nennt jede im Text erwähnte Beschriftung; ein Test
prüft, dass sie im Einstellungsfenster wirklich vorkommt, damit der Text nie veraltet.
"""

import html

from kern import einstellungen

# Beschriftungen aus dem Einstellungsfenster, ohne Tastenkürzel-Zeichen (&).
BEDIENELEMENTE = (
    "Spracherkennung", "Schlüssel eintragen", "Funktion testen", "Füllwörter entfernen",
    "Zusätzliche Füllwörter", "Lokales Modell", "Tonlautstärke",
    "Aktueller Motor", "Motor ansagen", "Tonausgabe", "Motor bei jedem Diktat ansagen",
    "Über vorlesen", "Version ansagen", "Speichern", "Schlüssel löschen",
    "Diktator beenden",
)

TON_BESCHREIBUNG = {"leise": "leise", "mittel": "mittel", "laut": "laut"}


def _liste(woerter):
    woerter = list(woerter)
    return woerter[0] if len(woerter) == 1 else ", ".join(woerter[:-1]) + " oder " + woerter[-1]


def abschnitte(version, stand=None):
    """Liste aus (Überschrift, [Absätze]); die erste Zeile nennt Version und Stand."""
    stufen = _liste(TON_BESCHREIBUNG[name] for name in einstellungen.TONSTUFEN)
    wahl = _liste(einstellungen.WAHL_NAMEN[name] for name in einstellungen.WAHL_NAMEN)
    modell = einstellungen.STANDARD.modell
    modelle = _liste(einstellungen.LOKALE_MODELLE)
    return [
        (f"Diktator Version {version}" + (f", Stand {stand}" if stand else ""), [
            "Der Diktator schreibt, was Sie sprechen.",
            "Halten Sie die Tasten Strg und Umschalt gedrückt, sprechen Sie und lassen Sie "
            "los. Der Text erscheint dort, wo der Cursor steht.",
            "Es wird nur geschrieben, was gesagt wurde. Nichts wird erfunden.",
        ]),
        ("Empfehlung", [
            "Wir empfehlen einen OpenRouter-Schlüssel. Er sorgt für schnelle und genaue "
            "Erkennung.",
            "So tragen Sie ihn ein: Öffnen Sie den Reiter Schlüssel. Gehen Sie zum Feld "
            "Schlüssel eintragen und fügen Sie den Schlüssel mit Strg und V ein.",
            "Der Diktator erkennt den Anbieter selbst und prüft den Schlüssel.",
        ]),
        ("Ohne Schlüssel oder ohne Netz", [
            f"Lokales Whisper {modell} ist als Rückfall eingebaut. Es arbeitet ohne "
            "Internet, wenn das Modell auf diesem Rechner liegt. Es ist etwas langsamer.",
            "Fällt die Cloud-Erkennung aus, schreibt der Diktator lokal weiter. Das Feld "
            "Aktueller Motor ganz oben im Fenster zeigt, was gerade benutzt wird.",
        ]),
        ("Die Einstellungen", [
            f"Reiter Motor: Im Feld Spracherkennung wählen Sie {wahl}. Lokales Modell wählt "
            f"zwischen {modelle}. Motor ansagen liest den letzten Motor vor.",
            "Reiter Schlüssel: Im Feld Schlüssel eintragen fügen Sie Schlüssel ein; Funktion "
            "testen prüft die abgelegten Schlüssel, Schlüssel löschen entfernt den gespeicherten "
            "OpenAI-Schlüssel.",
            "Reiter Füllwörter: Füllwörter entfernen ist standardmäßig an, bei Zusätzliche "
            "Füllwörter tragen Sie eigene ein. Mit Speichern übernehmen Sie alle Änderungen.",
            f"Reiter Töne: Das Feld Tonlautstärke kennt {stufen}. Das Feld Tonausgabe wählt das "
            "Gerät nur für die Töne, zum Beispiel einen Kopfhörer ohne Bluetooth-Verzögerung. "
            "Die Pfeiltasten wählen nur aus. Mit Eingabe übernehmen Sie die Wahl und hören einen "
            "Probeton, Speichern übernimmt ebenfalls.",
            "Reiter Über: Dieser Text.",
        ]),
        ("Datenschutz", [
            "Bei Cloud-Erkennung wird Ihre Aufnahme an den gewählten Anbieter geschickt. "
            "Bei lokaler Erkennung bleibt alles auf Ihrem Rechner. Schlüssel werden nur "
            "lokal auf Ihrem Rechner gespeichert.",
        ]),
        ("Bedienung", [
            "Alle Funktionen gehen mit der Tastatur. Mit Tab und Umschalt plus Tab wechseln "
            "Sie zwischen den Elementen, mit Strg plus Tab zwischen den Reitern. Alt plus "
            "der unterstrichene Buchstabe springt zu einem Feld. F1 liest eine kurze Hilfe.",
            "Meldungen stehen im Feld Status. Es ist mit Tab erreichbar, und nach einer "
            "Schlüsselprüfung oder dem Speichern liegt der Fokus dort. Escape schließt das "
            "Fenster; bei ungespeicherten Änderungen fragt es Speichern, Verwerfen oder "
            "Abbrechen.",
            "Das Fenster lässt sich vergrößern; dann wachsen Schrift und Abstände mit.",
            "Zum Diktieren halten Sie Strg und Umschalt. Zweimal kurz hintereinander "
            "schaltet zwischen Aufnahme und Verarbeitung um. Im Reiter Diktiertaste wählen "
            "Sie eine andere Taste; sie gilt nach einem Neustart des Diktators.",
            "Das Feld Aktueller Motor ganz oben zeigt, ob zuletzt mit KI oder lokal geschrieben "
            "wurde, als Wort, Symbol und Farbe. "
            "Der Knopf Motor ansagen liest es vor. Der Schalter Motor bei jedem Diktat "
            "ansagen macht das nach jedem Diktat und ist standardmäßig aus.",
            "Der Knopf Über vorlesen liest diesen Text vor. Mit Escape halten Sie ihn an. "
            "Der Knopf Version ansagen liest die Version vor.",
            "Unter Windows gibt es zusätzlich den Reiter System mit Autostart und Mikrofon. "
            "Die Windows-Fassung ist ungetestet: Sie ist für NVDA und reine Tastaturbedienung "
            "gebaut, der Test mit NVDA steht noch aus.",
            "Der Knopf Diktator beenden steht unten neben Speichern. Nach einer Rückfrage mit "
            "Ja oder Nein beendet er den Diktator und dieses Fenster. Es ertönt der Endton.",
        ]),
    ]


def als_text(version, stand=None):
    teile = []
    for titel, absaetze in abschnitte(version, stand):
        teile.append(titel + "\n" + "\n".join(absaetze))
    return "\n\n".join(teile)


def als_html(version, stand=None):
    teile = []
    for nummer, (titel, absaetze) in enumerate(abschnitte(version, stand)):
        ebene = "h1" if nummer == 0 else "h2"
        teile.append(f"<{ebene}>{html.escape(titel)}</{ebene}>")
        teile.extend(f"<p>{html.escape(absatz)}</p>" for absatz in absaetze)
    return "\n".join(teile)


def vorlese_stuecke(version, stand=None):
    """Abschnittsweise Stücke zum Vorlesen: Überschrift und Absätze je ein Stück."""
    stuecke = []
    for titel, absaetze in abschnitte(version, stand):
        stuecke.append(titel + ".")
        stuecke.extend(absaetze)
    return stuecke
