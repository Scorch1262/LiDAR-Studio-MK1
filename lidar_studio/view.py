"""Kartenansicht: Karte, Wände, Messpunkte, Objekte, Messen. Ziehen = verschieben, Rad = zoomen."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from . import mapping, theme
from .engine import CALIBRATE, DETECT, Engine

STATUS_COLOR = {"bewegt": theme.AMBER, "steht": "#4f8cf0", "neu, ruhend": "#9a6bf0", "verdeckt": theme.MUTED}


def track_color(tr) -> QColor:
    return QColor(theme.DANGER if tr.marked else STATUS_COLOR[tr.status])


class MapView(QWidget):
    trackClicked = Signal(int)

    def __init__(self, engine: Engine):
        super().__init__()
        self.engine = engine
        self.points = np.empty((0, 2))
        self.selected: int | None = None
        self.show_points = self.show_map = self.show_walls = self.show_trails = True
        self.measuring = False
        self.measure: list[np.ndarray] = []
        self.scale = 90.0                  # Pixel je Meter
        self.center = np.array([0.0, 0.0])
        self._press: QPointF | None = None
        self._dragged = False
        self._map_img: QImage | None = None
        self._map_version = -1
        self.setMinimumSize(420, 380)

    # ------------------------------------------------------------ Koordinaten
    def to_px(self, p) -> QPointF:
        return QPointF(self.width() / 2 + (p[0] - self.center[0]) * self.scale,
                       self.height() / 2 - (p[1] - self.center[1]) * self.scale)

    def to_world(self, q: QPointF) -> np.ndarray:
        return np.array([(q.x() - self.width() / 2) / self.scale + self.center[0],
                         -(q.y() - self.height() / 2) / self.scale + self.center[1]])

    def fit(self):
        """Ansicht auf Raum bzw. Messpunkte einpassen."""
        parts = [p for w in self.engine.walls for p in w] + list(self.points) + [(0.0, 0.0)]
        a = np.array(parts)
        lo, hi = a.min(axis=0), a.max(axis=0)
        span = np.maximum(hi - lo, 1.0)
        self.center = (lo + hi) / 2
        self.scale = float(min(self.width() / span[0], self.height() / span[1]) * 0.88)
        self.update()

    # ------------------------------------------------------------ Bedienung
    def wheelEvent(self, e):
        before = self.to_world(e.position())
        self.scale = min(800.0, max(15.0, self.scale * 1.0015 ** e.angleDelta().y()))
        self.center += before - self.to_world(e.position())
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press, self._dragged = e.position(), False

    def mouseMoveEvent(self, e):
        if self._press is None:
            return
        d = e.position() - self._press
        if self._dragged or d.manhattanLength() > 4:
            self._dragged = True
            self.center -= np.array([d.x(), -d.y()]) / self.scale
            self._press = e.position()
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self._press is None:
            return
        self._press = None
        if self._dragged:
            return
        pos = self.to_world(e.position())
        if self.measuring:
            if len(self.measure) >= 2:
                self.measure = []
            self.measure.append(pos)
        else:
            hits = [(np.linalg.norm(t.pos - pos), t.id) for t in self.engine.tracker.visible_tracks()]
            if hits and min(hits)[0] < max(0.35, 16 / self.scale):
                self.trackClicked.emit(min(hits)[1])
        self.update()

    # ------------------------------------------------------------ Zeichnen
    def _map_image(self) -> QImage:
        if self._map_version != self.engine.map_version:
            log = self.engine.map.log[::-1]  # Bildzeile 0 = größtes y
            img = np.zeros(log.shape, dtype=np.uint32)
            img[log < -0.2] = 0xFF121B22
            img[log > 0.5] = 0xFF6E7C8C
            self._map_img = QImage(img.data, mapping.N, mapping.N, 4 * mapping.N,
                                   QImage.Format_ARGB32).copy()
            self._map_version = self.engine.map_version
        return self._map_img

    def _text(self, p: QPainter, pos: QPointF, text: str, color, center=True):
        fm = p.fontMetrics()
        r = QRectF(fm.boundingRect(text)).adjusted(-5, -2, 5, 2)
        r.moveCenter(pos) if center else r.moveTopLeft(pos)
        bg = QColor(theme.BG)
        bg.setAlpha(210)
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, 3, 3)
        p.setPen(QColor(color))
        p.drawText(r, Qt.AlignCenter, text)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        eng = self.engine
        if self.show_map and eng.map.scans:
            tl = self.to_px((-mapping.HALF, mapping.HALF))
            size = 2 * mapping.HALF * self.scale
            p.drawImage(QRectF(tl.x(), tl.y(), size, size), self._map_image())
        p.setRenderHint(QPainter.Antialiasing)
        font = QFont(p.font())
        font.setPixelSize(11)
        p.setFont(font)

        sensor = eng.map.pose[:2]
        origin = self.to_px(sensor)
        for r in range(1, int(eng.max_d) + 1):
            p.setPen(QPen(QColor(theme.BORDER), 1, Qt.DotLine))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(origin, r * self.scale, r * self.scale)
            p.setPen(QColor(theme.MUTED))
            p.drawText(origin + QPointF(4, -r * self.scale - 3), f"{r} m")

        if self.show_walls and eng.walls:
            for a, b in eng.walls:
                p.setPen(QPen(QColor(theme.TEXT), 2.5, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(self.to_px(a), self.to_px(b))
        if len(eng.map.path) > 1:
            p.setPen(QPen(QColor(theme.AMBER), 1.5, Qt.DashLine))
            p.drawPolyline(QPolygonF([self.to_px(q) for q in eng.map.path]))

        if self.show_points and len(self.points):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.TEAL))
            for q in self.points:
                p.drawEllipse(self.to_px(q), 1.8, 1.8)
            p.setBrush(QColor(theme.AMBER))
            for q in eng.foreground:
                p.drawEllipse(self.to_px(q), 2.6, 2.6)

        if self.show_walls:
            for a, b in eng.walls:
                length = float(np.linalg.norm(b - a))
                if length * self.scale > 70:
                    mid = (self.to_px(a) + self.to_px(b)) / 2
                    self._text(p, mid, f"{length:.2f} m", theme.TEAL)

        if eng.mode == DETECT:
            for tr in eng.tracker.visible_tracks():
                self._draw_track(p, tr)

        # Sensor
        th = float(eng.map.pose[2]) + eng.offset
        fwd = np.array([math.sin(th), math.cos(th)])
        side = np.array([fwd[1], -fwd[0]])
        s = 11 / self.scale
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.AMBER))
        p.drawPolygon(QPolygonF([self.to_px(sensor + fwd * s * 1.4), self.to_px(sensor - fwd * s + side * s),
                                 self.to_px(sensor - fwd * s - side * s)]))

        if self.measure:
            pts = [self.to_px(q) for q in self.measure]
            p.setPen(QPen(QColor("#ffffff"), 1.5, Qt.DashLine))
            p.setBrush(QColor("#ffffff"))
            for q in pts:
                p.drawEllipse(q, 3, 3)
            if len(pts) == 2:
                p.drawLine(pts[0], pts[1])
                d = float(np.linalg.norm(self.measure[1] - self.measure[0]))
                self._text(p, (pts[0] + pts[1]) / 2, f"{d:.3f} m", "#ffffff")

        if eng.mode == CALIBRATE:
            self._text(p, QPointF(self.width() / 2, 26),
                       f"Raum wird erfasst … {eng.progress:.0%} – bitte aus dem Messbereich gehen", theme.AMBER)
        elif eng.mode == "kartieren" and eng.map.lost:
            self._text(p, QPointF(self.width() / 2, 26),
                       "Position unsicher – Sensor langsamer bewegen oder ein Stück zurück", theme.DANGER)
        elif not len(self.points) and not eng.walls:
            self._text(p, QPointF(self.width() / 2, self.height() / 2 - 40),
                       "Anschluss oder „Demo“ wählen und auf Verbinden klicken", theme.MUTED)

    def _draw_track(self, p: QPainter, tr):
        col = track_color(tr)
        if self.show_trails and len(tr.trail) > 1:
            pts = list(tr.trail)
            for i in range(1, len(pts)):
                c = QColor(col)
                c.setAlpha(int(30 + 190 * i / len(pts)))
                p.setPen(QPen(c, 2))
                p.drawLine(self.to_px(pts[i - 1]), self.to_px(pts[i]))
        center = self.to_px(tr.pos)
        r = max(13.0, (tr.size / 2 + 0.1) * self.scale)
        fill = QColor(col)
        fill.setAlpha(45)
        p.setBrush(fill)
        p.setPen(QPen(col, 3 if tr.id == self.selected or tr.marked else 1.6,
                      Qt.SolidLine if tr.visible else Qt.DashLine))
        p.drawEllipse(center, r, r)
        if tr.id == self.selected:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#ffffff"), 1, Qt.DashLine))
            p.drawRect(QRectF(center.x() - r - 5, center.y() - r - 5, 2 * r + 10, 2 * r + 10))
        if tr.moving and tr.speed > 0.1:
            end = self.to_px(tr.pos + tr.vel * 0.9)
            p.setPen(QPen(col, 2))
            p.drawLine(center, end)
            p.setBrush(col)
            p.drawEllipse(end, 3, 3)
        speed = f" · {tr.speed:.1f} m/s" if tr.moving else ""
        self._text(p, center + QPointF(0, -r - 12), f"{tr.label}{speed}", col.name())
