# Diktator

Sprache zu Text für den ganzen Rechner: **Strg und Umschalt halten und sprechen**, loslassen,
der erkannte Text steht dort, wo der Cursor ist. Gebaut für blinde Nutzerinnen und Nutzer:
jede Meldung, jeder Fehler und jeder Zustand wird angesagt, es gibt kein stilles Warten.

> **UNGETESTET unter Windows.**
> Für NVDA und reine Tastaturbedienung gebaut, Test mit NVDA steht noch aus, Rückmeldungen willkommen.
> Sobald die Gemeinschaft es getestet hat, fällt dieser Vermerk.
> Unter Linux (Orca) ist der Diktator seit Längerem im Einsatz.

Lizenz: GNU General Public License Version 3 (siehe `LICENSE`). Bibliotheken und das
Spracherkennungsmodell: siehe `DRITTLIZENZEN.md`.

## Installation unter Windows (10 und 11, 64 Bit)

Das Paket bringt das Spracherkennungsmodell Whisper small mit. Es lädt beim ersten Start
nichts nach und läuft ohne Internet und ohne Schlüssel lokal.

1. Von der Seite „Releases“ die Datei `Diktator-Windows-<Version>.msi` und die Datei
   `Diktator-Windows-<Version>.msi.sha256` laden.
2. Prüfsumme vergleichen (PowerShell): `Get-FileHash .\Diktator-Windows-<Version>.msi`
   muss den Wert aus der `.sha256`-Datei zeigen.
3. Doppelklick auf die MSI. Die Installation gilt nur für den eigenen Benutzer, braucht keine
   Administratorrechte und fragt nichts ab. Am Ende sagt das Programm an, wie man startet.
   Still und ohne jede Oberfläche: `msiexec /i Diktator-Windows-<Version>.msi /qn`.
   Mit Desktopsymbolen: `msiexec /i … ADDLOCAL=Programm,Desktopsymbole`.
4. Startet die MSI nicht, hilft der Rückfall: `Diktator-Windows-<Version>.zip` entpacken und
   `Diktator.exe` aus dem Ordner starten.

Starten: Startmenü, „Diktator“ wählen (oder `Diktator.exe` ohne Argument). Zu hören ist
„Diktator ist bereit, mit Strg und Umschalt halten und sprechen.“ Der Start dauert höchstens 60 Sekunden;
dauert etwas länger oder geht etwas schief, sagt der Diktator es an.
Beenden: Startmenü „Diktator aus“. Einstellungen: Startmenü „Diktator Einstellungen“.
Der Diktator startet **nicht** von selbst; Autostart lässt sich im Reiter „System“ der Einstellungen einschalten.
Deinstallieren: Einstellungen, Apps, „Diktator“ entfernen, oder `msiexec /x … /qn`.
Schlüssel, Einstellungen und Protokolle bleiben bewusst unter `%APPDATA%\Diktator` und
`%LOCALAPPDATA%\Diktator` liegen und können von Hand gelöscht werden.

## Installation unter Linux

Benötigt Python 3.12, die Programme `xclip`, `xdotool` und `pw-play` (PipeWire) sowie die
Python-Pakete aus `diktat2/requirements.txt`:

    python3 -m venv .venv && . .venv/bin/activate
    pip install -r diktat2/requirements.txt
    tools/diktator_start.sh

Fehlt etwas, sagt `tools/diktator_start.sh` es in Klartext an und nennt, was zu installieren ist.
Symbole für den Schreibtisch: `tools/symbol_installieren.sh` (ohne feste Pfade).

## Bedienung nur mit der Tastatur

- **Diktieren:** Strg und Umschalt halten (Startton), sprechen, loslassen (Endton). Der Text
  wird eingefügt. In Terminals wird passend eingefügt.
- **Einstellungen:** Startmenü „Diktator Einstellungen“. Reiter mit Pfeiltasten oder Strg+Tab,
  Tab geht durch die Elemente, F1 liest die Hilfe vor, Esc schließt (mit Rückfrage bei
  ungespeicherten Änderungen). Meldungen stehen im Feld „Status“.
- **Beenden:** „Diktator aus“ im Startmenü oder der Knopf „Diktator beenden“ (Alt+K).

## Wo Fehler hörbar sind

Fehler werden über NVDA (falls die NVDA-Steuerbibliothek vorhanden ist), sonst über die
Windows-Sprachausgabe (SAPI), sonst als Tonfolge ausgegeben. Beispiele: „Das
Spracherkennungsmodell fehlt. Bitte Diktator neu installieren.“, „Die Tastenüberwachung startet nicht.“
Das Protokoll liegt unter `%LOCALAPPDATA%\Diktator\diktat2.log` (Linux: `~/.local/share/diktat2/diktat2.log`);
erkannter Text steht nie darin.

## Schlüssel eintragen (optional, für Online-Erkennung)

Ohne Schlüssel erkennt der Diktator lokal mit Whisper small. Für genauere Online-Erkennung
Einstellungen öffnen, Reiter „Schlüssel“, den Schlüssel von OpenRouter oder OpenAI eintragen
(Feld „Schlüssel eintragen“), dann „Schlüssel prüfen und ablegen“. Unter Windows wird er mit
dem Windows-Konto verschlüsselt (DPAPI) abgelegt, unter Linux in einer privaten Datei.
Schlüssel gehören nie in dieses Repository.

## Rückmeldung an die Community

Bitte melden, was mit NVDA, JAWS oder der Windows-Sprachausgabe geklappt hat und was nicht:
als Issue in diesem Repository (Version aus dem Fenstertitel, Windows-Version, Screenreader,
was zu hören war). Die Prüfliste steht in `diktat2/PRUEFLISTE_NVDA_ORCA.md`. Das Protokoll
bitte nur schicken, wenn es durchgesehen wurde.

## Selbst bauen

`diktat2/tools/windows_bau.py trockenlauf` prüft die Bauvorgaben. Der Ablauf
`.github/workflows/diktator-windows-msi.yml` baut Paket, MSI und ZIP und prüft sie.
Entwicklerhinweise: `diktat2/README.md`, `diktat2/CLAUDE.md`.
