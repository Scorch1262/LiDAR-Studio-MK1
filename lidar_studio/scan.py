"""Eine Umdrehung des LiDAR.

Koordinaten: x nach rechts, y nach vorn (0° des Sensors), Winkel im Uhrzeigersinn.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Scan:
    t: float             # Zeitstempel in Sekunden
    angles: np.ndarray   # Bogenmaß, 0 = vorn, im Uhrzeigersinn
    dists: np.ndarray    # Meter (> 0)
    quality: np.ndarray  # 0..63

    def xy(self, offset: float = 0.0) -> np.ndarray:
        """Punkte als (N, 2); offset dreht den Sensor (Bogenmaß)."""
        a = self.angles + offset
        return np.column_stack((self.dists * np.sin(a), self.dists * np.cos(a)))

    def filtered(self, min_d: float, max_d: float) -> "Scan":
        m = (self.dists >= min_d) & (self.dists <= max_d)
        return Scan(self.t, self.angles[m], self.dists[m], self.quality[m])


def make_scan(t: float, deg, mm, quality) -> Scan:
    a = np.asarray(deg, dtype=float) % 360.0
    d = np.asarray(mm, dtype=float) / 1000.0
    q = np.asarray(quality, dtype=int)
    ok = d > 0
    a, d, q = a[ok], d[ok], q[ok]
    order = np.argsort(a, kind="stable")
    return Scan(t, np.radians(a[order]), d[order], q[order])
