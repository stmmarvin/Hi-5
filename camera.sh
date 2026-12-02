#!/usr/bin/env sh
# Start de kentekencamera met de juiste Python (.venv) op Mac/Linux.
# Gebruik:  ./camera.sh   |   ./camera.sh --lijst   |   ./camera.sh --camera 2
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
    echo ".venv ontbreekt. Zie README, stap 14b."
    exit 1
fi
exec .venv/bin/python -m kenteken.camera "$@"
