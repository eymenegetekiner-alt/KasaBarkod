@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=python"
set "PYW=pythonw"
py -3.12 -c "" >nul 2>&1
if not errorlevel 1 (
  set "PY=py -3.12"
  set "PYW=pyw -3.12"
)
echo KasaBarkod hazirlaniyor (ilk seferde kutuphaneler indirilir, biraz surebilir)...
%PY% -m pip install -q -r requirements.txt
if errorlevel 1 (
  echo.
  echo Kurulum basarisiz. Bu pencerenin fotografini Claude a gonderin.
  pause
  exit /b
)
start "" %PYW% kasabarkod.py
