#!/bin/bash
# Offline-Build-Kit LiDAR-Studio-MK1
# Schritt 3 - auf dem Mac OHNE Internet: baut die Mac-App aus wheels-mac/.
cd "$(dirname "$0")" || exit 1

ende() { echo; read -r -p "Eingabetaste zum Schliessen ..." _; exit "$1"; }
fehler() { echo; echo "FEHLER: $1"; ende 1; }

[ "$(uname)" = "Darwin" ] || fehler "Die Mac-App kann nur auf einem Mac gebaut werden."
[ -f wheels-mac/python_version.txt ] || fehler "wheels-mac fehlt. Zuerst 1_Mac_Pakete_laden.command ausfuehren."

PYVER="$(cat wheels-mac/python_version.txt)"
command -v "python$PYVER" >/dev/null 2>&1 && PYTHON="python$PYVER" || PYTHON="python3"
[ "$("$PYTHON" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)" = "$PYVER" ] \
  || fehler "Python $PYVER wird gebraucht (dafuer wurden die Pakete geladen)."

echo "== Build-Umgebung =="
rm -rf venv-mac
"$PYTHON" -m venv venv-mac || fehler "venv konnte nicht angelegt werden."
venv-mac/bin/python -m pip install --no-index --find-links wheels-mac -r ../requirements.txt -r ../requirements-build.txt \
  || fehler "Installation fehlgeschlagen. Schritt 1 wiederholen."

echo "== Tests =="
(cd .. && offline-kit/venv-mac/bin/python -m unittest discover -s tests) || fehler "Tests fehlgeschlagen."

echo "== Mac-App bauen =="
venv-mac/bin/python ../tools/build.py || fehler "Build fehlgeschlagen."

echo "== Selbsttest der App =="
../dist/LiDAR-Studio-MK1.app/Contents/MacOS/LiDAR-Studio-MK1 --selbsttest || fehler "Selbsttest fehlgeschlagen."

echo
echo "FERTIG. Ergebnis im Ordner dist/ des Projekts."
ende 0
