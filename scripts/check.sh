#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

python3 scripts/kit_lock.py check
python3 scripts/build_site.py
PYTHONPATH=vendor python3 -m ipe_web_kit.geocheck _site --config geo.json
python3 -m unittest discover -s tests
echo GREEN
