# Diktat2 – Regeln für den Neubau

- Nur in diesem Neubau arbeiten. `diktat_alt` ist eingefroren.
- Kein AT-SPI im Projekt: Atspi, pyatspi und gi.repository.Atspi sind verboten.
- Der Kern bleibt ohne Qt und ohne Fenster.
- Keine Tests auf dem echten Desktop: kein Mikrofon, keine Tastenabfrage,
  kein Fenster und kein Ton. Tests ausschließlich über `tools/tests_still.sh`.
- Vosk ist gestrichen.
- Deutsche Bezeichner verwenden. Fehler mit dem Python-Modul `logging` protokollieren.
- Spätere Aktivierung: Strg+Umschalt gehalten plus Doppeltipp. In Stufe 0
  keine Tastaturüberwachung implementieren.
- Barrierefreiheit hat Vorrang: Schriftfaktor 1,8, keine abgeschnittenen Inhalte,
  Kontrast mindestens 4,5:1 und jede Aktion ansagen (erst in späteren Stufen).
- Keine Inline-Skripte, Inline-Styles oder Inline-Event-Handler; flexible Raster,
  keine festen Pixelgrößen.
- Kein Netzwerk, keine Installation, kein Commit und kein Push.
- Keine Schlüssel, Zugangsdaten, Tokens oder Passwörter lesen oder ausgeben.
- Nach Änderungen die zugehörigen Tests ausführen und Fehler sofort beheben.
  Umgebungsfehler nicht durch Teständerungen umgehen und nicht erneut versuchen;
  als „umgebungsbedingt, Claude prüft: <Testnamen>“ berichten.

## Version und Änderungsliste

Die Version steht nur in `steuern/__init__.py` (`VERSION`, `STAND`). Jede nutzerwirksame
Änderung erhöht sie (Patch-Stelle, bei neuen Funktionen die Minor-Stelle) und hängt oben
eine Zeile `- TT.MM.JJJJ, Version: Satz auf Deutsch.` an `CHANGELOG.md`. Ein Test prüft,
dass die neueste Zeile die aktuelle Version nennt.

## Protokolle und stille Tests

Das Anwendungsprotokoll liegt standardmäßig unter
`~/.local/share/diktat2/diktat2.log`. `DIKTAT2_LOG_DATEI` lenkt es um.
Der Import des Kerns erzeugt keine Datei.

`tools/tests_still.sh` startet jedes Testmodul in einem eigenen Prozess mit
Zeitgrenze (standardmäßig 60 Sekunden, einstellbar mit
`DIKTAT2_TEST_ZEITGRENZE`). Es verwendet nice und ionice, soweit vorhanden.
Fehlen diese, meldet das Testprotokoll die Einschränkung.
Die Ausgabe enthält nur gruen/rot, Testanzahlen und Fundstellen.
Details stehen unter `~/.local/share/diktat2/testlauf.log`, umlenkbar mit
`DIKTAT2_TEST_LOG_DATEI`. Für auf den Projektordner beschränkte Läufe beide
Protokollpfade ins Projekt umleiten. `CWB_PYTHON` wählt den Interpreter.
