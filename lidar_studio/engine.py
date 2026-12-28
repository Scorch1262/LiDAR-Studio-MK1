"""Verbindet Scans mit Raumerfassung und Objekterkennung (ohne Oberfläche, testbar)."""
from __future__ import annotations

import math

import numpy as np

from .detection import Background, Tracker, cluster
from .mapping import GridMap, fan_area, find_walls, room_size
from .scan import Scan

LIVE = "live"                # nur anzeigen
CALIBRATE = "erfassen"       # Sensor steht: leeren Raum lernen
DETECT = "erkennen"          # Sensor steht: bewegte Objekte verfolgen
MAPPING = "kartieren"        # Sensor wird bewegt


class Engine:
    def __init__(self):
        self.offset = 0.0
        self.min_d, self.max_d = 0.15, 12.0
        self.calib_seconds = 6.0
        self.reset()

    def reset(self):
        self.mode = LIVE
        self.background = Background()
        self.map = GridMap()
        self.tracker = Tracker()
        self.walls: list = []
        self.stats: dict = {}
        self.foreground = np.empty((0, 2))
        self.progress = 0.0
        self._t0: float | None = None
        self.map_version = 0

    def start_capture(self):
        """Raum mit stehendem Sensor erfassen; danach beginnt die Erkennung."""
        self.reset()
        self.mode = CALIBRATE

    def start_mapping(self):
        self.reset()
        self.mode = MAPPING

    def stop_mapping(self):
        self.mode = LIVE
        self._analyse(self.map.occupied_points(), self.map.free_area())

    def set_offset(self, degrees: float):
        new = math.radians(degrees)
        if new != self.offset:
            self.offset = new
            self.reset()  # gelernter Raum passt nicht mehr zur Drehung

    def process(self, scan: Scan) -> np.ndarray:
        """Verarbeitet eine Umdrehung und liefert die Punkte in Kartenkoordinaten."""
        scan = scan.filtered(self.min_d, self.max_d)
        self.foreground = np.empty((0, 2))
        if self.mode == CALIBRATE:
            if self._t0 is None:
                self._t0 = scan.t
            self.background.learn(Scan(scan.t, (scan.angles + self.offset) % (2 * math.pi),
                                       scan.dists, scan.quality))
            self.progress = min(1.0, (scan.t - self._t0) / self.calib_seconds)
            if self.progress >= 1.0:
                self._finish_capture()
        elif self.mode == DETECT:
            turned = Scan(scan.t, (scan.angles + self.offset) % (2 * math.pi), scan.dists, scan.quality)
            fg = self.background.foreground(turned)
            self.foreground = turned.xy()[fg]
            self.tracker.update(cluster(self.foreground), scan.t)
        elif self.mode == MAPPING:
            if self.map.add_moving(scan, self.offset):
                self.map_version += 1
        return self._to_map(scan.xy(self.offset))

    def _to_map(self, local: np.ndarray) -> np.ndarray:
        """Sensorpunkte an die Position des Sensors in der Karte verschieben."""
        x, y, th = self.map.pose
        c, s = math.cos(th), math.sin(th)
        return np.column_stack((local[:, 0] * c + local[:, 1] * s + x,
                                -local[:, 0] * s + local[:, 1] * c + y))

    def _finish_capture(self):
        self.background.finish()
        self.mode = DETECT
        self._capture_results()

    def _capture_results(self):
        pts = self.background.points()
        self.map = GridMap()
        if len(pts):
            self.map.fill_from(self.background.dist)
        self.map_version += 1
        self._analyse(pts, fan_area(pts))

    def _analyse(self, pts: np.ndarray, area: float):
        self.walls = find_walls(pts) if len(pts) else []
        w, d = room_size(pts, self.walls)
        self.stats = {"breite": w, "tiefe": d, "flaeche": area, "waende": len(self.walls)}

    # ------------------------------------------------------------ Speichern
    def save_room(self, path: str):
        with open(path, "wb") as f:
            np.savez_compressed(
                f, version=1,
                background=self.background.dist if self.background.ready else np.empty(0),
                log=self.map.log, pose=self.map.pose, path=np.array(self.map.path),
                stats=np.array([self.stats.get(k, 0) for k in ("breite", "tiefe", "flaeche", "waende")]),
                walls=np.array(self.walls).reshape(-1, 2, 2), offset=self.offset)

    def load_room(self, path: str) -> float:
        """Lädt einen Raum; liefert die gespeicherte Sensordrehung in Grad."""
        with np.load(path, allow_pickle=False) as z:
            bg, log = z["background"], z["log"]
            if log.shape != self.map.log.shape:
                raise ValueError("Die Datei passt nicht zu dieser Programmversion.")
            self.reset()
            self.offset = float(z["offset"])
            self.map.log = log.astype(np.float32)
            self.map.pose = z["pose"].astype(float)
            self.map.path = [tuple(p) for p in z["path"].tolist()]
            self.walls = [(w[0], w[1]) for w in z["walls"]]
            s = z["stats"]
            self.stats = {"breite": float(s[0]), "tiefe": float(s[1]), "flaeche": float(s[2]),
                          "waende": int(s[3])}
            if len(bg):
                self.background.set(bg)
                self.mode = DETECT
        self.map_version += 1
        return math.degrees(self.offset)
