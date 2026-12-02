#!/usr/bin/env sh
# Start het overzichtsportaal voor de beheerder (Mac/Linux). Stoppen: Ctrl + C.
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
    echo ".venv ontbreekt. Zie README, stap 14b."
    exit 1
fi
exec .venv/bin/python -m kenteken.overzicht "$@"
