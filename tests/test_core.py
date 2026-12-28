"""Kerntests ohne Oberfläche und ohne Hardware."""
import math
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lidar_studio import export, protocol as p  # noqa: E402
from lidar_studio.engine import DETECT, Engine  # noqa: E402
from lidar_studio.sim import Simulator  # noqa: E402
from lidar_studio.sources import Recorder, load_recording  # noqa: E402


def node(start, angle, dist, q=47):
    a = int(round(angle * 64))
    d = int(round(dist * 4))
    return bytes(((q << 2) | ((not start) << 1) | start, ((a & 0x7F) << 1) | 1, a >> 7, d & 0xFF, d >> 8))


def capture(sim=None, seconds=14.0, engine=None):
    sim = sim or Simulator()
    engine = engine or Engine()
    engine.start_capture()
    for _ in range(int(seconds * sim.rate)):
        engine.process(sim.next_scan())
    return sim, engine


class ProtocolTest(unittest.TestCase):
    def test_commands(self):
        self.assertEqual(p.command(p.CMD_SCAN), b"\xa5\x20")
        self.assertEqual(p.pwm_command(660), bytes.fromhex("a5f0029402c1"))

    def test_descriptors(self):
        self.assertEqual(p.parse_descriptor(bytes.fromhex("a55a0500004081")), (5, p.TYPE_SCAN))
        self.assertEqual(p.parse_descriptor(bytes.fromhex("a55a1400000004")), (20, p.TYPE_INFO))
        with self.assertRaises(ValueError):
            p.parse_descriptor(b"\0" * 7)

    def test_stream_with_garbage_and_odd_chunks(self):
        stream = b"\x00\xff\x13"
        for rev in range(3):
            for i in range(360):
                stream += node(i == 0, i, 1000 + rev)
        stream += node(True, 0, 1000) + node(False, 1, 1000) + node(False, 2, 1000)
        asm, revs = p.ScanAssembler(), []
        for i in range(0, len(stream), 7):
            revs += asm.feed(stream[i:i + 7])
        self.assertEqual([len(r) for r in revs], [360, 360, 360])
        self.assertAlmostEqual(revs[2][90][0], 90.0)
        self.assertAlmostEqual(revs[2][90][1], 1002.0)

    def test_resync_after_lost_byte(self):
        stream = b"".join(node(i % 360 == 0, i % 360, 1500) for i in range(1800))
        stream = stream[:1003] + stream[1004:]
        revs = p.ScanAssembler().feed(stream)
        self.assertGreaterEqual(len(revs), 3)
        for r in revs:
            self.assertGreater(len(r), 340)
            self.assertTrue(all(abs(d - 1500) < 1 for _, d, _ in r))


class DetectionTest(unittest.TestCase):
    def test_room_size(self):
        _, e = capture(seconds=7)
        self.assertEqual(e.mode, DETECT)
        self.assertAlmostEqual(e.stats["breite"], 6.4, delta=0.15)
        self.assertAlmostEqual(e.stats["tiefe"], 5.0, delta=0.15)
        self.assertGreater(e.stats["waende"], 5)

    def test_empty_room_has_no_objects(self):
        sim = Simulator(persons_after=1e9)
        _, e = capture(sim, seconds=40)
        self.assertEqual(e.tracker.visible_tracks(), [])
        self.assertEqual(e.tracker.take_events(), [])

    def test_two_walking_persons_are_tracked(self):
        sim, e = capture(seconds=20)
        tracks = e.tracker.visible_tracks()
        self.assertGreaterEqual(len(tracks), 1)
        for person in sim.persons():
            dist = min(math.dist(person, tr.pos) for tr in e.tracker.tracks)
            self.assertLess(dist, 0.45)
        self.assertTrue(any(tr.moving for tr in tracks))

    def test_tracking_over_time(self):
        sim, e = capture(seconds=10)
        found = total = 0
        for _ in range(int(25 * sim.rate)):
            e.process(sim.next_scan())
            for person in sim.persons():
                total += 1
                found += any(math.dist(person, t.pos) < 0.45 for t in e.tracker.visible_tracks())
        self.assertGreater(found / total, 0.85)


class MappingTest(unittest.TestCase):
    def test_moving_sensor(self):
        sim = Simulator(moving_sensor=True)
        e = Engine()
        e.start_mapping()
        errors = []
        for _ in range(int(32 * sim.rate)):
            e.process(sim.next_scan())
            x, y, th = sim.sensor_pose()
            # Karte beginnt in der Startlage des Sensors
            if not errors:
                s0 = (x, y, th)
            dx, dy = x - s0[0], y - s0[1]
            c, s = math.cos(s0[2]), math.sin(s0[2])
            truth = (dx * c - dy * s, dx * s + dy * c)
            errors.append(math.dist(truth, e.map.pose[:2]))
        e.stop_mapping()
        print(f"\nPositionsfehler: Mittel {np.mean(errors) * 100:.1f} cm, max {max(errors) * 100:.1f} cm; {e.stats}")
        self.assertLess(max(errors), 0.06)
        self.assertGreater(e.stats["waende"], 4)


class WallTest(unittest.TestCase):
    def test_merge_double_walls(self):
        from lidar_studio.mapping import merge_walls
        walls = [(np.array([0.0, 0.0]), np.array([3.0, 0.0])), (np.array([3.1, 0.05]), np.array([1.0, 0.06])),
                 (np.array([0.0, 1.0]), np.array([3.0, 1.0]))]
        merged = merge_walls(walls)
        self.assertEqual(len(merged), 2)
        self.assertAlmostEqual(max(np.linalg.norm(b - a) for a, b in merged), 3.1, delta=0.01)


class FileTest(unittest.TestCase):
    def test_recording_room_and_export(self):
        sim, e = capture(seconds=7)
        with tempfile.TemporaryDirectory() as tmp:
            rec = Recorder(os.path.join(tmp, "a.lidar"))
            first = sim.next_scan()
            rec.write(first)
            rec.close()
            back = load_recording(rec._f.name)
            np.testing.assert_allclose(back[0].dists, first.dists, atol=0.001)
            room = os.path.join(tmp, "r.npz")
            e.save_room(room)
            other = Engine()
            other.load_room(room)
            self.assertEqual(other.mode, DETECT)
            self.assertEqual(len(other.walls), len(e.walls))
        self.assertIn("<svg", export.walls_svg(e.walls))
        self.assertIn("LINE", export.walls_dxf(e.walls))


if __name__ == "__main__":
    unittest.main()
