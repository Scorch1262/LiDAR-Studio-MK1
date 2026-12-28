"""Raumerfassung: Belegungskarte, Scan-Abgleich (bewegter Sensor), Wände und Maße."""
from __future__ import annotations

import math

import numpy as np

from .scan import Scan

RES = 0.03          # Meter je Zelle
HALF = 15.0         # Karte reicht ±15 m um den Startpunkt
N = int(2 * HALF / RES)


class GridMap:
    def __init__(self):
        self.log = np.zeros((N, N), dtype=np.float32)   # [Zeile = y, Spalte = x]
        self.pose = np.zeros(3)                         # x, y, Drehung (Uhrzeigersinn)
        self.scans = 0
        self.score = 1.0
        self.lost = False
        self._vel = np.zeros(3)
        self.path: list[tuple[float, float]] = [(0.0, 0.0)]

    # ------------------------------------------------------------ Aufbau
    @staticmethod
    def _cells(xy: np.ndarray):
        ij = np.floor((xy + HALF) / RES).astype(int)
        ok = (ij[..., 0] >= 0) & (ij[..., 0] < N) & (ij[..., 1] >= 0) & (ij[..., 1] < N)
        return ij, ok

    def integrate(self, scan: Scan, offset: float = 0.0, mask: np.ndarray | None = None):
        """Trägt den Scan an der aktuellen Position ein; mask wählt die Treffer aus."""
        origin = self.pose[:2]
        a = scan.angles + offset + self.pose[2]
        d = scan.dists
        direction = np.column_stack((np.sin(a), np.cos(a)))
        steps = np.arange(0.0, float(d.max()) if len(d) else 0.0, RES)
        if len(steps):
            free = origin + direction[:, None, :] * steps[None, :, None]
            valid = steps[None, :] < (d[:, None] - 2 * RES)
            ij, ok = self._cells(free[valid])
            flat = np.unique(ij[ok, 1] * N + ij[ok, 0])
            self.log.ravel()[flat] -= 0.25
        hits = origin + direction * d[:, None]
        if mask is not None:
            hits = hits[mask]
        ij, ok = self._cells(hits)
        flat = np.unique(ij[ok, 1] * N + ij[ok, 0])
        self.log.ravel()[flat] += 0.9
        np.clip(self.log, -4, 4, out=self.log)
        self.scans += 1

    def fill_from(self, background: np.ndarray):
        """Karte aus dem gelernten Raum (Abstand je Winkel, Sensor im Ursprung) flächig füllen."""
        bins = len(background)
        reach = np.nanmax(background) if np.isfinite(background).any() else 0.0
        k = min(N // 2, int(reach / RES) + 2)
        axis = (np.arange(N // 2 - k, N // 2 + k) + 0.5) * RES - HALF
        x, y = np.meshgrid(axis, axis)
        sector = (np.floor(np.arctan2(x, y) / (2 * math.pi) * bins).astype(int)) % bins
        limit = np.nan_to_num(background, nan=0.0)[sector]
        part = self.log[N // 2 - k:N // 2 + k, N // 2 - k:N // 2 + k]
        part[np.hypot(x, y) < limit - 2 * RES] = -1.0
        ok = ~np.isnan(background)
        a = (np.arange(bins)[ok] + 0.5) / bins * 2 * math.pi
        hits = np.column_stack((np.sin(a), np.cos(a))) * background[ok, None]
        ij, inside = self._cells(hits)
        self.log[ij[inside, 1], ij[inside, 0]] = 2.0
        self.scans = 1

    # ------------------------------------------------------------ Abgleich
    def _field(self, lo, hi):
        """Weichgezeichnete Trefferkarte im Ausschnitt [lo, hi) - Ziel für den Abgleich."""
        occ = (self.log[lo[1]:hi[1], lo[0]:hi[0]] > 0.3).astype(np.float32)
        out = occ.copy()
        for r, w in ((1, 0.7), (2, 0.35)):
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    if max(abs(dx), abs(dy)) == r:
                        np.maximum(out, np.roll(occ, (dy, dx), (0, 1)) * w, out=out)
        return out

    def match(self, scan: Scan, offset: float = 0.0) -> tuple[np.ndarray, float]:
        """Beste Position des Sensors zum Scan (grobe, dann feine Suche um die Vorhersage)."""
        local = scan.xy(offset)
        pred = self.pose + self._vel
        reach = float(scan.dists.max()) + 1.0
        lo = np.clip(((pred[:2] - reach + HALF) / RES).astype(int), 0, N - 1)
        hi = np.clip(((pred[:2] + reach + HALF) / RES).astype(int), 1, N)
        fld = self._field(lo, hi)
        h, w = fld.shape
        best, best_score, best_value = pred.copy(), 0.0, -1e9
        for step, rot, ns, nr in ((0.06, math.radians(2.0), 4, 6), (0.015, math.radians(0.5), 3, 3)):
            center = best.copy()
            shifts = np.arange(-ns, ns + 1) * step
            sx, sy = np.meshgrid(shifts, shifts)
            sx, sy = sx.ravel(), sy.ravel()
            best_value = -1e9
            for dth in np.arange(-nr, nr + 1) * rot:
                th = center[2] + dth
                c, s = math.cos(th), math.sin(th)
                # Drehung im Uhrzeigersinn
                wx = local[:, 0] * c + local[:, 1] * s + center[0]
                wy = -local[:, 0] * s + local[:, 1] * c + center[1]
                ix = np.floor((wx[None, :] + sx[:, None] + HALF) / RES).astype(int) - lo[0]
                iy = np.floor((wy[None, :] + sy[:, None] + HALF) / RES).astype(int) - lo[1]
                ok = (ix >= 0) & (ix < w) & (iy >= 0) & (iy < h)
                score = np.where(ok, fld[np.clip(iy, 0, h - 1), np.clip(ix, 0, w - 1)], 0).mean(axis=1)
                # leichte Bevorzugung kleiner Abweichungen von der Vorhersage
                penalty = 0.05 * np.hypot(center[0] + sx - pred[0], center[1] + sy - pred[1]) + \
                    0.05 * abs(th - pred[2])
                value = score - penalty
                k = int(value.argmax())
                if value[k] > best_value:
                    best_value, best_score = value[k], float(score[k])
                    best = np.array([center[0] + sx[k], center[1] + sy[k], th])
        return best, best_score

    def add_moving(self, scan: Scan, offset: float = 0.0) -> bool:
        """Kartieren mit bewegtem Sensor. False = Position nicht sicher, Scan verworfen."""
        if len(scan.dists) < 30:
            return False
        if self.scans < 1:
            self.integrate(scan, offset)
            return True
        pose, self.score = self.match(scan, offset)
        self.lost = self.score < 0.3
        if self.lost:
            self._vel[:] = 0
            return False
        self._vel = (pose - self.pose) * 0.6
        self.pose = pose
        if math.dist(self.path[-1], pose[:2]) > 0.05:
            self.path.append((float(pose[0]), float(pose[1])))
        self.integrate(scan, offset)
        return True

    # ------------------------------------------------------------ Auswertung
    def occupied_points(self) -> np.ndarray:
        iy, ix = np.nonzero(self.log > 0.7)
        return np.column_stack((ix, iy)) * RES - HALF + RES / 2

    def free_area(self) -> float:
        return float((self.log < -0.2).sum()) * RES * RES


def find_walls(xy: np.ndarray, tol: float = 0.04, min_len: float = 0.35, max_gap: float = 0.3,
               min_points: int = 12, max_walls: int = 60) -> list[tuple[np.ndarray, np.ndarray]]:
    """Gerade Wandstücke per RANSAC: [(Anfang, Ende), ...]."""
    rng = np.random.default_rng(7)
    rest = xy.copy()
    walls = []
    failures = 0
    while len(rest) >= min_points and len(walls) < max_walls and failures < 25:
        best_n, best = 0, None
        for _ in range(120):
            i = int(rng.integers(len(rest)))
            near = np.nonzero(np.linalg.norm(rest - rest[i], axis=1) < 0.6)[0]
            if len(near) < 2:
                continue
            j = int(rng.choice(near))
            v = rest[j] - rest[i]
            ln = float(np.linalg.norm(v))
            if ln < 0.08:
                continue
            normal = np.array([-v[1], v[0]]) / ln
            inl = np.abs((rest - rest[i]) @ normal) < tol
            if inl.sum() > best_n:
                best_n, best = int(inl.sum()), inl
        if best is None or best_n < min_points:
            break
        idx = np.nonzero(best)[0]
        pts = rest[idx]
        mean = pts.mean(axis=0)
        direction = np.linalg.svd(pts - mean, full_matrices=False)[2][0]
        along = (pts - mean) @ direction
        order = np.argsort(along)
        cuts = np.nonzero(np.diff(along[order]) > max_gap)[0] + 1
        used = []
        for run in np.split(order, cuts):
            if len(run) >= min_points and along[run[-1]] - along[run[0]] >= min_len:
                walls.append((mean + direction * along[run[0]], mean + direction * along[run[-1]]))
                used.extend(idx[run].tolist())
        if not used:
            failures += 1
            continue
        rest = np.delete(rest, used, axis=0)
    return merge_walls(walls)


def merge_walls(walls, angle: float = 5.0, offset: float = 0.12, gap: float = 0.3):
    """Doppelte und aneinanderstoßende Stücke derselben Wand zusammenlegen."""
    out = sorted(walls, key=lambda w: -np.linalg.norm(w[1] - w[0]))
    i = 0
    while i < len(out):
        a, b = out[i]
        length = float(np.linalg.norm(b - a))
        u = (b - a) / length
        n = np.array([-u[1], u[0]])
        for j in range(len(out) - 1, i, -1):
            c, d = out[j]
            v = (d - c) / np.linalg.norm(d - c)
            if abs(float(u @ v)) < math.cos(math.radians(angle)):
                continue
            off = (float((c - a) @ n), float((d - a) @ n))
            lo, hi = sorted((float((c - a) @ u), float((d - a) @ u)))
            if max(map(abs, off)) > offset or lo > length + gap or hi < -gap:
                continue
            # längeres Stück bestimmt die Richtung, die Lage wird längengewichtet gemittelt
            other = float(np.linalg.norm(d - c))
            shift = n * (sum(off) / 2 * other / (length + other))
            start, end = min(0.0, lo), max(length, hi)
            a, b = a + u * start + shift, a + u * end + shift
            length = end - start
            out[i] = (a, b)
            del out[j]
        i += 1
    return out


def room_size(xy: np.ndarray, walls) -> tuple[float, float]:
    """Breite und Tiefe des kleinsten Rechtecks, ausgerichtet an der Hauptrichtung der Wände."""
    if len(xy) < 3:
        return 0.0, 0.0
    theta = 0.0
    if walls:
        z = 0j
        for a, b in walls:
            v = b - a
            z += np.linalg.norm(v) * np.exp(4j * math.atan2(v[1], v[0]))
        theta = float(np.angle(z)) / 4
    c, s = math.cos(theta), math.sin(theta)
    u = xy @ np.array([c, s])
    v = xy @ np.array([-s, c])
    w = float(np.percentile(u, 99.7) - np.percentile(u, 0.3))
    d = float(np.percentile(v, 99.7) - np.percentile(v, 0.3))
    return max(w, d), min(w, d)


def fan_area(xy: np.ndarray) -> float:
    """Vom Sensor aus sichtbare Fläche (Punkte nach Winkel sortiert, Sensor im Ursprung)."""
    if len(xy) < 3:
        return 0.0
    nxt = np.roll(xy, -1, axis=0)
    cross = np.abs(xy[:, 0] * nxt[:, 1] - xy[:, 1] * nxt[:, 0])
    cosang = (xy * nxt).sum(axis=1) / (np.linalg.norm(xy, axis=1) * np.linalg.norm(nxt, axis=1) + 1e-9)
    return float(cross[cosang > math.cos(math.radians(15))].sum() / 2)  # große Lücken auslassen
