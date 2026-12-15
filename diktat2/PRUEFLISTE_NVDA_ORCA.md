# Prüfliste Einstellungsfenster mit NVDA (Windows) und Orca (Linux)

Version 0.6.3. Bitte nur mit der Tastatur bedienen. Öffnen: Starter „Diktator Einstellungen“
oder `python3 -m diktat2 einstellungen`. Zu jedem Schritt steht, was der Screenreader sagen soll.
„Sinngemäß“ heißt: Wortlaut darf abweichen, die Information muss da sein.

Gesamtschau: Zuerst Teil 1 bis 8 nacheinander, dann den Ergebnisbogen am Ende ausfüllen.

## 1. Öffnen und Einstieg
1. Fenster öffnen. Erwartet: Fenstername „Diktator – Einstellungen, Version 0.6.3“, dann
   „Einstellungskategorien, Reiter Motor“ (Fokus auf der Reiterleiste).
2. Beim allerersten Öffnen auf diesem Rechner: Die Hilfe wird einmal gesprochen
   („Mit Tab geht es durch die Elemente …“). Beim zweiten Öffnen nicht mehr.
3. F1 drücken. Erwartet: Die Hilfe wird vorgelesen, der Fokus liegt im Feld „Status“.

## 2. Reiterleiste
1. Pfeil rechts und links. Erwartet sind „Motor“, „Schlüssel“, „Füllwörter“, „Töne“, unter Windows zusätzlich „System“, dann „Taste“ und „Über“. Die Position wird angesagt (Linux „1 von 6“, Windows „1 von 7“).
2. Strg+Tab wechselt ebenfalls den Reiter.
3. Mit der Maus: Ein Klick auf einen Reiter wechselt ihn, das Fenster lässt sich über den
   Vollbild-Knopf oben rechts vergrößern. Schrift und Abstände wachsen mit.

## 3. Tab-Durchlauf je Reiter
Von der Reiterleiste aus Tab drücken. Zuerst kommt immer „Aktueller Motor“ (Lesefeld mit
„Motor: …“, Wort, Symbol), danach die Elemente des Reiters, am Ende „Status“, „Speichern“,
„Diktator beenden“, „Schließen“, dann wieder die Reiterleiste. Umschalt+Tab geht genau rückwärts.

| Reiter | Reihenfolge der Elemente |
|--------|--------------------------|
| Motor | Spracherkennung → Lokales Modell → (OpenAI-Modell, nur bei OpenAI wählbar) → Motor bei jedem Diktat ansagen → Motor ansagen → Speichern und Diktator starten |
| Schlüssel | Schlüssel eintragen → Schlüssel prüfen und ablegen → Funktion testen → (Ersetzen bestätigen, nur nach passender Meldung) → Schlüssel löschen |
| Füllwörter | Füllwörter entfernen → Zusätzliche Füllwörter |
| Töne | Tonlautstärke → Tonausgabe |
| System (nur Windows) | Autostart → Mikrofon |
| Taste | Diktiertaste → Taste jetzt aufnehmen |
| Über | Über den Diktator (Text, Pfeiltasten) → Über vorlesen → Version ansagen |

Erwartet bei jedem Element: Name, Art (Schaltfläche, Auswahlfeld, Kontrollkästchen …) und die
kurze Beschreibung. Kein Reiter braucht einen Bildlauf; im sehr kleinen Fenster darf er scrollen.

## 4. Töne
- Pfeiltasten in „Tonlautstärke“: nur die Auswahl ändert sich, kein Ton, nichts wird gespeichert.
- Eingabe: Meldung „Tonlautstärke … übernommen. Probeton gespielt.“ und der Startton
  (988 Hz) in der gewählten Lautstärke ist zu hören. „Tonausgabe“ genauso, auf dem gewählten Gerät.

## 5. Über
Escape hält das Vorlesen an. Es gibt keinen Reiter „Stil“ mehr.

## 6. Meldungen und Status
1. Gültigen Schlüssel in „Schlüssel eintragen“ einfügen, Eingabe. Erwartet: „Prüfe, einen
   Moment“, dann hörbar das Ergebnis; der Fokus liegt im Feld „Status“ und liest den Text.
2. Mit Tab zu „Status“: Der letzte Text ist mit den Pfeiltasten nachlesbar.
3. „Speichern“: Fokus wechselt in „Status“, Text „Einstellungen gespeichert …“.
4. „Aktueller Motor“ (oben) ist per Tab erreichbar und liest „Motor: ◆ KI: OpenRouter“ oder
   „Motor: ■ Lokal: Whisper small“ (Symbol, Wort; Rückfall ▲, noch nicht diktiert ○).

## 7. Schließen mit Escape
1. Eine Einstellung ändern (zum Beispiel „Lokales Modell“ im Reiter Motor), dann Escape.
   Erwartet: Frage „Änderungen speichern?“ mit „Speichern“, „Verwerfen“, „Abbrechen“;
   der Fokus liegt auf „Abbrechen“.
2. Abbrechen: Fenster bleibt, Status sagt „Abgebrochen …“. Verwerfen: Fenster schließt ohne
   Speichern. Speichern: speichert und schließt.
3. Ohne Änderung schließt Escape sofort.
4. „Diktator beenden“: Rückfrage „Diktator wirklich beenden?“, Fokus auf „Nein“.

## 8. Alt-Kürzel und Sehen
1. Alt+Buchstabe springt zum Feld oder löst den Knopf aus. Jeder Buchstabe gilt nur einmal.
   Unterstrichen sichtbar: Reiter M, S, F, T, unter Windows zusätzlich Y, dann X, Ü; Motor-Reiter: P (Spracherkennung), L, O, B
   (Diktat ansagen), A (Motor ansagen), U (starten); Schlüssel-Reiter: E (eintragen), D (prüfen),
   N (testen), R (ersetzen), Ö (löschen); Füllwörter: W, Z; Töne: Ä (Tonlautstärke), G; Über:
   V, I; unten: C (Speichern), K (Diktator beenden), H (Schließen).
2. Sehrest: Der Fokus hat einen gelben, dicken Rahmen (Motorzeile: weiß). Die Schrift ist groß
   (1,8-fach der Systemschrift), nichts ist abgeschnitten, das Fenster lässt sich vergrößern.
3. Das Symbol „Diktator“ auf dem Schreibtisch (neu installieren, sonst ist es noch das alte):
   bei laufendem Diktator sagt es „Diktator läuft schon“ und startet nicht neu.
   „Speichern und Diktator starten“ im Fenster startet bewusst neu.

## Offene Punkte, nur mit echtem Screenreader klärbar
- Wird die Meldung im Statusfeld auch ohne Fokuswechsel angesagt (Ansage-Ereignis)? Unter
  Windows hängt das an Qt und NVDA, unter Linux an Orca.
- Qt meldet für Auswahlfelder als „Name“ den aktuellen Wert statt der Beschriftung (im Test
  beobachtet). Sagt der Screenreader trotzdem „Tonlautstärke, Auswahlfeld, Laut“?
- Wird „Einstellungskategorien, Reiter Motor“ beim Öffnen gesagt?
- Liest der Screenreader die Seitenüberschrift („Motor“, „Schlüssel“ …) mit, oder nur den Reiternamen?
- Erste Hilfe-Ansage beim ersten Öffnen: Sprachausgabe und Screenreader überlagern sich?

## Ergebnisbogen

Prüfer/in: ______________  Datum: __________  Screenreader/Version: ______________
System: ☐ Windows  ☐ Linux (Orca)

| Nr | Prüfpunkt | Ja / Nein | Anmerkung |
|----|-----------|-----------|-----------|
| 1.1 | Fenstername und Reiter beim Öffnen gesagt | | |
| 1.2 | Hilfe beim ersten Öffnen einmal angesagt | | |
| 1.3 | F1 liest die Hilfe, Fokus im Status | | |
| 2.1 | Reiter mit Pfeiltasten benannt und mit Position | | |
| 3.1 | Reihenfolge je Reiter wie in der Tabelle (zuerst Aktueller Motor) | | |
| 3.2 | Alle Elemente mit Name, Art, Beschreibung | | |
| 3.3 | Umschalt+Tab genau rückwärts | | |
| 4.1 | Töne: Pfeiltasten ändern nur die Auswahl | | |
| 4.2 | Eingabe spielt Probeton und meldet „übernommen“ | | |
| 4.3 | Auswahlfeld sagt Beschriftung und Wert | | |
| 5.1 | Über-Text lesbar, Vorlesen und Escape | | |
| 5.2 | Fenster per Maus vergrößern: Schrift und Abstände wachsen, nichts abgeschnitten | | |
| 6.1 | Schlüsselergebnis wird vorgelesen | | |
| 6.2 | Status per Tab erreichbar und nachlesbar | | |
| 6.3 | Aktueller Motor per Tab lesbar | | |
| 7.1 | Escape mit Änderung fragt, Fokus auf Abbrechen | | |
| 7.2 | Speichern, Verwerfen, Abbrechen wirken richtig | | |
| 7.3 | Escape ohne Änderung schließt sofort | | |
| 8.1 | Alt-Kürzel funktionieren, keine Doppelten | | |
| 8.2 | Fokusrahmen immer deutlich sichtbar | | |
| 8.3 | Symbol „Diktator“ sagt bei laufender Kette „läuft schon“ | | |
| 9 | Seitenüberschrift oder Reitername wird beim Reiterwechsel angesagt | | |

Freie Anmerkungen: ____________________________________________

## Windows mit NVDA (neu in 0.6.0, noch nie ausgeführt)

Bitte nur mit der Tastatur. Jeder Punkt ist unbestätigt, bis ihn jemand mit NVDA abgehakt hat.

1. `diktator.pyw` starten. Erwartet: Es kommt kein Fenster. Ein zweiter Start sagt „Diktator läuft schon.“
2. Strg und Umschalt halten, sprechen, loslassen. Erwartet: Startton, später Endton, Text im aktiven Fenster.
3. Während NVDA liest, Strg und Umschalt drücken. Erwartet: NVDA bleibt bedienbar, der Tastaturwechsel auch.
4. Ohne Mikrofon diktieren. Erwartet: Fehlerton und eine gesprochene Meldung zum Mikrofon.
5. Ohne Netz und ohne lokales Modell diktieren. Erwartet: gesprochene Meldung, kein Schweigen.
6. In Windows Terminal, cmd und PowerShell einfügen. Erwartet: Text erscheint, Zwischenablage ist danach wie vorher (auch ein Bild oder Dateien).
7. Einstellungen öffnen, Reiter System: Autostart (Standard aus), Mikrofon. Erwartet: NVDA nennt Namen und Zustand, Alt+Y wählt den Reiter.
8. „Diktator beenden“ im Fenster und `diktator.pyw aus`. Erwartet: Endton, Prozess weg.
9. Ansagen mit NVDA: kommt jede Meldung genau einmal (keine Doppelung mit dem Statusfeld)?

## Windows-Paket und MSI (neu in 0.6.1, noch nie ausgeführt)

Nur mit der Tastatur, mit NVDA. Jeder Punkt ist unbestätigt, bis ihn jemand abgehakt hat.

1. MSI per Doppelklick installieren. Erwartet: keine Eingabe nötig, kein Administrator, am Ende
   die Ansage „Diktator ist installiert. Zum Starten im Startmenü Diktator wählen …“ (bei
   `msiexec /qn` bleibt sie still).
2. Startmenü: Einträge „Diktator“, „Diktator aus“, „Diktator Einstellungen“ sind auffindbar.
3. „Diktator“ starten. Erwartet: höchstens 60 s, dann beim ersten Mal „Diktator ist bereit, mit Strg und
   Umschalt halten und sprechen.“, später „Diktator ist bereit.“. Dauert es länger als vier Sekunden: „Diktator startet. Bitte einen Moment warten.“
4. Ohne Internet und ohne Schlüssel diktieren. Erwartet: lokale Erkennung mit Whisper small.
5. Ordner `modelle\faster-whisper-small` umbenennen und starten. Erwartet: „Das Spracherkennungsmodell
   fehlt. Bitte Diktator neu installieren.“ (danach zurückbenennen).
6. Eine Datei im Modellordner verändern. Erwartet: „Das Spracherkennungsmodell ist beschädigt …“.
7. Deinstallieren (Einstellungen, Apps). Erwartet: Programmordner und Startmenü-Einträge weg;
   Schlüssel und Einstellungen unter `%APPDATA%\Diktator` bleiben.
8. Prüfen, ob NVDA beim Start durch das Laden des Modells (rund 5 s) bedienbar bleibt.

## Diktiertaste (Reiter „Taste“, UNGEPRÜFT mit echtem Screenreader)
1. Reiter „Taste (x)“ mit Alt+X öffnen. Erwartet: Das Screenreader-Fenster nennt „Taste“, dann „Diktiertaste“, Auswahlliste, aktueller Wert „Strg+Umschalt (Voreinstellung)“.
2. Mit den Pfeiltasten durch die Liste. Erwartet: jeder Eintrag wird vorgelesen.
3. Mit Tab zu „Taste jetzt aufnehmen“ (Alt+J), Leertaste oder Eingabe. Erwartet: Ansage „Aufnahme läuft …“; Strg+Alt+D drücken; Fokus liegt danach im Feld „Status“ mit „Taste aufgenommen: Strg+Alt+D …“.
4. Aufnahme mit Esc abbrechen, mit Tab verlassen, mit Einfügen, Feststelltaste, Tab, einem einzelnen Buchstaben versuchen. Erwartet: eine verständliche Meldung, keine Falle.
5. Rechte Strg-Taste allein aufnehmen. Erwartet: „Rechte Strg-Taste“; sonst Hinweis, aus der Liste zu wählen (Windows und Linux ungeprüft).
6. Speichern, Diktator neu starten. Erwartet: die gewählte Taste startet das Diktat, die Bereit-Ansage nennt sie.
