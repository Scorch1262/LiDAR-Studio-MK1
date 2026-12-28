"""Erkennung bewegter Objekte bei stehendem Sensor: Hintergrund -> Gruppen -> Spuren."""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from .scan import Scan

BINS = 720  # 0,5° je Fach
WINDOW = 3  # Nachbarfächer (±1,5°) gegen Flackern an Kanten


class Background:
    """Gelernter leerer Raum als Abstand je Winkel."""

    def __init__(self):
        self._samples: list[list[float]] = [[] for _ in range(BINS)]
        self.dist: np.ndarray | None = None
        self._near: np.ndarray | None = None

    @property
    def ready(self) -> bool:
        return self.dist is not None

    @staticmethod
    def bins(angles: np.ndarray) -> np.ndarray:
        return (np.floor(angles / (2 * math.pi) * BINS).astype(int)) % BINS

    def learn(self, scan: Scan):
        for i, d in zip(self.bins(scan.angles), scan.dists):
            self._samples[i].append(float(d))

    def finish(self):
        # 75. Perzentil: wer kurz durchs Bild läuft, ist kürzer als die Wand dahinter.
        self.set([np.percentile(s, 75) if s else np.nan for s in self._samples])
        self._samples = [[] for _ in range(BINS)]

    def set(self, dist):
        self.dist = np.asarray(dist, dtype=float)
        filled = np.where(np.isnan(self.dist), np.inf, self.dist)
        near = np.min([np.roll(filled, k) for k in range(-WINDOW, WINDOW + 1)], axis=0)
        self._near = near  # inf = dort war nie ein Echo

    def foreground(self, scan: Scan, min_gap: float = 0.08) -> np.ndarray:
        """Maske der Punkte, die deutlich vor dem Hintergrund liegen."""
        if self._near is None:
            return np.zeros(len(scan.dists), dtype=bool)
        near = self._near[self.bins(scan.angles)]
        return scan.dists < near - np.maximum(min_gap, 0.03 * scan.dists)

    def points(self) -> np.ndarray:
        if self.dist is None:
            return np.empty((0, 2))
        ok = ~np.isnan(self.dist)
        a = (np.arange(BINS)[ok] + 0.5) / BINS * 2 * math.pi
        d = self.dist[ok]
        return np.column_stack((d * np.sin(a), d * np.cos(a)))


@dataclass
class Cluster:
    points: np.ndarray

    @property
    def center(self) -> np.ndarray:
        return (self.points.min(axis=0) + self.points.max(axis=0)) / 2

    @property
    def size(self) -> float:
        return float(np.linalg.norm(np.ptp(self.points, axis=0)))


def cluster(xy: np.ndarray, gap: float = 0.3, min_points: int = 3) -> list[Cluster]:
    """Punkte zusammenfassen, deren Abstand zueinander höchstens gap ist (z. B. zwei Beine)."""
    n = len(xy)
    if n == 0:
        return []
    diff = xy[:, None, :] - xy[None, :, :]
    adj = (diff ** 2).sum(axis=2) <= gap ** 2
    label = np.full(n, -1)
    out = []
    for i in range(n):
        if label[i] >= 0:
            continue
        stack, members = [i], []
        label[i] = len(out)
        while stack:
            j = stack.pop()
            members.append(j)
            new = np.nonzero(adj[j] & (label < 0))[0]
            label[new] = len(out)
            stack.extend(new.tolist())
        out.append(Cluster(xy[members]))
    return [c for c in out if len(c.points) >= min_points]


@dataclass
class Track:
    id: int
    pos: np.ndarray
    born: float
    seen: float
    size: float
    vel: np.ndarray = field(default_factory=lambda: np.zeros(2))
    cov: np.ndarray = field(default_factory=lambda: np.diag([0.04, 0.04, 1.0, 1.0]))
    hits: int = 1
    moving: bool = False
    moved: bool = False   # hat sich irgendwann bewegt
    confirmed: bool = False
    visible: bool = True
    name: str = ""
    marked: bool = False
    points: np.ndarray = field(default_factory=lambda: np.empty((0, 2)))
    trail: deque = field(default_factory=lambda: deque(maxlen=150))
    history: deque = field(default_factory=lambda: deque(maxlen=20))  # (t, Messposition)

    @property
    def label(self) -> str:
        return self.name or f"Objekt {self.id}"

    @property
    def speed(self) -> float:
        return float(np.linalg.norm(self.vel))

    @property
    def status(self) -> str:
        if not self.visible:
            return "verdeckt"
        if self.moving:
            return "bewegt"
        return "steht" if self.moved else "neu, ruhend"


class Tracker:
    """Verfolgt Gruppen über die Zeit (Kalman-Filter mit konstanter Geschwindigkeit)."""

    def __init__(self, gate: float = 0.7, lost_after: float = 1.6, confirm: int = 4):
        self.gate, self.lost_after, self.confirm = gate, lost_after, confirm
        self.tracks: list[Track] = []
        self.events: list[tuple[float, str, Track]] = []
        self._next = 1
        self._t: float | None = None

    def reset(self):
        self.__init__(self.gate, self.lost_after, self.confirm)

    def take_events(self):
        ev, self.events = self.events, []
        return ev

    def update(self, clusters: list[Cluster], t: float) -> list[Track]:
        dt = 0.0 if self._t is None else max(1e-3, min(1.0, t - self._t))
        self._t = t
        f = np.eye(4)
        f[0, 2] = f[1, 3] = dt
        q = np.diag([0.002, 0.002, 0.6 * dt + 1e-4, 0.6 * dt + 1e-4])
        for tr in self.tracks:
            tr.pos = tr.pos + tr.vel * dt
            tr.cov = f @ tr.cov @ f.T + q

        pairs = sorted((float(np.linalg.norm(c.center - tr.pos)), ti, ci)
                       for ti, tr in enumerate(self.tracks) for ci, c in enumerate(clusters))
        used_t, used_c = set(), set()
        for d, ti, ci in pairs:
            if d > self.gate or ti in used_t or ci in used_c:
                continue
            used_t.add(ti)
            used_c.add(ci)
            self._correct(self.tracks[ti], clusters[ci], t)
        for ti, tr in enumerate(self.tracks):
            if ti not in used_t:
                tr.visible = False
                tr.vel = tr.vel * 0.7
        for ci, c in enumerate(clusters):
            if ci not in used_c:
                tr = Track(self._next, c.center, t, t, c.size, points=c.points)
                tr.history.append((t, c.center))
                self._next += 1
                self.tracks.append(tr)

        keep = []
        for tr in self.tracks:
            limit = self.lost_after if tr.confirmed else 0.5
            if t - tr.seen <= limit:
                keep.append(tr)
            elif tr.confirmed:
                self.events.append((t, "verschwunden", tr))
        self.tracks = keep
        return self.visible_tracks()

    def _correct(self, tr: Track, c: Cluster, t: float):
        h = np.zeros((2, 4))
        h[0, 0] = h[1, 1] = 1
        state = np.r_[tr.pos, tr.vel]
        s = h @ tr.cov @ h.T + np.eye(2) * 0.006
        k = tr.cov @ h.T @ np.linalg.inv(s)
        state = state + k @ (c.center - h @ state)
        tr.cov = (np.eye(4) - k @ h) @ tr.cov
        tr.pos, tr.vel = state[:2], state[2:]
        tr.seen, tr.visible, tr.points = t, True, c.points
        tr.size = 0.8 * tr.size + 0.2 * c.size
        tr.hits += 1
        tr.trail.append(tr.pos.copy())
        tr.history.append((t, c.center))
        if not tr.confirmed and tr.hits >= self.confirm:
            tr.confirmed = True
            self.events.append((t, "erschienen", tr))
        self._classify(tr, t)

    def _classify(self, tr: Track, t: float):
        """Bewegt = Verschiebung der Messmittelwerte innerhalb der letzten 1,6 s."""
        recent = [p for ts, p in tr.history if t - ts <= 1.6]
        if len(recent) < 4:
            return
        half = len(recent) // 2
        shift = float(np.linalg.norm(np.mean(recent[half:], axis=0) - np.mean(recent[:half], axis=0)))
        moving = shift > (0.07 if tr.moving else 0.14)
        if moving != tr.moving and tr.confirmed:
            self.events.append((t, "bewegt sich" if moving else "steht still", tr))
        tr.moving = moving
        tr.moved = tr.moved or (moving and tr.confirmed)

    def visible_tracks(self) -> list[Track]:
        return [tr for tr in self.tracks if tr.confirmed]
