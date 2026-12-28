"""Spielt einen RPLIDAR über ein Pseudo-Terminal nach (nur macOS/Linux)."""
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from lidar_studio.sources import SerialSource  # noqa: E402
from test_core import node  # noqa: E402

try:
    import pty
    import tty

    import serial
except ImportError:
    pty = None

INFO = bytes.fromhex("a55a1400000004") + bytes((24, 29, 1, 7)) + bytes(16)
HEALTH = bytes.fromhex("a55a0300000006") + bytes(3)
SCAN = bytes.fromhex("a55a0500004081")


class FakeLidar(threading.Thread):
    def __init__(self, fd):
        super().__init__(daemon=True)
        self.fd, self.done, self.received = fd, False, bytearray()

    def run(self):
        import select
        scanning, i = False, 0
        os.set_blocking(self.fd, False)
        while not self.done:
            if select.select([self.fd], [], [], 0.002)[0]:
                data = os.read(self.fd, 256)
                self.received += data
                for cmd, answer in ((b"\xa5\x50", INFO), (b"\xa5\x52", HEALTH), (b"\xa5\x20", SCAN)):
                    if cmd in data:
                        os.write(self.fd, answer)
                        scanning = scanning or answer is SCAN
                if b"\xa5\x25" in data:
                    scanning = False
            if scanning:
                chunk = b"".join(node((i + k) % 360 == 0, (i + k) % 360, 2000) for k in range(20))
                try:
                    os.write(self.fd, chunk)
                    i += 20
                except BlockingIOError:
                    pass


@unittest.skipIf(pty is None or not serial.VERSION, "kein Pseudo-Terminal (Windows)")
class SerialTest(unittest.TestCase):
    def test_full_session(self):
        master, slave = pty.openpty()
        tty.setraw(slave)
        fake = FakeLidar(master)
        fake.start()
        src = SerialSource(os.ttyname(slave))
        src.start()
        try:
            scan = src.scans.get(timeout=8)
            self.assertEqual(len(scan.dists), 360)
            self.assertAlmostEqual(float(scan.dists[0]), 2.0)
            kind, text = src.messages.get(timeout=2)
            self.assertEqual(kind, "geraet")
            self.assertIn("Firmware 1.29", text)
        finally:
            src.stop()
            time.sleep(0.2)
            fake.done = True
            fake.join(1)
            os.close(master)
            os.close(slave)
        self.assertFalse(src.alive)
        self.assertIn(b"\xa5\x25\xa5\xf0\x02\x00\x00", bytes(fake.received))  # Stopp + Motor aus


if __name__ == "__main__":
    unittest.main()
