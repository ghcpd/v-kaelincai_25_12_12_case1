#!/usr/bin/env bash
set -euo pipefail
python -m venv .venv || true
. .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
mkdir -p results logs
echo "Setup complete. Use ./run_tests.sh to execute integration tests." 
