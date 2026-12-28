"""Programm-Symbol (im Code gezeichnet): Radarkreise mit Abtaststrahl."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

from .theme import AMBER, BG, TEAL


def make_pixmap(size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 100.0
    p.scale(s, s)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(BG))
    p.drawRoundedRect(QRectF(2, 2, 96, 96), 22, 22)
    c = QPointF(50, 50)
    sweep = QColor(AMBER)
    sweep.setAlpha(70)
    p.setBrush(sweep)
    p.drawPie(QRectF(12, 12, 76, 76), 20 * 16, 60 * 16)
    p.setBrush(Qt.NoBrush)
    ring = QColor(TEAL)
    for r, alpha in ((38, 255), (25, 150), (13, 90)):
        ring.setAlpha(alpha)
        p.setPen(QPen(ring, 3))
        p.drawEllipse(c, r, r)
    a = math.radians(80)
    p.setPen(QPen(QColor(AMBER), 4, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(c, QPointF(50 + 38 * math.cos(a), 50 - 38 * math.sin(a)))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(AMBER))
    p.drawEllipse(c, 6, 6)
    p.drawEllipse(QPointF(70, 34), 5, 5)
    p.end()
    return pm


def make_icon() -> QIcon:
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(make_pixmap(s))
    return ic
