"""Serielles Protokoll der Slamtec RPLIDAR (Standard-Scan), ohne Abhängigkeit zur Hardware."""
from __future__ import annotations

import struct

SYNC = 0xA5
CMD_STOP = 0x25
CMD_RESET = 0x40
CMD_SCAN = 0x20
CMD_GET_INFO = 0x50
CMD_GET_HEALTH = 0x52
CMD_SET_PWM = 0xF0

TYPE_INFO = 0x04
TYPE_HEALTH = 0x06
TYPE_SCAN = 0x81


def command(cmd: int, payload: bytes = b"") -> bytes:
    """Anfragepaket; mit Nutzdaten folgt Länge + XOR-Prüfsumme."""
    if not payload:
        return bytes((SYNC, cmd))
    pkt = bytes((SYNC, cmd, len(payload))) + payload
    check = 0
    for b in pkt:
        check ^= b
    return pkt + bytes((check,))


def pwm_command(pwm: int) -> bytes:
    return command(CMD_SET_PWM, struct.pack("<H", max(0, min(1023, pwm))))


def parse_descriptor(data: bytes) -> tuple[int, int]:
    """7-Byte-Antwortkopf -> (Länge, Datentyp)."""
    if len(data) != 7 or data[0] != 0xA5 or data[1] != 0x5A:
        raise ValueError("Ungültiger Antwortkopf")
    length = struct.unpack("<I", data[2:6])[0] & 0x3FFFFFFF
    return length, data[6]


def parse_info(data: bytes) -> dict:
    model, fw_minor, fw_major, hw = data[0], data[1], data[2], data[3]
    return {"model": model, "firmware": f"{fw_major}.{fw_minor:02d}", "hardware": hw,
            "serial": data[4:20].hex().upper()}


def parse_health(data: bytes) -> tuple[str, int]:
    status, code = struct.unpack("<BH", data[:3])
    return {0: "gut", 1: "Warnung", 2: "Fehler"}.get(status, "unbekannt"), code


def decode_node(b: bytes):
    """5-Byte-Messpunkt -> (neue_Umdrehung, Qualität, Winkel°, Abstand mm) oder None."""
    start = b[0] & 0x01
    if start == (b[0] >> 1) & 0x01 or not b[1] & 0x01:
        return None
    angle = ((b[1] >> 1) | (b[2] << 7)) / 64.0
    if angle >= 360.0:
        return None
    return bool(start), b[0] >> 2, angle, (b[3] | (b[4] << 8)) / 4.0


class ScanAssembler:
    """Zerlegt den Bytestrom in Umdrehungen; synchronisiert sich nach Störungen neu."""

    def __init__(self):
        self._buf = bytearray()
        self._points: list[tuple[float, float, int]] = []
        self._started = False
        self._synced = False
        self.errors = 0

    def feed(self, data: bytes) -> list[list[tuple[float, float, int]]]:
        buf = self._buf
        buf.extend(data)
        done = []
        i, n = 0, len(buf)
        while n - i >= 5:
            # Die Pakete tragen nur zwei Prüfbits. Deshalb zählt ein Paket erst, wenn auch
            # die folgenden gültig sind (nach einer Störung zwei, sonst eines).
            ahead = 2 if self._synced else 3
            if n - i < 5 * ahead:
                break
            node = decode_node(buf[i:i + 5])
            if any(decode_node(buf[i + 5 * k:i + 5 * k + 5]) is None for k in range(1, ahead)):
                node = None
            if node is None:
                if self._synced:
                    self.errors += 1
                self._synced = False
                i += 1
                continue
            self._synced = True
            i += 5
            new_rev, quality, angle, dist = node
            if new_rev:
                if self._started and self._points:
                    done.append(self._points)
                self._points = []
                self._started = True
            if self._started and len(self._points) < 8192:
                self._points.append((angle, dist, quality))
        del buf[:i]
        return done
