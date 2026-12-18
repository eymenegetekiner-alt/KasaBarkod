@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo KasaBarkod hazirlaniyor (ilk seferde kutuphaneler indirilir)...
python -m pip install -q -r requirements.txt
if errorlevel 1 (
  echo.
  echo Python bulunamadi ya da kurulum basarisiz. python.org adresinden Python kurun.
  pause
  exit /b
)
start "" pythonw kasabarkod.py
