#!/usr/bin/env bash
# Weiche: leitet an diktat2/tools/tests_still.sh samt harter Speichergrenze weiter.
# Modulnamen wie test_ton.py oder diktat2/tests/test_ton.py werden zu tests.test_ton.
set -eu
args=()
for a in "$@"; do
    case "$a" in
        *.py) a="${a##*/}"; a="tests.${a%.py}" ;;
    esac
    args+=("$a")
done
# CWB liest den Testbeleg aus $XDG_DATA_HOME/CWB/testlauf.log.
export DIKTAT2_TEST_LOG_DATEI="${DIKTAT2_TEST_LOG_DATEI:-${XDG_DATA_HOME:-$HOME/.local/share}/CWB/testlauf.log}"
mkdir -p "$(dirname "$DIKTAT2_TEST_LOG_DATEI")"
cd "$(dirname "$0")/../diktat2"
exec ./tools/tests_still.sh ${args[@]+"${args[@]}"}
