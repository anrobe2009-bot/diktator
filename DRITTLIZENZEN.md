# Drittlizenzen

Der Diktator selbst steht unter GPLv3 (`LICENSE`). Er benutzt die folgenden Bausteine.
Aufgeführt ist nur, was aus den Metadaten der installierten Pakete oder der Modellseite
belegt ist; Unklares ist als „zu prüfen“ markiert.

| Baustein | Version | Lizenz | Anmerkung |
|---|---|---|---|
| Qt for Python (PySide6-Essentials, shiboken6) | 6.11.1 | LGPL-3.0, GPL-2.0 oder GPL-3.0 (Wahl) | Fenster der Einstellungen. Im Paket als ladbare Bibliotheken (DLL); Qt-Quelltext und Lizenztexte gibt es bei qt.io und im PyPI-Paket. |
| sounddevice | 0.5.5 | MIT | Aufnahme unter Windows |
| PortAudio | im sounddevice-Windows-Paket | MIT-artige Lizenz von PortAudio | Das Windows-Paket von sounddevice bringt die PortAudio-Bibliothek mit (laut Projekt, im Bau zu prüfen). |
| faster-whisper | 1.2.1 | MIT | Spracherkennung |
| CTranslate2 | 4.8.0 (lokal geprüft) | MIT | Rechenkern von faster-whisper |
| onnxruntime | 1.27.0 (lokal geprüft) | MIT | Sprachpausenerkennung von faster-whisper |
| PyAV (av) | 18.0.0 (lokal geprüft) | BSD-3-Clause | Die Pakete bringen FFmpeg-Bibliotheken mit; deren Lizenz (LGPL oder GPL je nach Bauart) ist **zu prüfen**, bevor ein Release veröffentlicht wird. |
| tokenizers | 0.23.1 (lokal geprüft) | Apache-2.0 | |
| huggingface_hub | 1.21.0 (lokal geprüft) | Apache-2.0 | nur beim Bau, zum Laden des Modells |
| NumPy | 2.5.0 | BSD-3-Clause und weitere (siehe Paket) | |
| PyInstaller | 6.11.1 | GPL-2.0 mit Ausnahme für gepackte Programme | nur beim Bau |
| WiX Toolset | siehe Workflow | MS-RL / OSMF-Bedingungen | nur beim Bau der MSI |
| python-xlib | 0.33 | LGPL-2.1 | nur Linux; Lizenz laut Paketmetadaten **zu prüfen** |

## Spracherkennungsmodell

Systran/faster-whisper-small (Revision `536b0662742c02347bc0e980a01041f333bce120`), eine
CTranslate2-Umsetzung von OpenAI Whisper small. Lizenz: **MIT** (Modellseite
https://huggingface.co/Systran/faster-whisper-small; das ursprüngliche Whisper von OpenAI steht ebenfalls unter MIT).
Das Paket liefert die Dateien `config.json`, `model.bin`, `tokenizer.json` und `vocabulary.txt`
mit Größe und SHA-256 in `modelle/PRUEFSUMMEN.txt`.

## Nicht mitgeliefert

- NVDA-Controller-Client (`nvdaControllerClient64.dll`): wird **nicht** mitgeliefert, weil
  die Lizenz der Datei nicht geprüft ist. Der Diktator nutzt sie, wenn sie vorhanden ist
  (`DIKTAT2_NVDA_DLL` oder neben dem Programm), sonst die Windows-Sprachausgabe (SAPI).
