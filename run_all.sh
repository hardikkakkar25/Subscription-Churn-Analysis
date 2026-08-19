#!/usr/bin/env bash
# Regenerates the entire pipeline from scratch: synthetic data -> SQLite DB
# (with cleaning) -> charts. Safe to re-run any time; the data is
# deterministic (fixed random seed), so results never change between runs.
set -euo pipefail
cd "$(dirname "$0")"

python3 scripts/generate_data.py
python3 scripts/build_database.py
python3 analysis/visualize.py
