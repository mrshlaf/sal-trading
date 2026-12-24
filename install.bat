@echo off
rem Pasang bot di Windows. Aman dijalankan berulang kali.
cd /d "%~dp0"
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>nul
if errorlevel 1 (
  echo Python 3.11 atau lebih baru belum terpasang. Unduh dari https://www.python.org/downloads/
  pause
  exit /b 1
)
if not exist .venv %PY% -m venv .venv || goto gagal
.venv\Scripts\python -m pip install --quiet --upgrade pip || goto gagal
.venv\Scripts\python -m pip install --quiet -e . || goto gagal
if not exist .env.demo copy .env.example .env.demo >nul
echo.
echo Terpasang. Langkah berikutnya:
echo   1. Buka MT5, login ke akun DEMO, nyalakan tombol Algo Trading
echo   2. Hubungkan Telegram:  .venv\Scripts\sal telegram
echo   3. Periksa semuanya:    .venv\Scripts\sal check
echo   4. Jalankan bot:        start.bat
pause
exit /b 0
:gagal
echo Pemasangan gagal, lihat pesan di atas.
pause
exit /b 1
