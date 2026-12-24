@echo off
rem Jalankan bot dan hidupkan lagi kalau mati sendiri.  start.bat         = akun demo
rem                                                     start.bat live    = akun uang asli
cd /d "%~dp0"
set "PROFIL=%~1"
if "%PROFIL%"=="" set "PROFIL=demo"
title sal-trading %PROFIL%
:ulang
.venv\Scripts\python -X utf8 -m sal.cli run --profile %PROFIL%
set "KODE=%errorlevel%"
rem 0 = dihentikan dengan sengaja, 2 = pengaturan salah, 3 = bot sudah jalan
if "%KODE%"=="0" goto selesai
if "%KODE%"=="2" goto selesai
if "%KODE%"=="3" goto selesai
echo Bot berhenti (kode %KODE%). Dijalankan lagi 10 detik lagi, tutup jendela ini untuk membatalkan.
timeout /t 10 /nobreak >nul
goto ulang
:selesai
pause
exit /b %KODE%
