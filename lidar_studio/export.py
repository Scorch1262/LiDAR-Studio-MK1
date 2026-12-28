"""Export: Grundriss als SVG und DXF, Messpunkte und Ereignisse als CSV."""
from __future__ import annotations

import csv


def walls_svg(walls) -> str:
    """Maßstäblicher Grundriss: 1 SVG-Einheit = 1 cm."""
    if not walls:
        raise ValueError("Es wurden noch keine Wände erkannt.")
    pts = [p for w in walls for p in w]
    x0, x1 = min(p[0] for p in pts) - 0.5, max(p[0] for p in pts) + 0.5
    y0, y1 = min(p[1] for p in pts) - 0.5, max(p[1] for p in pts) + 0.5
    w, h = (x1 - x0) * 100, (y1 - y0) * 100
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w / 10:.1f}mm" height="{h / 10:.1f}mm" '
           f'viewBox="0 0 {w:.1f} {h:.1f}">',
           "<!-- Maßstab 1:100 -->", '<rect width="100%" height="100%" fill="#fff"/>']
    for a, b in walls:
        ax, ay = (a[0] - x0) * 100, (y1 - a[1]) * 100
        bx, by = (b[0] - x0) * 100, (y1 - b[1]) * 100
        length = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
        out.append(f'<line x1="{ax:.1f}" y1="{ay:.1f}" x2="{bx:.1f}" y2="{by:.1f}" stroke="#000" stroke-width="4"/>')
        out.append(f'<text x="{(ax + bx) / 2:.1f}" y="{(ay + by) / 2 - 6:.1f}" font-family="Arial" font-size="12" '
                   f'fill="#06c" text-anchor="middle">{length:.2f} m</text>')
    sx, sy = -x0 * 100, y1 * 100
    out.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="6" fill="#e80"/>')
    out.append("</svg>")
    return "\n".join(out)


def walls_dxf(walls) -> str:
    """Einfaches DXF (R12) mit Linien in Millimetern - für CAD-Programme."""
    if not walls:
        raise ValueError("Es wurden noch keine Wände erkannt.")
    out = ["0", "SECTION", "2", "ENTITIES"]
    for a, b in walls:
        out += ["0", "LINE", "8", "WAENDE",
                "10", f"{a[0] * 1000:.1f}", "20", f"{a[1] * 1000:.1f}", "30", "0.0",
                "11", f"{b[0] * 1000:.1f}", "21", f"{b[1] * 1000:.1f}", "31", "0.0"]
    out += ["0", "ENDSEC", "0", "EOF"]
    return "\n".join(out) + "\n"


def write_points_csv(path: str, xy):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["x_m", "y_m"])
        for x, y in xy:
            w.writerow([f"{x:.3f}".replace(".", ","), f"{y:.3f}".replace(".", ",")])


def write_events_csv(path: str, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Zeit", "Objekt", "Ereignis", "x_m", "y_m"])
        for row in rows:
            cells = [str(c) for c in row]
            # Freitext-Namen dürfen in Excel nicht als Formel gelten
            w.writerow([("'" + c) if c[:1] in "=+@" else c for c in cells])
