#!/bin/sh
set -eu
unset DISPLAY WAYLAND_DISPLAY
export QT_QPA_PLATFORM=offscreen NO_AT_BRIDGE=1 QT_ACCESSIBILITY=0
export PYTHONDONTWRITEBYTECODE=1
projekt=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$projekt"
export TMPDIR="$projekt/.test-temp"
mkdir -p "$TMPDIR"
set -- "${CWB_PYTHON:-python3}" "$projekt/tools/testlauf.py" "$@"
if command -v ionice >/dev/null 2>&1; then
    set -- ionice -c 3 "$@"
fi
if command -v nice >/dev/null 2>&1; then
    set -- nice -n 10 "$@"
fi
# Der Aufrufer bleibt außerhalb des begrenzten Scopes und meldet dessen Abbruch.
if command -v systemd-run >/dev/null 2>&1 &&
        systemd-run --user --scope --quiet true >/dev/null 2>&1; then
    # Die installierte systemd-Fassung muss die optionale Eigenschaft annehmen.
    if systemd-run --user --scope --quiet -p MemoryOOMGroup=yes -- true \
            >/dev/null 2>&1; then
        set -- -p MemoryOOMGroup=yes -- "$@"
    else
        set -- -- "$@"
    fi
    printf '%s\n' 'Speichergrenze: 1500M, kein Swap (systemd).'
    if systemd-run --user --scope --quiet -p MemoryMax=1500M -p MemorySwapMax=0 \
            "$@"; then
        exit 0
    else
        rueckgabe=$?
    fi
else
    printf '%s\n' 'Speichergrenze: 3000000 KiB virtueller Speicher (ulimit).'
    if (
        ulimit -S -v 3000000 || exit 125
        ulimit -H -v 3000000 || exit 125
        exec "$@"
    ); then
        exit 0
    else
        rueckgabe=$?
    fi
fi
case "$rueckgabe" in
    125) printf '%s\n' 'rot 0 Testlauf: Speichergrenze konnte nicht gesetzt werden' ;;
    137) printf '%s\n' 'rot 0 Testlauf: Speichergrenze (SIGKILL)' ;;
    *) printf '%s\n' 'rot 0 Testlauf: abgebrochen oder fehlgeschlagen; Speichergrenze aktiv' ;;
esac
exit "$rueckgabe"
