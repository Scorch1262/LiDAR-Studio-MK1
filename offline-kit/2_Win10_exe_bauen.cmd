@echo off
REM Offline-Build-Kit LiDAR-Studio-MK1
REM Schritt 2 - auf dem Windows-10-PC OHNE Internet: baut die exe aus wheels\.
setlocal
cd /d "%~dp0"

if not exist "wheels\SHA256SUMS.txt" goto :nowheels

set "PY=py -3.12"
%PY% -c "import sys" >nul 2>nul
if errorlevel 1 set "PY=python"
%PY% -c "import sys,struct; sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)" >nul 2>nul
if errorlevel 1 goto :nopy

echo == Pruefe Pakete (SHA256) ==
%PY% -c "import hashlib,pathlib,sys; d=pathlib.Path('wheels'); bad=[n for h,n in (l.split(None,1) for l in (d/'SHA256SUMS.txt').read_text().splitlines() if l.strip()) for n in [n.strip().lstrip('*')] if not (d/n).is_file() or hashlib.sha256((d/n).read_bytes()).hexdigest()!=h]; print('Defekt oder fehlt:',bad) if bad else print('Alle Pakete in Ordnung'); sys.exit(1 if bad else 0)"
if errorlevel 1 goto :err

echo == Build-Umgebung ==
if exist "venv" rmdir /s /q "venv"
%PY% -m venv venv || goto :err
venv\Scripts\python.exe -m pip install --no-index --find-links wheels -r ..\requirements.txt -r ..\requirements-build.txt || goto :err

echo == Tests ==
pushd ..
offline-kit\venv\Scripts\python.exe -m unittest discover -s tests
if errorlevel 1 (popd & goto :err)
popd

echo == Baue exe ==
venv\Scripts\python.exe ..\tools\build.py || goto :err
if not exist "..\dist\LiDAR-Studio-MK1.exe" goto :err

echo == Selbsttest der exe ==
start "" /wait "..\dist\LiDAR-Studio-MK1.exe" --selbsttest
if errorlevel 1 goto :err

echo.
echo FERTIG: dist\LiDAR-Studio-MK1.exe im Projektordner
pause
exit /b 0

:nopy
echo Python 3.12 (64 Bit) wurde nicht gefunden.
echo Bitte offline-kit\installer\python-3.12.10-amd64.exe ausfuehren
echo (Haken "Add python.exe to PATH" setzen) und dieses Skript neu starten.
pause
exit /b 1

:nowheels
echo Ordner offline-kit\wheels fehlt. Zuerst auf dem Mac 1_Mac_Pakete_laden.command ausfuehren.
pause
exit /b 1

:err
echo.
echo Build fehlgeschlagen - siehe Meldungen oben.
pause
exit /b 1
