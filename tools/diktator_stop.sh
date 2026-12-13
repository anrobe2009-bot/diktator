#!/bin/sh
# Gemeinsamer Ablauf einschließlich Fehler-Logging im Modul logging des Starters.
projekt=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd) || exit 1
exec python3 "$projekt/tools/diktator_start.sh" --stopp "$@"
