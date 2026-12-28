"""Datenquellen: echter RPLIDAR, Simulation, Aufzeichnung. Jede läuft in einem eigenen Thread."""
from __future__ import annotations

import json
import queue
import threading
import time

import numpy as np

from . import protocol as p
from .scan import Scan, make_scan
from .sim import Simulator

BAUDRATES = [("115200 – A1, A2M8", 115200), ("256000 – A2M12, A3, S1", 256000), ("460800 – C1", 460800)]


class Source:
    """Basis: legt Scans in self.scans ab; Meldungen in self.messages."""

    def __init__(self):
        self.scans: "queue.Queue[Scan]" = queue.Queue(maxsize=50)
        self.messages: "queue.Queue[tuple[str, str]]" = queue.Queue()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._guard, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=3)

    @property
    def alive(self) -> bool:
        return self._thread.is_alive()

    def _say(self, kind: str, text: str):
        self.messages.put((kind, text))

    def _put(self, scan: Scan):
        try:
            self.scans.put_nowait(scan)
        except queue.Full:
            try:
                self.scans.get_nowait()  # Oberfläche hängt: ältesten Scan verwerfen
                self.scans.put_nowait(scan)
            except (queue.Empty, queue.Full):
                pass

    def _guard(self):
        try:
            self.run()
        except Exception as exc:  # Fehler an die Oberfläche melden
            self._say("fehler", str(exc))

    def run(self):
        raise NotImplementedError


class SimSource(Source):
    def __init__(self, moving_sensor: bool = False):
        super().__init__()
        self.sim = Simulator(moving_sensor=moving_sensor)

    def run(self):
        self._say("info", "Simulation läuft – Personen betreten den Raum nach ca. 9 Sekunden."
                  if not self.sim.moving_sensor else "Simulation läuft – der Sensor fährt durch den Raum.")
        nxt = time.monotonic()
        while not self._stop.is_set():
            self._put(self.sim.next_scan())
            nxt += 1.0 / self.sim.rate
            self._stop.wait(max(0.0, nxt - time.monotonic()))


class ReplaySource(Source):
    def __init__(self, path: str, loop: bool = True):
        super().__init__()
        self.path, self.loop = path, loop

    def run(self):
        scans = load_recording(self.path)
        if not scans:
            raise ValueError("Die Datei enthält keine Scans.")
        self._say("info", f"Wiedergabe: {len(scans)} Umdrehungen")
        offset = 0.0
        while not self._stop.is_set():
            prev = scans[0].t
            for s in scans:
                if self._stop.wait(min(1.0, max(0.0, s.t - prev))):
                    return
                prev = s.t
                self._put(Scan(offset + s.t - scans[0].t, s.angles, s.dists, s.quality))
            if not self.loop:
                break
            offset += scans[-1].t - scans[0].t + 0.2
            if self._stop.wait(0.2):
                return


class SerialSource(Source):
    def __init__(self, port: str, baud: int = 115200):
        super().__init__()
        self.port, self.baud = port, baud

    def run(self):
        import serial  # erst hier, damit Demo und Tests ohne pyserial laufen

        ser = serial.Serial()
        ser.port, ser.baudrate, ser.timeout = self.port, self.baud, 1.0
        ser.dtr = False  # DTR aus = Motor des A1-USB-Adapters läuft
        try:
            ser.open()
        except serial.SerialException as exc:
            raise RuntimeError(f"Anschluss {self.port} lässt sich nicht öffnen: {exc}") from exc
        try:
            self._session(ser)
        finally:
            try:
                ser.write(p.command(p.CMD_STOP))
                ser.write(p.pwm_command(0))
                ser.flush()
                ser.dtr = True  # Motor aus
            except Exception:
                pass  # Gerät bereits abgezogen oder ohne DTR-Leitung
            ser.close()

    def _request(self, ser, cmd: int, expect_type: int) -> tuple[int, bytes]:
        ser.reset_input_buffer()
        ser.write(p.command(cmd))
        head = ser.read(7)
        if len(head) != 7:
            raise RuntimeError("Keine Antwort vom Sensor. Richtiger Anschluss und richtige Baudrate?")
        length, kind = p.parse_descriptor(head)
        if kind != expect_type:
            raise RuntimeError(f"Unerwartete Antwort vom Sensor (Typ 0x{kind:02X}).")
        if cmd == p.CMD_SCAN:
            return length, b""
        data = ser.read(length)
        if len(data) != length:
            raise RuntimeError("Antwort des Sensors unvollständig.")
        return length, data

    def _session(self, ser):
        ser.write(p.command(p.CMD_STOP))
        time.sleep(0.05)
        _, data = self._request(ser, p.CMD_GET_INFO, p.TYPE_INFO)
        info = p.parse_info(data)
        _, data = self._request(ser, p.CMD_GET_HEALTH, p.TYPE_HEALTH)
        health, code = p.parse_health(data)
        if health == "Fehler":
            ser.write(p.command(p.CMD_RESET))
            raise RuntimeError(f"Sensor meldet Fehler {code}. Er wurde zurückgesetzt – bitte neu verbinden.")
        self._say("geraet", f"Modell {info['model']} · Firmware {info['firmware']} · "
                            f"Hardware {info['hardware']} · Zustand {health}")
        ser.write(p.pwm_command(660))  # A2/A3-Adapter; beim A1 ohne Wirkung
        time.sleep(1.0)
        self._request(ser, p.CMD_SCAN, p.TYPE_SCAN)
        asm = p.ScanAssembler()
        last = time.monotonic()
        while not self._stop.is_set():
            chunk = ser.read(max(5, min(4096, ser.in_waiting or 500)))
            for points in asm.feed(chunk):
                deg, mm, q = zip(*points)
                self._put(make_scan(time.monotonic(), deg, mm, q))
                last = time.monotonic()
            if time.monotonic() - last > 4.0:
                raise RuntimeError("Seit 4 Sekunden keine Messdaten. Dreht sich der Motor? USB-Kabel prüfen.")


def list_ports() -> list[tuple[str, str]]:
    """(Gerätename, Beschreibung); USB-Seriell-Adapter zuerst."""
    try:
        from serial.tools import list_ports as lp
    except ImportError:
        return []
    ports = []
    for info in lp.comports():
        usb = info.vid is not None
        preferred = info.vid == 0x10C4  # Silicon Labs CP210x (RPLIDAR-Adapter)
        label = f"{info.device} – {info.description}" if info.description not in (None, "n/a") else info.device
        ports.append((not preferred, not usb, info.device, label))
    return [(dev, label) for _, _, dev, label in sorted(ports)]


# ---------------------------------------------------------------- Aufzeichnung
class Recorder:
    """Eine Umdrehung je Zeile (JSON)."""

    def __init__(self, path: str):
        self._f = open(path, "w", encoding="utf-8")
        self.count = 0

    def write(self, s: Scan):
        json.dump({"t": round(s.t, 3), "a": np.round(np.degrees(s.angles), 2).tolist(),
                   "d": np.round(s.dists * 1000, 1).tolist(), "q": s.quality.tolist()},
                  self._f, separators=(",", ":"))
        self._f.write("\n")
        self.count += 1

    def close(self):
        self._f.close()


def load_recording(path: str) -> list[Scan]:
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                j = json.loads(line)
                out.append(make_scan(float(j["t"]), j["a"], j["d"], j["q"]))
            except (ValueError, KeyError, TypeError):
                continue  # beschädigte Zeile, z. B. abgebrochene Aufzeichnung
    return out
