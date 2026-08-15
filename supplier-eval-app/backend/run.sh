#!/usr/bin/env bash
# Sets up a venv (first run only), installs deps, seeds the DB, and starts the server.
set -e
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  echo "Creating virtual environment..."
  python3 -m venv .venv
fi

source .venv/bin/activate
pip install -q -r requirements.txt

if [ ! -f "data/supplier_eval.db" ]; then
  echo "Seeding database from data/procurement_kpi.csv..."
  python -m app.seed
fi

echo "Starting server at http://localhost:8000"
uvicorn app.main:app --reload --port 8000
