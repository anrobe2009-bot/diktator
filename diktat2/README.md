# Diktat2: Erkennungskern

## Kommandozeile (Etappe 1)

Aus dem Ordner über `diktat2` (also `~/projekte/diktator`):

```sh
python -m diktat2 aufnehmen --sekunden 5 --ziel probe.wav
python -m diktat2 erkennen probe.wav
python -m diktat2 diktieren
python -m diktat2 diktieren --stopp-datei /tmp/diktat2-stopp --hoechstens 120
```

`aufnehmen` nimmt mit pw-record (sonst parecord oder arecord) in 16 kHz, mono,
16 Bit auf und legt die Datei neu an; vorhandene Dateien werden nicht überschrieben.
`diktieren` nimmt auf, bis die Stopp-Datei entsteht (ihr Pfad steht auf der
Fehlerausgabe; Vorgabe im eigenen temporären Ordner), erkennt und schreibt nur
den Text auf die Standardausgabe. Eine selbst gewählte Stopp-Datei darf beim
Start nicht vorhanden sein und wird nicht gelöscht. Das Modell lädt schon
während der Aufnahme. Temporäre Dateien werden danach entfernt.
Rückgabewerte: 0 erfolgreich, 1 Fehler, 2 falscher Aufruf, 3 kein Mikrofon,
4 Modell fehlt, 5 leere Aufnahme, 6 nach dem Füllwortfilter kein Text,
130 abgebrochen. Das Protokoll enthält nur Längen, Zeiten und die Anzahl
entfernter Füllwörter, nie den erkannten Text.

## Einstellungen

Das Symbol „Diktator Einstellungen“ öffnet das Fenster (PySide6).
Optional das Symbol aus dem Projektordner auf dem Schreibtisch installieren:

```sh
install -m 755 "$HOME/projekte/diktator/diktat2/starter/Diktator Einstellungen.desktop" "$(xdg-user-dir DESKTOP)/Diktator Einstellungen.desktop"
```

## Ausschalten

- Starter „Diktator aus“ (`starter/Diktator aus.desktop`): beendet alle Prozesse der Kette,
  sagt „Diktator beendet“ und spielt den bestehenden Endton (784 Hz). Er enthält keinen
  festen Nutzerpfad: Er sucht `tools/diktator_stop.sh` über die Umgebungsvariable
  `DIKTATOR_HOME`, sonst relativ zur Starter-Datei (wenn sie per Verknüpfung auf den
  Projektordner zeigt), sonst unter `$HOME/projekte/diktator`. Installieren:
  `install -m 755 "<Projekt>/diktat2/starter/Diktator aus.desktop" "$(xdg-user-dir DESKTOP)/"`
  (eine Kopie findet das Projekt nur über `DIKTATOR_HOME` oder den dritten Pfad).
- Knopf „Diktator beenden“ (Alt+K) im Einstellungsfenster, unten neben „Speichern“:
  Rückfrage „Diktator wirklich beenden?“ mit Ja und Nein, der Fokus liegt auf Nein.
  Ja beendet die Kette über dasselbe Skript und schließt danach das Fenster.
- Auf der Kommandozeile: `tools/diktator_stop.sh`. Exit-Code 0 bei Erfolg, sonst ungleich 0.
- `tools/diktator_start.sh` startet bei laufender Kette neu und sagt „Diktator lief schon und
  startet neu“. Mit `--falls-aus` startet es nie neu, sondern sagt „Diktator läuft schon“.
  Das Symbol „Diktator“ (`tools/diktator.desktop.vorlage`) ruft es mit `--falls-aus` auf,
  „Speichern und Diktator starten“ im Fenster startet bewusst neu.

Mit Tab und Umschalt+Tab zwischen den Elementen wechseln und
mit Strg+Tab die Kategorie wechseln. Die Auswahl steht in
`diktat2/einstellungen.json`. Standard sind lokales Whisper small und die
Tonlautstärke „laut“. Eine vorhandene lokale Modellwahl wird übernommen.
Der frühere Reiter „Stil“ ist entfernt (die vier Stile wirkten nicht); ein in der Datei
vorhandener Wert `stil` bleibt unberührt.

Bedienung nur mit der Tastatur (Prüfliste für NVDA und Orca: `PRUEFLISTE_NVDA_ORCA.md`):
- Das Fenster hat fünf Reiter mit je einem Thema: „Motor“ (Spracherkennung, lokales und
  OpenAI-Modell, Motor ansagen, Speichern und Diktator starten), „Schlüssel“ (eintragen,
  prüfen, testen, ersetzen, löschen), „Füllwörter“, „Töne“ und „Über“. Jeder Reiter hat eine
  Überschrift; bei Standardgröße scrollt keiner.
- Ganz oben steht eine einzeilige Motorzeile „Motor: ◆ KI: OpenRouter“ (Wort, Symbol und Farbe;
  Name „Aktueller Motor“). Unten stehen das Statusfeld (zwei Zeilen) und die Knöpfe Speichern,
  Diktator beenden, Schließen.
- Das Fenster lässt sich vergrößern (Vollbild-Knopf oben rechts): Schrift und Abstände wachsen
  bis zum 1,5-fachen mit, bei kleinem Fenster darf ein Reiter scrollen.
- Beim Öffnen liegt der Fokus auf der Reiterleiste („Einstellungskategorien“). Tab führt
  zuerst zur Motorzeile, dann durch den Reiter, danach zu „Status“ und den Knöpfen unten.
  Die Motorzeile ist der zweite Halt, weil Qt beim Umlauf zur Reiterleiste springt und sie
  sonst nur rückwärts erreichbar wäre.
- Meldungen stehen im schreibgeschützten, fokussierbaren Feld „Status“ (zusätzlich geht ein
  Ansage-Ereignis hinaus). Nach Schlüsselprüfung, Speichern und Starten liegt der Fokus dort.
- F1 liest eine kurze Hilfe; sie wird beim ersten Öffnen einmal angesagt (Merkdatei
  `~/.local/share/diktat2/hilfe_gesehen`, umlenkbar mit `DIKTAT2_HILFE_DATEI`).
- Escape und „Schließen“ fragen bei ungespeicherten Änderungen: Speichern, Verwerfen,
  Abbrechen (Fokus auf Abbrechen).
- Die Auswahlfelder „Tonlautstärke“ und „Tonausgabe“ speichern nicht bei jedem Pfeiltastendruck.
  Eingabe übernimmt die Wahl und spielt den bestehenden Startton als Probe; Speichern
  übernimmt ebenfalls.
- Jedes Alt-Kürzel kommt nur einmal im Fenster vor; ein Test hält das fest.

Unter „Füllwörter“ ist „Füllwörter entfernen“ standardmäßig eingeschaltet.
Die Standardliste ist ä, äh, ähh, ähm, ähem, öh, öhm, hm, hmm, mhm und mmh.
Eigene zusätzliche Wörter können mit Komma oder Leerzeichen getrennt eingetragen
werden. Der Filter wirkt nach OpenRouter, OpenAI und lokaler Erkennung einschließlich
Rückfall, nur an ganzen Wörtern. Besteht das Diktat nur aus Füllwörtern, wird nichts
eingefügt und kein Fehler gemeldet.

OpenAI erhält das Audio zur Transkription. „Speichern“ legt einen neu
eingegebenen Schlüssel lokal in `~/.config/diktator/schluessel` ab
(Datei 600, Ordner 700). Im Fenster steht der Status „hinterlegt“ oder
„nicht hinterlegt“. „Schlüssel löschen“ entfernt die lokale Datei.
Die Prozessvariable `OPENAI_API_KEY` hat Vorrang. Bei fehlendem
Schlüssel oder gescheitertem Aufruf übernimmt das gewählte lokale Whisper.
Der Rückfall erscheint in der Fehlerausgabe, im Protokoll und beim
Diktieren als kurzer Desktop-Hinweis, sofern Desktop-Benachrichtigungen verfügbar sind.

Echtlauf mit dem echten Modell (Sprache von espeak-ng, ohne Mikrofon):
`DIKTAT2_ECHT=1 sh tools/tests_still.sh tests.echt_erkennen`. Ohne die
Variable wird er nicht gestartet.

## Tastenprozess (Etappe 2a)

Aus dem Ordner über `diktat2`: `python -m diktat2.taste`. Der Prozess liest nur
rohe Tastenereignisse über XInput2 (python-xlib, keine Tastengriffe, nichts
wird gesendet) und schreibt je Ereignis eine Zeile auf die Standardausgabe:
`START` (Diktiertaste ab 0,25 s gehalten, Voreinstellung Strg+Umschalt), `STOPP` (losgelassen oder dritte
Taste dazu), `UMSCHALTEN` (zweimal kurz hintereinander, Fenster 0,4 s).
Ohne `DISPLAY` oder bei Verbindungsverlust kommt eine kurze Meldung auf die
Fehlerausgabe und der Rückgabewert ist ungleich 0 (3 kein Bildschirm, 1 sonst).
Das Protokoll enthält nur die Zustände mit Zeit, nie die gedrückten Tasten.
Die Zustandsmaschine (`taste/zustand.py`) hat keinen Systemzugriff; die echte
Quelle (`taste/quelle.py`) ist in den Tests nur ohne Display geprüft.

## Tonprozess (Etappe 2b)

Aufruf aus dem Ordner über `diktat2`: `python -m diktat2.taste | python -m diktat2.ton`.
Der Tonprozess liest Zeilen von der Standardeingabe und spielt sofort einen Ton:
`START` ein Ton (988 Hz, 0,2 s), `STOPP` und `FERTIG` jeweils ein einzelner
tieferer Ton (784 Hz, 0,2 s), `FEHLER` ein tiefer langer Ton (330 Hz).
`UMSCHALTEN` und unbekannte Zeilen bleiben still.
Die Töne entstehen beim Start einmal im Code (Sinus, 48000 Hz, mono, 16 Bit)
und gehen über `pw-play`, sonst `paplay`, ohne auf den vorigen Ton zu warten.
Start- und Fertig-Ton haben keinen stillen Vorlauf und je 15 ms Ein- und Ausblendung.
Dieser Klang ist abgenommen (Auftrag 6549) und durch `StandardKlangTest` geschützt.
Option, standardmäßig AUS: `DIKTAT2_TON_AUSKLANG=1` (hinten 50 ms Hann, dazu mindestens
300 ms digitale Stille hinter jedem Ton). Fest eingebaut ist dagegen `--channels 1` für
`pw-play` (und Kanal, Rate, Format für `paplay`): ohne diese Angabe liest `pw-play` den
Mono-Strom von stdin als Stereo, die Töne klängen doppelt so hoch und halb so lang. Das ist
ein Fehler, keine Klangwahl (gemessen mit `tools/tonmessung.py`).
Am echten Ausgang messen: `python3 tools/tonmessung.py` (Monitor des Standard-Ausgabegeräts,
nur lesend; die Töne sind hörbar).
Tonausgabe: Im Einstellungsfenster (Reiter Töne, Feld „Tonausgabe“) lässt sich ein Ausgabegerät
nur für die Töne wählen (Standard: wie das System), zum Beispiel ein Kopfhörer ohne
Bluetooth-Verzögerung. Der Wach-Strom folgt der Wahl nach etwa einer Sekunde ohne Neustart.
`DIKTAT2_TON_PUFFER_MS` (5 bis 200) überschreibt den Ausgangspuffer des Players nur für den
Tonprozess, die Systemkonfiguration bleibt unberührt.
Die Tonlautstärke hat drei Stufen: leise (0,1), mittel (0,25) und laut (0,4 der
Vollaussteuerung, Standard). Start-, Ende- und Fehlerton werden gemeinsam skaliert.
Sie ist im Einstellungsfenster unter „Töne“ wählbar, wird mit Eingabe (mit Probeton) oder
Speichern übernommen und gilt ab dem nächsten Ton ohne Neustart (der Tonprozess bemerkt die geänderte
Einstellungsdatei). Ein gültiger Wert in `DIKTAT2_TON_LAUTSTAERKE` (0,1 bis 1,0)
hat als bisherige Umgebungsoption Vorrang und bleibt fest. Die feste Pegelgrenze
liegt bei 0,4 der Vollaussteuerung, „laut“ nutzt sie voll aus.

Wach-Strom: Solange der Tonprozess läuft, spielt ein zweiter Unterprozess
dauernd Stille über denselben Ausgang, damit dieser nicht einschläft und den
ersten Ton nach einer Pause verschluckt. `DIKTAT2_TON_WACH=0` schaltet ihn ab. Statt reiner Null spielt er einen Hauch Rauschen
(höchstens ±1 von 32768, etwa -90 dBFS), damit Verstärker nicht bei digitaler Stille stumm
schalten; `DIKTAT2_TON_RAUSCHEN=0` stellt auf reine Stille um. Der Ausgangspuffer beträgt
50 ms; wartet der Schreibfaden länger, steht im Protokoll „Tonfaden … ms zu spät“.
Fehlt das Wiedergabewerkzeug, meldet der Prozess das einmal kurz auf der
Fehlerausgabe, liest weiter (der Tastenprozess bleibt ungestört) und endet am
Ende der Eingabe mit Rückgabewert 3; ist der Ausgang nicht erreichbar, ist er 1.
Das Protokoll enthält nur Ereignisart und Zeit, nie Text. Die Tests spielen
keinen Ton und starten nur Attrappen; der echte Ton ist nicht geprüft.

## Erkennen einzelner Dateien

Aus dem Ordner `diktat2`:

```sh
python -m kern.erkennen aufnahme.wav
python -m kern.erkennen aufnahme.wav --modell medium
```

Die Aufnahme muss eine WAV-Datei mit 16 kHz, einem Kanal und 16 Bit sein.
Kein Fenster, Mikrofonzugriff oder Ton wird gestartet. Es gibt keine Downloads;
das gewählte faster-whisper-Modell muss bereits lokal verfügbar sein.

`einstellungen.json` enthält `"modell"` mit `tiny`, `base`, `small`, `medium` oder `turbo`
(Standard `turbo`; `tiny` muss erst lokal bereitliegen, es ist zurzeit nicht installiert).
Je ein Satz zu den Modellen: `small` schnell (etwa 9 % Wortfehler, 1 s), `medium` genau
(etwa 8 %, 3 s), `turbo` am genauesten (etwa 5 %, 4 bis 5 s). Gemessen an zwölf
synthetischen Testsätzen, nur eine Näherung an echte Stimmen. Der laufende Diktator
liest das Modell aus dieser Datei und braucht nach einer Änderung einen Neustart.
Der Parameter `--modell` hat Vorrang. `--einstellungen` wählt eine andere
Einstellungsdatei, `--wortliste` eine andere Wortlistendatei.
In Python gilt entsprechend:

```python
from kern.erkennen import erkennen

text = erkennen("aufnahme.wav", modellname="medium")
```

Jedes Modell wird je Prozess nur einmal geladen, auch bei gleichzeitigen
Aufrufen. Wechsel zwischen small und medium behalten beide Modelle im Speicher.
Ladezeit (einschließlich Wiederverwendung) und Erkennungszeit werden je Aufruf
protokolliert, bei fehlgeschlagenen Versuchen ebenfalls.
Das Protokoll liegt standardmäßig unter `~/.local/share/diktat2/diktat2.log`;
`DIKTAT2_LOG_DATEI` kann den Pfad umleiten.

`woerter.txt` übernimmt die 13 Vorgabewörter aus
`diktat_alt/konfig.py`, Liste `STANDARD_WOERTER`. Eine zusätzliche Wortlistendatei
liegt im alten Projekt nicht vor. Daten außerhalb des Projekts wurden nicht
gelesen; `diktat_alt` bleibt unverändert.
Eine Zeile enthält einen Namen oder Fachbegriff. Beim Lesen werden Leerzeilen,
Kommentare mit `#`, doppelte Wörter (auch bei anderer Großschreibung), reine
Zahlen, Steuerzeichen, URLs und Einträge über 100 Zeichen entfernt.
Mehrteilige Namen, Umlaute, Punkte, Bindestriche und Apostrophe bleiben erhalten.
Die bereinigten Wörter gehen als `initial_prompt` an die Erkennung.
Eine vollständig leere Liste ergibt keinen Hinweistext. Eine fehlende oder
unlesbare Liste sowie eine ungültige Modellwahl werden als kurzer Fehler gemeldet;
es wird kein stiller Ersatz verwendet.

Tests ausschließlich mit `sh tools/tests_still.sh` ausführen. Alle Modellaufrufe
werden durch Attrappen ersetzt. Die Tests benötigen weder Modelldateien noch
Netzwerk, Ton oder Desktop. Bei auf das Projekt beschränkten Läufen
`DIKTAT2_TEST_LOG_DATEI` und `DIKTAT2_LOG_DATEI` auf Dateien im Projekt setzen.
Eine echte Erkennung mit small oder medium bleibt gesondert zu prüfen.

### Diktiertaste einstellen

Einstellungsfenster, Reiter „Taste (x)“ (Alt+X): Auswahlliste mit Strg+Umschalt (Voreinstellung), Strg+Umschalt+D,
Strg+Alt+D, F9, F8 und rechte Strg-Taste (halten oder zweimal tippen); dazu „Taste jetzt aufnehmen“
(Esc bricht ab). Gespeichert wird `"diktiertaste"` in `einstellungen.json` (Beispiel
`"strg+alt+d"`); fehlt der Schlüssel oder ist er ungültig, gilt Strg+Umschalt. Abgelehnt werden
Einfügen, Feststelltaste, Num-Block, Tab, Eingabe, Esc, einzelne Buchstaben, Ziffern und
Satzzeichen, die Windows-Taste und die Leertaste allein. Die Taste gilt nach einem Neustart des
Diktators und wird nicht abgefangen, sie geht auch an das aktive Programm. Prüfung und Namen:
`kern/tastenbelegung.py`.

## Steuerprozess (Etappe 2d)

Aufruf aus dem Projektordner: `tools/diktator_start.sh`; einzeln:
`python3 -m diktat2.steuern`.
Die Diktiertaste (Voreinstellung Strg+Umschalt) halten startet die Aufnahme und gibt sofort einen Startton aus.
Loslassen beendet die Aufnahme, danach erkennt der gewählte Motor den Text.
Der Text wird im fokussierten Feld eingefügt, bei Terminalfenstern mit der passenden Tastenkombination.
Ein einzelner tieferer Ton meldet das fertige Einfügen, bei einem Fehler ertönt der Fehlerton.
Ein Doppeltipp schaltet zwischen Aufnahme und Verarbeitung um; während der Verarbeitung werden weitere Befehle ignoriert.

Die Fehlerausgabe zeigt beim Start `Diktator <Version>`, das Protokoll `Diktator Version <Version>, Stand <Datum>`. Die Version steht nur in `steuern/__init__.py`, Änderungen in `CHANGELOG.md`.
`tools/diktator.desktop.vorlage` ist eine Vorlage mit Pfadplatzhalter;
Autostart und Installation sind noch offen.

## Windows (ab 0.6.0, UNGETESTET)

Die Windows-Fassung ist **ungetestet**: Sie ist für NVDA und reine Tastaturbedienung gebaut,
der Test mit NVDA steht noch aus. Unter Linux wurde sie nur mit Attrappen geprüft; die
echten Windows-Aufrufe (Haken, Zwischenablage, Mikrofon, Töne) laufen erst auf einem echten
Windows (Tests `tests/echt_windows.py` mit Marker `windows_echt`, Ablauf `.github/workflows/diktator-windows-tests.yml`).

Start: `python -m diktat2 starten` oder `diktator.pyw` (Doppelklick, ohne Konsole, für
PyInstaller gedacht). Beenden: `python -m diktat2 aus`, Knopf „Diktator beenden“ im Fenster.
Einstellungen: `python -m diktat2 einstellungen`. Abhängigkeiten: `requirements-windows.txt`.

| Bereich | Windows | Datei |
| --- | --- | --- |
| Pfade | `%APPDATA%\Diktator` (Schlüssel, Einstellungen), `%LOCALAPPDATA%\Diktator` (Protokoll, Laufzeit) | `plattform/pfade.py` |
| Schlüssel | DPAPI (an das Windows-Konto gebunden), Datei `*.dpapi`, zusätzlich icacls | `plattform/dpapi.py` |
| Taste | Low-Level-Tastaturhaken, verschluckt nie eine Taste, ohne Administratorrechte | `taste/quelle_windows.py` |
| Aufnahme | sounddevice (PortAudio), Mikrofonwahl im Reiter System | `kern/aufnahme_windows.py` |
| Töne | winsound, dieselben Töne wie unter Linux (988 Hz und 784 Hz, je 0,2 s), nur Standardgerät | `ton/wiedergabe_windows.py` |
| Einfügen | Win32-Zwischenablage (alle Speicherformate gesichert), Strg+V per SendInput | `einfuegen/windows.py` |
| Terminal | Strg+V in Windows Terminal, cmd, PowerShell; Strg+Umschalt+V in mintty, Alacritty, WezTerm | `steuern/fenster_windows.py` |
| Prozess | ein Prozess mit Fäden, Doppelstart-Schutz per Mutex, Stopp-Anfrage im Laufzeitordner | `steuern/einprozess.py` |
| Cloud | OpenRouter und OpenAI ohne curl und memfd (`http.client`), Schlüssel nur im Kopf der Anfrage | `kern/http_windows.py` |
| Rückfall | lokales Whisper nur mit vorhandenem Modell, sonst hörbarer Klartext | `kern/motor.py` |
| Ansage | NVDA direkt (DLL wird nicht mitgeliefert), sonst SAPI über PowerShell, sonst Tonfolge | `plattform/ansage.py` |
| Autostart | Run-Schlüssel (HKCU), Standard AUS, Schalter im Reiter System | `plattform/autostart.py` |

Bekannte Grenzen: Die Tonausgabe nutzt immer das Standardgerät; eingeschleuste Tasten
(zum Beispiel von Fernwartung) zählen für Strg+Umschalt nicht; ein mitgeliefertes Modell
liegt unter `modelle/<name>` oder `modelle/faster-whisper-<name>` neben dem Programm,
oder unter `DIKTAT2_MODELL_ORDNER`.

### Windows-Paket (ab 0.6.1, UNGETESTET)

Bau: `.github/workflows/diktator-windows-msi.yml` (von Hand oder bei einem Release-Tag).
PyInstaller (onedir, `diktator.spec`) packt `Diktator.exe`, der Ablauf lädt Whisper small in
fester Revision (`kern/paketpruefung.py`), prüft Größe und SHA-256, schreibt
`modelle/PRUEFSUMMEN.txt` und erzeugt mit WiX v4 die MSI (pro Benutzer, ohne Administrator,
ohne Dialoge) und ein ZIP als Rückfall. `tools/windows_bau.py trockenlauf` prüft ohne Windows,
dass alle Dateien und Abhängigkeiten benannt sind. `Diktator.exe --trockenlauf --ausgabe DATEI`
prüft das fertige Paket. Beim Start prüft `kern/paketstart.py` Modell und Prüfsummen und lädt
das Modell; jeder Startschritt hat eine Frist, insgesamt 60 s (`kern/startschritte.py`), bei
Fehlern gibt es eine Klartext-Ansage. Paketgröße geschätzt: rund 0,9 bis 1,2 GB entpackt;
der Ablauf warnt ab 1,5 GB und bricht ab 2 GB ab (Grenze eingebetteter MSI-Archive).


### Linux-Paket (ab 0.6.2, UNGETESTET mit Orca und echter Tastatur)

Bau: `.github/workflows/diktator-linux-paket.yml` (nur von Hand, ubuntu-22.04) oder lokal im
Container (siehe Bericht). PyInstaller (onedir, `diktator-linux.spec`, Listen in
`tools/linux_bau.py`) packt `Diktator`; `linux_bau.py` kopiert oder lädt Whisper small in fester
Revision (Größe und SHA-256), baut mit `dpkg-deb` das `.deb` (Installation nach `/opt/diktator`,
Befehle in `/usr/bin`, Menüeinträge, kein Autostart) und das `.tar.gz` mit `installieren.sh`
(ohne Root, nach `~/.local`). `linux_bau.py trockenlauf` prüft ohne Bau, dass alles benannt ist;
`Diktator --trockenlauf` prüft das fertige Paket (Bibliotheken, Dateien, Modell, Systemprogramme).
Das gepackte Programm startet wie unter Windows als ein Prozess mit Fäden
(`steuern/einprozess.py:linux_starten`) mit Taste (XInput2), Ton (`pw-play`) und Einfügen
(`xclip`, `xdotool`); die Prozesskette des Quelltextbetriebs (`tools/diktator_start.sh`) bleibt
unverändert. Beim Start prüft `kern/linux_pruefung.py` die Systemprogramme und sagt Fehlendes
mit Installationsbefehl an; Ansagen laufen über `plattform/ansage.py:linux_sprechen`.
Einstellungen des gepackten Programms liegen in `~/.config/diktator/einstellungen.json`.
Unterprozesse bekommen die Umgebung ohne die Bibliothekspfade des Starters
(`plattform/linux_umgebung.py`). Starten Quelltext-Kette und Paket zugleich, gäbe es doppelte
Tastenüberwachung: nie beide gleichzeitig laufen lassen.
