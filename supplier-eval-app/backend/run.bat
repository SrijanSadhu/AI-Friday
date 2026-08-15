@echo off
cd /d "%~dp0"

if not exist ".venv" (
  echo Creating virtual environment...
  python -m venv .venv
)

call .venv\Scripts\activate.bat
pip install -q -r requirements.txt

if not exist "data\supplier_eval.db" (
  echo Seeding database from data\procurement_kpi.csv...
  python -m app.seed
)

echo Starting server at http://localhost:8000
uvicorn app.main:app --reload --port 8000
