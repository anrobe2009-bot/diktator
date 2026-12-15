# Änderungen am Diktator

Neueste Zeile oben. Jede nutzerwirksame Änderung erhöht die Version in `steuern/__init__.py`
und bekommt hier eine Zeile: Datum, Version, ein Satz.

- 15.12.2026, 0.6.3: Tastaturbedienung des Einstellungsfensters und der Dialoge nach DIN EN 301 549 und WCAG 2.2 Stufe AA überarbeitet, selbst mit KI-Unterstützung und automatischen Tests geprüft, noch nicht mit NVDA oder Orca getestet. Rückmeldungen sind willkommen. Die Diktiertaste ist im Reiter „Taste“ frei einstellbar (Voreinstellung Strg+Umschalt). Die Änderung gilt nach einem Neustart.
- 13.12.2026, 0.6.2: Linux-Paket (UNGETESTET mit Orca und echter Tastatur): selbstenthaltendes Programm (PyInstaller) mit Whisper small fest im Paket, als .deb (Installation nach /opt/diktator, Befehle diktator, diktator-aus, diktator-einstellungen, Anwendungsmenü, kein Autostart) und als .tar.gz mit Installationsskript ohne Root; das gepackte Programm läuft als ein Prozess mit Fäden, prüft beim Start xclip, xdotool, Abspieler und Aufnahme mit hörbarem Klartext, sagt Wayland und fehlendes Mikrofon an und legt Einstellungen im Konfigordner des Nutzers ab; der Quelltextbetrieb bleibt unverändert.
- 13.12.2026, 0.6.1: Windows-Paket vorbereitet (UNGETESTET): Whisper small fest im Paket mit Prüfung von Größe und SHA-256 beim Start, jeder Startschritt mit Frist (höchstens 60 s) und hörbarer Klartext-Ansage, PyInstaller-Spec, Bauskript, MSI per GitHub Actions (WiX, pro Benutzer, ohne Dialoge) mit ZIP-Rückfall; Linux-Start prüft Abhängigkeiten hörbar, sagt beim ersten Start „bereit“ an und kommt ohne feste Pfade aus; Vorbereitung des öffentlichen Repos (GPLv3, Drittlizenzen).
- 13.12.2026, 0.6.0: Windows-Fassung (UNGETESTET, Test mit NVDA steht aus): Plattform-Schicht, Tastaturhaken, Aufnahme mit sounddevice, Töne über winsound, Einfügen über die Win32-Zwischenablage, ein Prozess mit Fäden, Schlüssel mit DPAPI, Cloud-Motor ohne curl, Ansagen über NVDA, SAPI oder Tonfolge, Autostart und Mikrofonwahl im neuen Reiter System; Linux unverändert.
- 13.12.2026, 0.5.3: Einstellungsfenster neu geordnet: fünf Reiter (Motor, Schlüssel, Füllwörter, Töne, Über) mit je einem Thema, Überschrift und wenigen Elementen, bei Standardgröße ohne Bildlauf.
- 13.12.2026, 0.5.3: Der Motor steht jetzt in einer schmalen Zeile ganz oben („Motor: ◆ KI: OpenRouter“, Wort, Symbol und Farbe); das Fenster lässt sich vergrößern, Schrift und Abstände wachsen mit; das Statusfeld ist niedriger.
- 13.12.2026, 0.5.2: Bedienung nur mit der Tastatur: ausdrückliche Tab-Reihenfolge, Einstieg auf der Reiterleiste, Meldungen im fokussierbaren Feld „Status“, F1-Hilfe (beim ersten Öffnen einmal angesagt), deutlicher Fokusrahmen, Gruppen mit Namen.
- 13.12.2026, 0.5.2: Escape und Schließen fragen bei ungespeicherten Änderungen „Speichern, Verwerfen, Abbrechen“; Tonlautstärke und Tonausgabe speichern erst mit Eingabe (mit Probeton) oder Speichern; alle Alt-Kürzel sind eindeutig.
- 13.12.2026, 0.5.2: Der wirkungslose Reiter „Stil“ und das zweite Schlüsselfeld „OpenAI-API-Schlüssel“ sind entfernt; das Symbol „Diktator“ startet mit `--falls-aus` nie doppelt.
- 13.12.2026, 0.5.1: Neuer Starter „Diktator aus“ (`starter/Diktator aus.desktop`, ohne feste Nutzerpfade) beendet alle Prozesse der Kette mit Ansage und Endton.
- 13.12.2026, 0.5.1: Neuer Knopf „Diktator beenden“ in den Einstellungen (Alt+K) mit Rückfrage Ja/Nein, Fokus auf Nein; beendet auch das Fenster.
- 13.12.2026, 0.5.1: Der Start meldet hörbar „Diktator lief schon und startet neu“; neue Option `--falls-aus` startet nie doppelt, sondern sagt „Diktator läuft schon“.
- 12.12.2026, 0.5.0: Neue Einstellung „Tonausgabe“ (Reiter Töne): Ausgabegerät nur für die Töne wählbar, zum Beispiel ein Kopfhörer ohne Bluetooth-Verzögerung.
- 12.12.2026, 0.5.0: Der Startton kommt früher: Ausgangspuffer von 50 auf 20 ms, gemessen etwa 31 ms weniger Verzug.
- 12.12.2026, 0.4.0: Neue Seite „Über“ mit vorlesbarem Kurztext, Knopf „Über vorlesen“ und „Version ansagen“.
- 12.12.2026, 0.4.0: Eine einzige Wahl „Spracherkennung“ (OpenRouter, OpenAI, Lokal) statt zwei Feldern.
- 12.12.2026, 0.4.0: Anzeige „Aktueller Motor“ mit Knopf „Motor ansagen“ und Schalter für die Ansage nach jedem Diktat.
- 12.12.2026, 0.4.0: Feld „Schlüssel eintragen“ erkennt den Anbieter, prüft und testet den Schlüssel und legt ihn sicher ab.
- 12.12.2026, 0.4.0: Wiedergabefehler der Töne behoben, pw-play spielte den Mono-Strom als Stereo (doppelt so hoch, halb so lang).
- 12.12.2026, 0.4.0: Startton 988 Hz und Endton 784 Hz, je 0,2 s; Tonlautstärke mit drei Stufen leise, mittel, laut.
