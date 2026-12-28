"""Rauchtest der Oberfläche: echter Demo-Betrieb mit Threads."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from lidar_studio.app import DEMO, MainWindow  # noqa: E402

app = QApplication([])
win = MainWindow()
win.show()
win.cb_port.setCurrentIndex(win.cb_port.findData(DEMO))
result = {}


def check_capture():
    result["capture"] = win.engine.mode == "erkennen" and bool(win.engine.walls)
    win.toggle_mapping()


def check_mapping():
    result["mapping"] = win.engine.mode == "kartieren" and win.engine.map.scans > 5
    win.toggle_mapping()
    win.close()
    app.quit()


win.capture_room()
QTimer.singleShot(8000, check_capture)
QTimer.singleShot(12000, check_mapping)
app.exec()
print(result)
sys.exit(0 if result.get("capture") and result.get("mapping") else 1)
