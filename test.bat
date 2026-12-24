@echo off
rem Jalankan semua tes. Tidak menyentuh akun atau MT5.
cd /d "%~dp0"
.venv\Scripts\python -m pip install --quiet -e ".[research,dev]" || exit /b 1
.venv\Scripts\python -m ruff check sal tests research || exit /b 1
.venv\Scripts\python -X utf8 -m pytest || exit /b 1
if not "%~1"=="nopause" pause
