#!/bin/sh
# Installiert Diktator ohne Administratorrechte in den eigenen Benutzerordner (~/.local).
#   ./installieren.sh              installieren
#   ./installieren.sh --entfernen  wieder entfernen (Einstellungen und Schlüssel bleiben)
# Benötigt zur Laufzeit: xclip, xdotool und pw-play oder paplay (siehe README.md).
set -eu

fehler() {
    echo "Fehler: $1" >&2
    if command -v spd-say >/dev/null 2>&1; then
        spd-say -- "Installation fehlgeschlagen. $1"
    fi
    exit 1
}

quelle=$(cd "$(dirname "$0")" && pwd -P)
daten=${XDG_DATA_HOME:-$HOME/.local/share}
ziel="$daten/diktator"
bin="$HOME/.local/bin"
menue="$daten/applications"
symbole="$daten/icons/hicolor/scalable/apps"

if [ "${1:-}" = "--entfernen" ]; then
    rm -rf -- "$ziel"
    rm -f -- "$bin/diktator" "$bin/diktator-aus" "$bin/diktator-einstellungen"
    rm -f -- "$menue/diktator.desktop" "$menue/diktator-aus.desktop" \
        "$menue/diktator-einstellungen.desktop"
    rm -f -- "$symbole/diktator.svg" "$symbole/diktator-aus.svg"
    echo "Diktator ist entfernt. Einstellungen und Schlüssel in ~/.config/diktator bleiben liegen."
    exit 0
fi

[ -x "$quelle/Diktator/Diktator" ] || fehler "Das Programm Diktator/Diktator fehlt neben diesem Skript."
[ -f "$quelle/Diktator/modelle/PRUEFSUMMEN.txt" ] || fehler "Das Spracherkennungsmodell fehlt im Paket."
[ -n "$HOME" ] || fehler "HOME ist nicht gesetzt."

mkdir -p "$daten" "$bin" "$menue" "$symbole"
rm -rf -- "$ziel.neu"
cp -a "$quelle/Diktator" "$ziel.neu" || fehler "Kopieren nach $ziel ist gescheitert, vermutlich ist die Platte voll."
rm -rf -- "$ziel"
mv -- "$ziel.neu" "$ziel"

for befehl in "diktator:starten" "diktator-aus:aus" "diktator-einstellungen:einstellungen"; do
    name=${befehl%%:*}
    art=${befehl##*:}
    cat > "$bin/$name" <<SKRIPT
#!/bin/sh
ziel="$ziel"
if [ ! -x "\$ziel/Diktator" ]; then
    echo "Diktator ist nicht vollständig installiert." >&2
    exit 1
fi
case "\${1:-}" in
    --version | --trockenlauf) exec "\$ziel/Diktator" "\$@" ;;
esac
exec "\$ziel/Diktator" $art "\$@"
SKRIPT
    chmod 755 "$bin/$name"
done

for name in diktator diktator-aus diktator-einstellungen; do
    sed -e "s|^Exec=.*|Exec=$bin/$name|" \
        -e "s|^Icon=\\(diktator[a-z-]*\\)$|Icon=$symbole/\\1.svg|" \
        "$quelle/anwendungen/$name.desktop" > "$menue/$name.desktop"
done
cp -- "$quelle/anwendungen/diktator.svg" "$quelle/anwendungen/diktator-aus.svg" "$symbole/"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$menue" >/dev/null 2>&1 || true
fi
echo "Diktator ist installiert in $ziel."
echo "Starten: Anwendungsmenü, Diktator, oder im Terminal: $bin/diktator"
case ":$PATH:" in
    *":$bin:"*) ;;
    *) echo "Hinweis: $bin steht nicht im Suchpfad. Nach der nächsten Anmeldung gilt er meist." ;;
esac
