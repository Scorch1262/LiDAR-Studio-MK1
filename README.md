# LiDAR-Studio-MK1 (v1.1.0)

Lokales Programm für Windows und macOS, das die Daten eines 2D-LiDAR (z. B. **RPLIDAR A1M8**) anzeigt,
einen Raum erfasst und bewegte Objekte erkennt. Keine Web-App, keine Cloud.

![Bewegte Objekte](docs/images/3-objekte.png)

Alle Bilder stammen aus der eingebauten Simulation.

## Funktionen
- Live-Punktwolke mit Entfernungsringen, Zoomen, Verschieben, Messen
- **Raum erfassen** (Sensor steht): Wände mit Längen, Maße und Fläche
- **Bewegte Objekte**: markiert mit Kreis, Spur, Richtung und Geschwindigkeit; benennen und hervorheben
- **Kartieren** (Sensor wird bewegt): mehrere Ecken eines Raums zu einer Karte zusammensetzen
- Ereignisprotokoll (erschienen, bewegt sich, steht still, verschwunden) mit CSV-Export
- Raum speichern und laden, Export als SVG (1:100), DXF, CSV und PNG
- Aufzeichnen und Wiedergeben (`.lidar`), Demo-Modus ohne Hardware

| Live | Raum erfasst | Kartierung |
|---|---|---|
| ![Live](docs/images/1-live.png) | ![Raum](docs/images/2-raum.png) | ![Kartierung](docs/images/4-kartierung.png) |

## Bauen über GitHub Actions
1. Inhalt dieses Ordners (auch den versteckten Ordner `.github`) in ein Repository legen und pushen.
2. Unter **Actions** den Lauf abwarten; EXE und Mac-App liegen unter **Artifacts**.
3. Für ein Release einen Tag setzen: `git tag v1.1.0 && git push --tags`.

## Bauen ohne Internet (Offline-Kit)
Im Ordner [`offline-kit/`](offline-kit/LIESMICH.md): Der Mac lädt einmal alle Pakete, danach entstehen
die exe auf einem Windows-10-PC und die Mac-App auf dem Mac ohne Internet.

## Sensor anschließen
- **Windows:** Treiber „CP210x USB to UART“ von Silicon Labs installieren, falls kein COM-Port erscheint.
- **Mac:** Der Anschluss heißt meist `/dev/cu.usbserial-…` oder `/dev/cu.SLAB_USBtoUART`.
- Baudrate beim A1M8: **115200**.
- Die Mac-App ist nicht notarisiert: beim ersten Start Rechtsklick → **Öffnen**, bei neueren macOS-Versionen
  unter *Systemeinstellungen → Datenschutz & Sicherheit → Dennoch öffnen*. Gebaut wird für Apple Silicon.

## Bedienung
1. Anschluss wählen (oder „Demo“) und **Verbinden**.
2. Sensor fest und waagerecht aufstellen, **Raum erfassen** klicken und den Messbereich für ca. 6 Sekunden verlassen.
3. Danach werden Personen und neue Gegenstände automatisch erkannt. Ein Klick wählt ein Objekt,
   **Benennen** und **Markieren** heben es hervor.
4. Alternativ **Kartieren**: Sensor langsam, waagerecht und in gleicher Höhe bewegen, dann beenden.
   Dabei wird der Sensor getrennt: Karte vor dem nächsten Verbinden speichern oder exportieren.

## Grenzen
- Der A1M8 misst nur in **einer Ebene**. Was darüber oder darunter liegt, ist unsichtbar.
  Es entsteht ein Grundriss, kein 3D-Modell. Aufstellhöhe ca. 30–100 cm.
- Objekte sind Punktgruppen: Ob es eine Person ist, erkennt das Programm nicht. Nach längerer Verdeckung
  bekommt ein Objekt eine neue Nummer; zwei dicht beieinander stehende Personen zählen als ein Objekt.
- Näher als etwa 8 cm vor einer Wand (bei großem Abstand 3 %) wird nichts erkannt.
- Kartieren ist ein einfacher Scan-Abgleich ohne Schleifenschluss: in langen, gleichförmigen Fluren
  oder bei schnellen Drehungen verrutscht die Karte.
- Gelesen wird im Standard-Scan (beim A1 etwa 1° Auflösung), nicht im Express-Modus.
- Glas, Spiegel und sehr dunkle Flächen liefern keine oder falsche Werte.

## Aus dem Quelltext starten
```
pip install -r requirements.txt
python run_lidar_studio.py
python -m unittest discover -s tests
```
