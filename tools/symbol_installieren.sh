#!/usr/bin/env bash
# Fehler und Warnungen gehen auf die Standardfehlerausgabe, nie in Benutzerdaten.
set -euo pipefail

zwischen=
aufraeumen() {
    if [[ -n "$zwischen" ]]; then
        rm -f -- "$zwischen"
    fi
}
trap aufraeumen EXIT
trap 'printf "%s\n" "Fehler: Symbol konnte nicht eingerichtet werden." >&2' ERR

fehler() {
    printf 'Fehler: %s\n' "$1" >&2
    exit 1
}

projekt=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
namen=(diktator_aus diktator)
dateinamen=('Diktator aus.desktop' 'Diktator.desktop')
skripte=(diktator_stop.sh diktator_start.sh)
ziel=
ueberschreiben=nein
pruefen=nein

while (( $# )); do
    case "$1" in
        --ziel)
            (( $# >= 2 )) || fehler 'Nach --ziel fehlt der Ordner.'
            [[ -n "$2" ]] || fehler 'Der Zielordner ist leer.'
            ziel=$2
            shift 2
            ;;
        --ueberschreiben) ueberschreiben=ja; shift ;;
        --pruefen) pruefen=ja; shift ;;
        *) fehler "Unbekannte Option: $1" ;;
    esac
done

if [[ -z "$ziel" ]]; then
    # Ohne --ziel: Schreibtisch des Benutzers suchen (deutsch, englisch oder laut xdg-user-dir).
    ziel="${HOME}/Schreibtisch"
    if [[ ! -d "$ziel" ]]; then
        gefunden=
        if command -v xdg-user-dir >/dev/null 2>&1; then
            gefunden=$(xdg-user-dir DESKTOP 2>/dev/null || true)
        fi
        for kandidat in "$gefunden" "${HOME}/Desktop"; do
            if [[ -n "$kandidat" && -d "$kandidat" && "$kandidat" != "$HOME" ]]; then
                ziel=$kandidat
                break
            fi
        done
    fi
fi

for nummer in "${!namen[@]}"; do
    vorlage="$projekt/tools/${namen[$nummer]}.desktop.vorlage"
    symbol="$projekt/tools/${namen[$nummer]}.svg"
    starter="$projekt/tools/${skripte[$nummer]}"
    [[ -f "$vorlage" && -r "$vorlage" ]] || fehler 'Die Vorlage fehlt oder ist nicht lesbar.'
    [[ -f "$symbol" && -r "$symbol" ]] || fehler 'Das SVG fehlt oder ist nicht lesbar.'
    [[ -f "$starter" && -x "$starter" ]] || fehler 'Das Start- oder Stoppskript fehlt oder ist nicht ausführbar.'
done
if [[ "$pruefen" == ja ]]; then
    printf '%s\n' 'Prüfung erfolgreich: beide Vorlagen und SVG lesbar, beide Skripte ausführbar.'
    exit 0
fi

[[ -d "$ziel" ]] || fehler 'Der Zielordner fehlt; bitte vorher anlegen.'
ziel=$(cd -- "$ziel" && pwd -P)
for dateiname in "${dateinamen[@]}"; do
    datei="$ziel/$dateiname"
    if [[ "$ueberschreiben" != ja && ( -e "$datei" || -L "$datei" ) ]]; then
        fehler "$dateiname existiert bereits; nur mit --ueberschreiben ersetzen."
    fi
    [[ ! -d "$datei" ]] || fehler "$dateiname ist ein Ordner."
done

# Desktop-Strings haben eine eigene Escape-Ebene; Exec zusätzlich Argumentquotierung.
desktop_string() {
    local wert=$1
    wert=${wert//\\/\\\\}
    wert=${wert//$'\n'/\\n}
    wert=${wert//$'\r'/\\r}
    wert=${wert//$'\t'/\\t}
    printf '%s' "$wert"
}
for nummer in "${!namen[@]}"; do
vorlage="$projekt/tools/${namen[$nummer]}.desktop.vorlage"
symbol="$projekt/tools/${namen[$nummer]}.svg"
starter="$projekt/tools/${skripte[$nummer]}"
datei="$ziel/${dateinamen[$nummer]}"
exec_pfad=$starter
exec_pfad=${exec_pfad//\\/\\\\}
exec_pfad=${exec_pfad//\"/\\\"}
exec_pfad=${exec_pfad//\$/\\\$}
exec_pfad=${exec_pfad//\`/\\\`}
exec_pfad=${exec_pfad//%/%%}
exec_pfad=$(desktop_string "$exec_pfad")
symbol_pfad=$(desktop_string "$symbol")

zwischen=$(mktemp -- "$ziel/.Diktator.desktop.XXXXXX")
while IFS= read -r zeile || [[ -n "$zeile" ]]; do
    case "$zeile" in
        'Exec="/PFAD/ZUM/PROJEKT/tools/diktator_start.sh" --falls-aus') printf 'Exec="%s" --falls-aus\n' "$exec_pfad" ;;
        'Exec="/PFAD/ZUM/PROJEKT/tools/diktator_stop.sh"') printf 'Exec="%s"\n' "$exec_pfad" ;;
        'Icon=/PFAD/ZUR/SVG') printf 'Icon=%s\n' "$symbol_pfad" ;;
        *) printf '%s\n' "$zeile" ;;
    esac
done < "$vorlage" > "$zwischen"
chmod +x -- "$zwischen"
if [[ "$ueberschreiben" == ja ]]; then
    mv -fT -- "$zwischen" "$datei"
else
    # Der harte Link verhindert auch bei zwei gleichzeitigen Aufrufen ein Überschreiben.
    ln -T -- "$zwischen" "$datei" || fehler "$datei konnte nicht neu angelegt werden."
fi
aufraeumen
zwischen=
if command -v gio >/dev/null 2>&1; then
    if ! gio set "$datei" metadata::trusted true; then
        printf '%s\n' 'Warnung: Vertrauensmarkierung konnte nicht gesetzt werden.' >&2
    fi
fi
printf '%s\n' "$datei"
done
