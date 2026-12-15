# Barrierefreiheit: Tastaturprüfung (Diktator 0.6.3 für Windows und Linux)

Maßstab: EN 301 549 mit WCAG 2.2 AA (2.1.1, 2.1.2, 2.1.4, 2.4.3, 2.4.7, 4.1.2).
Stand der Prüfung: 14.12.2026. **Nichts davon ist mit echtem NVDA, JAWS oder Orca getestet.**

## Technik und Oberfläche
- Qt (PySide6). Es gibt ein Fenster: das Einstellungsfenster (`einstellungsmenue.py`, QDialog mit
  Reitern Motor, Schlüssel, Füllwörter, Töne, Taste, Über, unter Windows zusätzlich System) und zwei
  Rückfragen (QMessageBox: „Diktator beenden“, „Änderungen speichern?“).
- Kein Tray-Symbol und kein Hauptfenster. Das Diktieren läuft im Hintergrund über die globale Taste.

## Per Offscreen-Test belegt (`tests/test_barrierefreiheit.py`, `tests/test_tastatur.py`)
- Tab/Umschalt+Tab erreichen jedes Element in logischer Reihenfolge, ohne Tastaturfalle.
- Esc schließt das Fenster; bei ungespeicherten Änderungen kommt die Rückfrage, Fokus auf „Abbrechen“.
- Leertaste, Eingabetaste und Enter im Zahlenblock lösen jeden Knopf aus; Enter im Textfeld drückt keinen Knopf.
- Strg+A/C/X/V/Z im Eingabefeld, Strg+A/C im Statusfeld.
- Kontextmenü (Tastatur-Ereignis, wie Menütaste/Umschalt+F10) öffnet sich in Eingabe- und Lesefeldern.
- Alt+Buchstaben wechseln die Reiter und lösen Speichern, Diktator beenden, Schließen aus; keine doppelten Kürzel
  außer den im Test dokumentierten.
- Name, Beschreibung und Rolle aller fokussierbaren Elemente; Fokusrahmen und Kontrast in der Stildatei.
- Nach der Rückfrage „Diktator beenden“ (Nein) liegt der Fokus im Statusfeld.

## Behobene Lücke
- Die Knöpfe lösten mit der Eingabetaste nichts aus (nur mit der Leertaste), weil sie bewusst nicht
  „autoDefault“ sind. Ein Ereignisfilter in `einstellungsmenue.py` löst sie jetzt auch mit Enter aus.

## Globale Diktiertaste (einstellbar, Voreinstellung Strg+Umschalt halten, Doppeltipp)
- Neuer Reiter „Taste (x)“ (Alt+X; der Screenreader-Name ist „Taste“) im Einstellungsfenster: Auswahlliste „Diktiertaste“ (Pfeiltasten) und Knopf „Taste jetzt aufnehmen“ (Alt+J). Name und Beschreibung sind für beide gesetzt, beide stehen in der Tab-Reihenfolge. Die Liste hat kein Alt-Kürzel: alle Buchstaben sind vergeben, nur x blieb frei.
- Angeboten werden nur Belegungen, die die bestehende Erkennung (X11-XInput2 und Windows-Haken) mit denselben neutralen Namen liefert: Strg+Umschalt (Voreinstellung), Strg+Umschalt+D, Strg+Alt+D, F9, F8, rechte Strg-Taste. Die Taste wird nie abgefangen, sie geht auch an das aktive Programm.
- Aufnahme: Knopf auslösen (Leertaste oder Eingabe), nächste Kombination drücken. Esc bricht ab, ein Fokuswechsel beendet sie, nach 15 s endet sie von selbst, jede abgelehnte Taste beendet sie ebenfalls: keine Tastaturfalle. Das Ergebnis steht im Statusfeld (Fokus dorthin) und als Ansage-Ereignis.
- Abgelehnt mit Klartext: Einfügen, Feststelltaste, Num-Block, Tab, Eingabe, Esc, einzelne Buchstaben, Ziffern und Satzzeichen ohne Strg oder Alt (WCAG 2.1.4), Umschalt+Buchstabe, Windows-/Super-Taste, Leertaste allein, Strg+A/C/V/X/Y/Z (Strg+V sendet der Diktator selbst), einzelne Umschalttasten (außer rechter Strg-Taste und Strg+Umschalt). Dieselbe Prüfung gilt beim Laden der Datei: ungültig heißt Voreinstellung.
- Speicherort: Schlüssel `diktiertaste` in der Einstellungsdatei; ältere Dateien ohne Schlüssel laufen mit Strg+Umschalt. Eine neue Taste gilt erst nach einem Neustart des Diktators (das sagt die Meldung beim Speichern).
- Weiterhin: kein Ein-Tasten-Kürzel ohne Modifikator außer Funktionstasten, die der Nutzer bewusst wählt; eine fremde Taste dazu sperrt wie bisher. Quelltextprüfung in `test_tastatur.py`.
- **Offen:** Erkennung der rechten Strg-Taste in der Aufnahme beruht auf den Systemcodes von Qt (Windows VK_RCONTROL, X11 Control_R); am echten Gerät nicht geprüft. Rückfall: aus der Liste wählen.

## Nicht geprüft
- Echte Screenreader (NVDA, JAWS, Orca), echte Tastatur, Wayland, echtes Windows.
- Echtes Tastaturverhalten der globalen Taste am Gerät; Sichtprüfung des Fokus am echten Bildschirm.
- Die Menütaste selbst: im Test wird das Kontextmenü-Ereignis gesendet, nicht die Taste.
- Fokus nach den Rückfragen mit echtem `exec()`: Rückfragen sind im Test ersetzt.
