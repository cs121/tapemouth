#!/usr/bin/env bash
# Builds the Linux package: dist/Tapemouth-linux-x86_64.tar.gz. It runs on systems at least as new as this one.
set -euo pipefail
cd "$(dirname "$0")"
python=${AETHERFORGE_PYTHON:-.venv/bin/python}
"$python" native/build.py
"$python" packaging_hooks/licenses.py build/licenses
[ -f default-sounds/CREDITS.txt ] || "$python" packaging_hooks/default_sounds.py
"$python" -m PyInstaller --noconfirm --onedir --name Tapemouth --collect-submodules uvicorn \
    --add-data "gui/assets/tapemouth.png:gui/assets" --add-data "gui/assets/tapemouth.ico:gui/assets" --add-data "gui/assets/help:gui/assets/help" \
    --add-binary "build/engine/aether-engine_artefacts/Release/aether-engine:native" \
    --add-data "build/engine/VST3:VST3" \
    --add-data "default-sounds:default-sounds" \
    --add-data "LICENSE:." --add-data "THIRD_PARTY.md:." --add-data "build/licenses:licenses" \
    --collect-all _soundfile_data --additional-hooks-dir packaging_hooks main.py
tar -C dist -czf "dist/Tapemouth-linux-$(uname -m).tar.gz" Tapemouth
