# Offline-Build-Kit – LiDAR-Studio MK1

Einmal auf dem Mac mit Internet laden, danach beide Programme ohne Internet bauen.

| Schritt | Wo | Skript | Ergebnis |
|---|---|---|---|
| 1 | Mac, mit Internet | `1_Mac_Pakete_laden.command` | `wheels/`, `wheels-mac/`, `installer/` |
| 2 | Windows 10, offline | `2_Win10_exe_bauen.cmd` | `dist/LiDAR-Studio-MK1.exe` |
| 3 | Mac, offline | `3_Mac_App_bauen.command` | `dist/LiDAR-Studio-MK1.app` und ZIP |

## Windows-exe

1. Auf dem Mac Schritt 1 ausführen.
2. Den **ganzen Projektordner** auf den Windows-10-PC kopieren.
3. Falls Python 3.12 (64 Bit) fehlt: `installer\python-3.12.10-amd64.exe` installieren
   (Haken „Add python.exe to PATH“).
4. Schritt 2 starten.

## Mac-App

Auf demselben Mac Schritt 3 starten. Die App passt zum Prozessor dieses Macs
(Apple-Chip: `arm64`, Intel: `x86_64`).
Voraussetzung ist macOS 14 oder neuer. Für Schritt 1 und 3 ist Python 3.10 bis 3.14 nötig.

## Falls sich ein .command-Skript nicht öffnen lässt

Im Terminal in den Ordner `offline-kit` wechseln und so starten:

    bash 1_Mac_Pakete_laden.command
    bash 3_Mac_App_bauen.command

Nach einer Änderung an `requirements.txt` Schritt 1 wiederholen.

Die fertigen Programme brauchen kein Internet. Für den Sensor unter Windows kann der CP210x-Treiber
von Silicon Labs nötig sein; er ist **nicht** im Kit enthalten und sollte vorher mit heruntergeladen werden.
