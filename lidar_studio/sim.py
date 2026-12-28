"""Simulierter Raum mit laufenden Personen - zum Ausprobieren ohne Hardware."""
from __future__ import annotations

import math

import numpy as np

from .scan import Scan, make_scan

# Wände und Möbel als Linienzüge (Meter), Sensor startet bei (0, 0)
ROOM = [
    [(-3.0, -2.2), (3.4, -2.2), (3.4, 2.8), (-3.0, 2.8), (-3.0, -2.2)],
    [(1.9, 1.7), (3.4, 1.7)], [(1.9, 1.7), (1.9, 2.8)],                                  # Schrank
    [(-2.6, -1.9), (-1.4, -1.9), (-1.4, -1.2), (-2.6, -1.2), (-2.6, -1.9)],              # Tisch
    [(-3.0, 0.9), (-2.45, 0.9), (-2.45, 2.1), (-3.0, 2.1)],                              # Regal
]
PATHS = [
    (0.75, [(-1.8, 1.8), (1.0, 2.0), (2.4, -0.6), (0.6, -1.4), (-1.6, 0.2)]),
    (0.5, [(2.6, -1.5), (1.2, -1.2), (1.4, 0.9), (2.7, 0.6)]),
]
SENSOR_PATH = [(0.0, 0.0), (1.2, 0.2), (1.1, 0.9), (-0.3, 1.1), (-1.3, 0.3), (-0.8, -0.5)]


def _along(path, s):
    """Position auf einem geschlossenen Weg nach s Metern."""
    segs = [(path[i], path[(i + 1) % len(path)]) for i in range(len(path))]
    total = sum(math.dist(a, b) for a, b in segs)
    s %= total
    for a, b in segs:
        ln = math.dist(a, b)
        if s <= ln:
            f = s / ln
            return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
        s -= ln
    return path[0]


class Simulator:
    def __init__(self, rate: float = 5.5, samples: int = 360, persons_after: float = 9.0,
                 moving_sensor: bool = False, noise: float = 0.006, seed: int = 1):
        self.rate, self.samples = rate, samples
        self.persons_after = persons_after
        self.moving_sensor = moving_sensor
        self.noise = noise
        self.rng = np.random.default_rng(seed)
        self.t = 0.0
        self._move_s = 0.0
        a, b = [], []
        for line in ROOM:
            a.extend(line[:-1])
            b.extend(line[1:])
        self._a = np.array(a)
        self._e = np.array(b) - self._a

    def sensor_pose(self) -> tuple[float, float, float]:
        if not self.moving_sensor:
            return 0.0, 0.0, 0.0
        x, y = _along(SENSOR_PATH, self._move_s)
        return x, y, 0.35 * math.sin(self._move_s * 0.9)

    def persons(self) -> list[tuple[float, float]]:
        if self.moving_sensor or self.t < self.persons_after:
            return []
        s = self.t - self.persons_after
        return [_along(p, v * s) for v, p in PATHS]

    def next_scan(self) -> Scan:
        self.t += 1.0 / self.rate
        self._move_s += 0.22 / self.rate
        sx, sy, heading = self.sensor_pose()
        ang = np.linspace(0, 2 * math.pi, self.samples, endpoint=False) + self.rng.uniform(0, 0.012)
        d = np.stack((np.sin(ang + heading), np.cos(ang + heading)), axis=1)  # (N, 2)
        o = self._a - (sx, sy)                                                # (M, 2)
        e = self._e
        with np.errstate(divide="ignore", invalid="ignore"):
            den = d[:, None, 0] * e[None, :, 1] - d[:, None, 1] * e[None, :, 0]
            r = (o[:, 0] * e[:, 1] - o[:, 1] * e[:, 0])[None, :] / den
            u = (o[None, :, 0] * d[:, None, 1] - o[None, :, 1] * d[:, None, 0]) / den
        r[~((r > 0) & (u >= 0) & (u <= 1))] = np.inf
        dist = r.min(axis=1)
        for px, py in self.persons():
            cx, cy = px - sx, py - sy
            proj = d[:, 0] * cx + d[:, 1] * cy
            disc = proj ** 2 - (cx * cx + cy * cy - 0.2 ** 2)
            hit = np.where(disc >= 0, proj - np.sqrt(np.maximum(disc, 0)), np.inf)
            dist = np.where((hit > 0) & (hit < dist), hit, dist)
        dist = dist + self.rng.normal(0, self.noise, dist.shape)
        mm = np.where(np.isfinite(dist), dist * 1000, 0)
        return make_scan(self.t, np.degrees(ang), mm, np.full(self.samples, 47))
