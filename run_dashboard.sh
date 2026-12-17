#!/usr/bin/env bash
# Activate the project virtualenv and launch the FinAgent Streamlit dashboard.
# Usage: ./run_dashboard.sh
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -f .venv/bin/activate ]; then
  echo "Missing .venv. Create it first: python3.12 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt" >&2
  exit 1
fi

source .venv/bin/activate
PYTHONPATH=. exec streamlit run finagent/dashboard/app.py "$@"
