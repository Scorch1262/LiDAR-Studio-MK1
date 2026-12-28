#!/bin/bash
# Offline-Build-Kit LiDAR-Studio-MK1
# Schritt 1 - auf dem Mac MIT Internet. Laedt alles fuer beide Builds:
#   wheels/      Pakete fuer die Windows-exe (Python 3.12, 64 Bit)
#   installer/   Python-Installer fuer Windows
#   wheels-mac/  Pakete fuer die Mac-App (passend zum Python dieses Macs)
cd "$(dirname "$0")" || exit 1

PYVER="3.12.10"
PYFILE="python-${PYVER}-amd64.exe"
PYURL="https://www.python.org/ftp/python/${PYVER}/${PYFILE}"

ende() { echo; read -r -p "Eingabetaste zum Schliessen ..." _; exit "$1"; }
fehler() { echo; echo "FEHLER: $1"; ende 1; }

PYTHON=""
for cand in python3.12 python3.13 python3.11 python3.10 python3.14 python3; do
  if command -v "$cand" >/dev/null 2>&1 &&
     "$cand" -c 'import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,14) else 1)' 2>/dev/null; then
    PYTHON="$cand"
    break
  fi
done
[ -n "$PYTHON" ] || fehler "Python 3.10 bis 3.14 nicht gefunden. Bitte von python.org installieren."
echo "Verwende $($PYTHON --version)"

rm -rf wheels wheels-mac
mkdir -p wheels wheels-mac installer

echo "== Windows-Pakete =="
# pefile und pywin32-ctypes braucht PyInstaller unter Windows. Beim Laden fuer
# eine fremde Plattform werden sie nicht erkannt, daher ausdruecklich.
"$PYTHON" -m pip download --only-binary=:all: --platform win_amd64 --python-version 3.12 \
  --implementation cp --abi cp312 \
  -r ../requirements.txt -r ../requirements-build.txt pefile pywin32-ctypes setuptools -d wheels \
  || fehler "Download der Windows-Pakete fehlgeschlagen."
(cd wheels && shasum -a 256 -- *.whl > SHA256SUMS.txt) || fehler "Pruefsummen fehlgeschlagen."

echo "== Mac-Pakete =="
"$PYTHON" -m pip download --only-binary=:all: -r ../requirements.txt -r ../requirements-build.txt setuptools -d wheels-mac \
  || fehler "Download der Mac-Pakete fehlgeschlagen."
"$PYTHON" -c 'import sys; print("%d.%d" % sys.version_info[:2])' > wheels-mac/python_version.txt

echo "== Python-Installer fuer Windows =="
if [ -f "installer/$PYFILE" ]; then
  echo "Bereits vorhanden."
else
  if curl -fL -o "installer/$PYFILE.teil" "$PYURL"; then
    mv "installer/$PYFILE.teil" "installer/$PYFILE"
  else
    rm -f "installer/$PYFILE.teil"
    echo "WARNUNG: Installer nicht geladen. Bitte Python 3.12 (64 Bit) selbst nach offline-kit/installer legen."
  fi
fi

echo
echo "Fertig."
echo "Windows-exe: ganzen Projektordner auf den Win10-PC kopieren, dort 2_Win10_exe_bauen.cmd starten."
echo "Mac-App:     3_Mac_App_bauen.command starten (geht ohne Internet)."
ende 0
