#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONUTF8=1
# Several integration checks use Python assertions. Fail closed under -O.
python3 -c 'import sys; sys.exit("CI requires enabled assertions") if not __debug__ else None'
for source in web/*.js scripts/*.cjs; do node --check "$source"; done
node scripts/check_web.cjs
python3 -m compileall -q server scripts
python3 scripts/verify_bundle.py
python3 -m unittest discover -s scripts -p 'test_*.py' -v
python3 scripts/smoke_oneclick.py
python3 scripts/verify_runtime.py
python3 scripts/check_catalog.py
