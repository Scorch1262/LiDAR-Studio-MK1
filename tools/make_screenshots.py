"""Erzeugt die Bilder für die README aus der Simulation (keine echten Daten)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402

from lidar_studio import theme  # noqa: E402
from lidar_studio.app import DEMO, MainWindow  # noqa: E402
from lidar_studio.sim import Simulator  # noqa: E402


def main():
    app = QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(theme.STYLE)
    out = os.path.join(ROOT, "docs", "images")
    os.makedirs(out, exist_ok=True)

    def window():
        w = MainWindow()
        # Keine Anschlussnamen des Build-Rechners in den Bildern
        w.cb_port.clear()
        w.cb_port.addItem("Demo (Simulation, ohne Hardware)", DEMO)
        w.resize(1360, 860)
        w.show()
        app.processEvents()
        return w

    def shot(w, name):
        w._last_table = 0
        w.after_scans()
        app.processEvents()
        w.grab().save(os.path.join(out, name))

    def run(w, sim, seconds):
        for _ in range(int(seconds * sim.rate)):
            w.feed(sim.next_scan())

    w, sim = window(), Simulator()
    run(w, sim, 1)
    w.view.fit()
    shot(w, "1-live.png")
    w.engine.start_capture()
    run(w, sim, 6.5)
    shot(w, "2-raum.png")
    run(w, sim, 9)
    tracks = w.engine.tracker.visible_tracks()
    if tracks:
        tracks[0].name, tracks[0].marked = "Person A", True
        w.view.selected = tracks[0].id
    run(w, sim, 2.5)
    shot(w, "3-objekte.png")

    w, sim = window(), Simulator(moving_sensor=True)
    w.engine.start_mapping()
    run(w, sim, 32)
    w.engine.stop_mapping()
    w.view.fit()
    shot(w, "4-kartierung.png")


if __name__ == "__main__":
    main()
