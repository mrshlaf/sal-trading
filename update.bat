@echo off
rem Ambil versi terbaru dari GitHub. Hentikan bot dulu sebelum menjalankan ini.
cd /d "%~dp0"
rem Semua di dalam satu blok, karena file ini sendiri bisa ikut berubah saat git pull.
(
  git pull --ff-only && .venv\Scripts\python -m pip install --quiet -e . && call test.bat nopause && (
    echo.
    echo Sudah versi terbaru dan semua tes lolos. Jalankan lagi start.bat.
    pause
    exit /b 0
  )
  echo.
  echo Pembaruan gagal, lihat pesan di atas. Jangan jalankan bot sebelum ini beres.
  pause
  exit /b 1
)
