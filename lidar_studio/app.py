"""Hauptfenster und Programmstart."""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDoubleSpinBox,
                               QFileDialog, QFrame, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                               QListWidget, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import APP_NAME, __version__, export, theme
from .engine import CALIBRATE, DETECT, MAPPING, Engine
from .icon import make_icon, make_pixmap
from .sources import BAUDRATES, Recorder, ReplaySource, SerialSource, SimSource, list_ports
from .view import MapView, track_color

DEMO = "demo"
FILE = "datei:"


def _label(text="", name=None, wrap=False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def _button(text, slot=None, accent=False) -> QPushButton:
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    if accent:
        b.setProperty("accent", True)
    if slot:
        b.clicked.connect(lambda *_: slot())
    return b


def _card(title: str) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(8)
    lay.addWidget(_label(title, "kicker"))
    return f, lay


def _row(*widgets) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(8)
    for w in widgets:
        h.addWidget(w)
    return h


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1280, 820)
        self.engine = Engine()
        self.source = None
        self.recorder: Recorder | None = None
        self.log_rows: list[tuple] = []
        self._scan_times: list[float] = []
        self._had_data = False
        self._device = ""
        self._last_table = 0.0
        self.settings = QSettings("LiDAR-Studio", APP_NAME)

        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_header())
        body = QHBoxLayout()
        body.setContentsMargins(14, 14, 14, 10)
        body.setSpacing(14)
        outer.addLayout(body, 1)
        self.view = MapView(self.engine)
        self.view.trackClicked.connect(self.select_track)
        left = QVBoxLayout()
        left.addWidget(self.view, 1)
        left.addLayout(self._build_toolbar())
        body.addLayout(left, 1)
        side = QWidget()
        side.setFixedWidth(360)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(12)
        s.addWidget(self._build_room_card())
        s.addWidget(self._build_object_card(), 3)
        s.addWidget(self._build_log_card(), 2)
        body.addWidget(side)
        self.statusBar().showMessage("Bereit.")
        self.refresh_ports()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(30)
        self.update_ui()

    # ------------------------------------------------------------ Aufbau
    def _build_header(self) -> QFrame:
        f = QFrame()
        f.setObjectName("header")
        h = QHBoxLayout(f)
        h.setContentsMargins(18, 10, 18, 10)
        h.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(make_pixmap(40))
        h.addWidget(logo)
        t = QVBoxLayout()
        t.setSpacing(0)
        t.addWidget(_label("2D-LIDAR-AUSWERTUNG", "kicker"))
        t.addWidget(_label("LiDAR-Studio", "h2"))
        h.addLayout(t)
        h.addStretch(1)
        self.cb_port = QComboBox()
        self.cb_port.setMinimumWidth(240)
        h.addWidget(self.cb_port)
        self.btn_refresh = _button("⟳", self.refresh_ports)
        self.btn_refresh.setToolTip("Anschlüsse neu suchen")
        h.addWidget(self.btn_refresh)
        self.cb_baud = QComboBox()
        for text, value in BAUDRATES:
            self.cb_baud.addItem(text, value)
        i = self.cb_baud.findData(int(self.settings.value("baud", 115200)))
        self.cb_baud.setCurrentIndex(max(0, i))
        h.addWidget(self.cb_baud)
        self.btn_connect = _button("Verbinden", self.toggle_connection, accent=True)
        h.addWidget(self.btn_connect)
        self.btn_record = _button("● Aufzeichnen", self.toggle_recording)
        h.addWidget(self.btn_record)
        h.addWidget(_button("Aufzeichnung öffnen …", self.open_recording))
        return f

    def _build_toolbar(self) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setSpacing(12)
        for text, attr in (("Punkte", "show_points"), ("Karte", "show_map"), ("Wände", "show_walls"),
                           ("Spuren", "show_trails")):
            c = QCheckBox(text)
            c.setChecked(True)
            c.toggled.connect(lambda on, a=attr: (setattr(self.view, a, on), self.view.update()))
            h.addWidget(c)
        self.btn_measure = _button("Messen")
        self.btn_measure.setCheckable(True)
        self.btn_measure.toggled.connect(self.set_measuring)
        h.addWidget(self.btn_measure)
        h.addWidget(_button("Einpassen", lambda: self.view.fit()))
        h.addStretch(1)
        h.addWidget(_label("Reichweite", "muted"))
        self.sp_range = QDoubleSpinBox()
        self.sp_range.setRange(1.0, 25.0)
        self.sp_range.setValue(self.engine.max_d)
        self.sp_range.setSuffix(" m")
        self.sp_range.setDecimals(1)
        self.sp_range.valueChanged.connect(lambda v: setattr(self.engine, "max_d", v))
        h.addWidget(self.sp_range)
        h.addWidget(_label("Drehung", "muted"))
        self.sp_offset = QDoubleSpinBox()
        self.sp_offset.setRange(-180, 180)
        self.sp_offset.setSuffix(" °")
        self.sp_offset.setDecimals(0)
        self.sp_offset.setKeyboardTracking(False)
        self.sp_offset.setToolTip("Dreht die Darstellung. Ein erfasster Raum wird dabei verworfen.")
        self.sp_offset.valueChanged.connect(self.set_offset)
        h.addWidget(self.sp_offset)
        return h

    def _build_room_card(self) -> QFrame:
        card, lay = _card("RAUM")
        self.btn_capture = _button("Raum erfassen (Sensor steht)", self.capture_room, accent=True)
        lay.addWidget(self.btn_capture)
        self.btn_mapping = _button("Kartieren (Sensor bewegen)", self.toggle_mapping)
        lay.addWidget(self.btn_mapping)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        lay.addWidget(self.progress)
        self.lb_stats = _label("", "muted", wrap=True)
        lay.addWidget(self.lb_stats)
        self.lb_mode = _label("", wrap=True)
        lay.addWidget(self.lb_mode)
        btn_export = _button("Exportieren")
        menu = QMenu(btn_export)
        menu.addAction("Grundriss als SVG (1:100) …", lambda: self.export_walls("svg"))
        menu.addAction("Grundriss als DXF …", lambda: self.export_walls("dxf"))
        menu.addAction("Aktuelle Messpunkte als CSV …", self.export_points)
        menu.addAction("Ansicht als PNG …", self.export_png)
        btn_export.setMenu(menu)
        lay.addLayout(_row(_button("Raum laden …", self.load_room), _button("Raum speichern …", self.save_room)))
        lay.addWidget(btn_export)
        return card

    def _build_object_card(self) -> QFrame:
        card, lay = _card("BEWEGTE OBJEKTE")
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Objekt", "Status", "Abstand", "m/s"])
        self.tree.setRootIsDecorated(False)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectRows)
        hd = self.tree.header()
        hd.setStretchLastSection(False)
        hd.setSectionResizeMode(0, QHeaderView.Stretch)
        for i, w in ((1, 92), (2, 66), (3, 40)):
            self.tree.setColumnWidth(i, w)
        self.tree.itemClicked.connect(lambda it, _c: self.select_track(it.data(0, Qt.UserRole)))
        self.tree.itemDoubleClicked.connect(lambda *_: self.rename_track())
        lay.addWidget(self.tree, 1)
        lay.addLayout(_row(_button("Benennen …", self.rename_track), _button("Markieren", self.mark_track)))
        return card

    def _build_log_card(self) -> QFrame:
        card, lay = _card("EREIGNISSE")
        self.log = QListWidget()
        self.log.setStyleSheet("QListWidget { background: transparent; border: none; }")
        lay.addWidget(self.log, 1)
        lay.addLayout(_row(_button("Als CSV speichern …", self.export_events),
                           _button("Leeren", self.clear_log)))
        return card

    # ------------------------------------------------------------ Verbindung
    def refresh_ports(self):
        wanted = self.cb_port.currentData() or self.settings.value("port", DEMO)
        self.cb_port.clear()
        for dev, text in list_ports():
            self.cb_port.addItem(text, dev)
        self.cb_port.addItem("Demo (Simulation, ohne Hardware)", DEMO)
        i = self.cb_port.findData(wanted)
        self.cb_port.setCurrentIndex(i if i >= 0 else 0)

    def toggle_connection(self):
        if self.source:
            self.disconnect_source()
        else:
            self.connect_source()

    def connect_source(self, moving: bool = False):
        choice = self.cb_port.currentData()
        if choice == DEMO:
            src = SimSource(moving_sensor=moving)
        elif choice.startswith(FILE):
            src = ReplaySource(choice[len(FILE):])
        else:
            src = SerialSource(choice, self.cb_baud.currentData())
            self.settings.setValue("port", choice)
            self.settings.setValue("baud", self.cb_baud.currentData())
        self.disconnect_source()
        # Ein geladener Raum bleibt erhalten, ein Raum aus einer früheren Verbindung nicht.
        if self._had_data:
            self.engine.reset()
            self._had_data = False
        self.engine.tracker.reset()
        self.view.selected, self.view.points = None, self.view.points[:0]
        self._scan_times, self._device = [], ""
        self.source = src
        src.start()
        self.update_ui()

    def disconnect_source(self):
        self.stop_recording()
        if self.source:
            self.source.stop()
            self.source = None
        if self.engine.mode in (CALIBRATE, MAPPING):
            if self.engine.mode == MAPPING:
                self.engine.stop_mapping()
            else:
                self.engine.reset()
        self.update_ui()

    def open_recording(self):
        path, _ = QFileDialog.getOpenFileName(self, "Aufzeichnung öffnen", "", "LiDAR-Aufzeichnung (*.lidar)")
        if not path:
            return
        key = FILE + path
        i = self.cb_port.findData(key)
        if i < 0:
            self.cb_port.addItem("Datei: " + os.path.basename(path), key)
            i = self.cb_port.count() - 1
        self.cb_port.setCurrentIndex(i)
        self.connect_source()

    def toggle_recording(self):
        if self.recorder:
            self.stop_recording()
            return
        if not self.source:
            self.statusBar().showMessage("Zum Aufzeichnen zuerst verbinden.")
            return
        path = self._save_path("Aufzeichnung speichern", "scan.lidar", "LiDAR-Aufzeichnung (*.lidar)")
        if path:
            try:
                self.recorder = Recorder(path)
            except OSError as exc:
                self._error(str(exc))
        self.update_ui()

    def stop_recording(self):
        if self.recorder:
            self.recorder.close()
            self.statusBar().showMessage(f"Aufzeichnung gespeichert ({self.recorder.count} Umdrehungen).")
            self.recorder = None
        self.btn_record.setText("● Aufzeichnen")

    # ------------------------------------------------------------ Takt
    def poll(self):
        src = self.source
        if not src:
            return
        while not src.messages.empty():
            kind, text = src.messages.get()
            if kind == "geraet":
                self._device = text
            elif kind == "fehler":
                self.disconnect_source()
                self._error(text)
                return
            else:
                self.statusBar().showMessage(text)
        changed = False
        for _ in range(8):
            if src.scans.empty():
                break
            self.feed(src.scans.get())
            changed = True
        if changed:
            self.after_scans()

    def feed(self, scan):
        self._had_data = True
        if self.recorder:
            try:
                self.recorder.write(scan)
            except OSError as exc:
                self.stop_recording()
                self._error(f"Aufzeichnung abgebrochen: {exc}")
        mode = self.engine.mode
        self.view.points = self.engine.process(scan)
        if mode == CALIBRATE and self.engine.mode == DETECT:
            self.view.fit()
        self._scan_times = (self._scan_times + [scan.t])[-12:]
        if len(self._scan_times) == 1:
            self.view.fit()
        for _t, kind, tr in self.engine.tracker.take_events():
            now = datetime.now().strftime("%H:%M:%S")
            self.log_rows.append((now, tr.label, kind, f"{tr.pos[0]:.2f}", f"{tr.pos[1]:.2f}"))
            self.log.addItem(f"{now}   {tr.label} {kind}")
            if tr.marked:
                self.log.item(self.log.count() - 1).setForeground(QColor(theme.DANGER))
            if self.log.count() > 500:
                self.log.takeItem(0)
            self.log.scrollToBottom()

    def after_scans(self):
        self.view.update()
        self.update_ui()
        t = self._scan_times
        if self._device or len(t) > 2:
            hz = (len(t) - 1) / (t[-1] - t[0]) if len(t) > 1 and t[-1] > t[0] else 0
            info = f"{len(self.view.points)} Punkte · {hz:.1f} Umdrehungen/s"
            self.statusBar().showMessage(f"{self._device} · {info}" if self._device else info)

    def update_ui(self):
        eng = self.engine
        connected = self.source is not None
        self.btn_connect.setText("Trennen" if connected else "Verbinden")
        for w in (self.cb_port, self.cb_baud, self.btn_refresh):
            w.setEnabled(not connected)
        self.btn_record.setText("■ Aufnahme beenden" if self.recorder else "● Aufzeichnen")
        self.btn_mapping.setText("Kartierung beenden" if eng.mode == MAPPING else "Kartieren (Sensor bewegen)")
        self.progress.setValue(int(eng.progress * 100) if eng.mode == CALIBRATE else 0)
        self.progress.setVisible(eng.mode == CALIBRATE)
        s = eng.stats
        if s:
            self.lb_stats.setText(f"Maße ca. {s['breite']:.2f} × {s['tiefe']:.2f} m · Fläche ca. "
                                  f"{s['flaeche']:.1f} m² · {s['waende']} Wandstücke")
        elif eng.mode == MAPPING:
            self.lb_stats.setText(f"{eng.map.scans} Umdrehungen in der Karte · {eng.map.free_area():.1f} m² erfasst")
        else:
            self.lb_stats.setText("Noch kein Raum erfasst.")
        text, color = {
            CALIBRATE: ("Erfassung läuft – Sensor nicht bewegen.", theme.AMBER),
            DETECT: ("Überwachung aktiv – Sensor nicht bewegen.", theme.TEAL),
            MAPPING: ("Kartierung läuft – Sensor langsam und waagerecht bewegen. "
                      "Objekterkennung ist dabei aus.", theme.AMBER),
        }.get(eng.mode, ("Objekterkennung: erst den Raum erfassen.", theme.MUTED))
        self.lb_mode.setText(text)
        self.lb_mode.setStyleSheet(f"color: {color};")
        if time.monotonic() - self._last_table > 0.25 or not connected:
            self._last_table = time.monotonic()
            self.update_table()

    def update_table(self):
        tracks = self.engine.tracker.visible_tracks() if self.engine.mode == DETECT else []
        have = {self.tree.topLevelItem(i).data(0, Qt.UserRole): self.tree.topLevelItem(i)
                for i in range(self.tree.topLevelItemCount())}
        sensor = self.engine.map.pose[:2]
        for tr in tracks:
            it = have.pop(tr.id, None)
            if it is None:
                it = QTreeWidgetItem()
                it.setData(0, Qt.UserRole, tr.id)
                self.tree.addTopLevelItem(it)
            dist = float(((tr.pos - sensor) ** 2).sum() ** 0.5)
            values = (("★ " if tr.marked else "") + tr.label, tr.status, f"{dist:.2f} m",
                      f"{tr.speed:.1f}" if tr.moving else "–")
            for col, v in enumerate(values):
                it.setText(col, v)
            it.setForeground(0, track_color(tr))
            it.setSelected(tr.id == self.view.selected)
        for it in have.values():
            self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(it))

    # ------------------------------------------------------------ Aktionen
    def capture_room(self):
        if not self.source or (isinstance(self.source, SimSource) and self.source.sim.moving_sensor):
            if not self.source and self.cb_port.currentData() != DEMO:
                self.statusBar().showMessage("Zuerst verbinden.")
                return
            self.connect_source()
        self.engine.start_capture()
        self.view.selected = None
        self.update_ui()

    def toggle_mapping(self):
        if self.engine.mode == MAPPING:
            self.engine.stop_mapping()
            # Ohne Kartierung wüsste das Programm nicht mehr, wo der Sensor ist.
            self.disconnect_source()
            self.view.points = self.view.points[:0]
            self.view.fit()
            self.statusBar().showMessage("Kartierung beendet und Sensor getrennt – Karte jetzt speichern "
                                         "oder exportieren, beim nächsten Verbinden wird sie verworfen.")
        else:
            if self.cb_port.currentData() == DEMO:
                self.connect_source(moving=True)
            elif not self.source:
                self.statusBar().showMessage("Zuerst verbinden.")
                return
            self.engine.start_mapping()
        self.view.update()
        self.update_ui()

    def set_offset(self, degrees: float):
        self.engine.set_offset(degrees)
        self.view.update()
        self.update_ui()

    def set_measuring(self, on: bool):
        self.view.measuring = on
        self.view.measure = []
        self.view.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
        if on:
            self.statusBar().showMessage("Messen: zwei Punkte in der Karte anklicken.")
        self.view.update()

    def _selected(self):
        return next((t for t in self.engine.tracker.tracks if t.id == self.view.selected), None)

    def select_track(self, track_id: int):
        self.view.selected = track_id
        self.view.update()
        self.update_table()

    def rename_track(self):
        tr = self._selected()
        if not tr:
            self.statusBar().showMessage("Zuerst ein Objekt in der Karte oder Liste anklicken.")
            return
        name, ok = QInputDialog.getText(self, "Objekt benennen", "Name:", text=tr.name)
        if ok:
            tr.name = name.strip()[:30]
            self.view.update()
            self.update_table()

    def mark_track(self):
        tr = self._selected()
        if not tr:
            self.statusBar().showMessage("Zuerst ein Objekt in der Karte oder Liste anklicken.")
            return
        tr.marked = not tr.marked
        self.view.update()
        self.update_table()

    def clear_log(self):
        self.log.clear()
        self.log_rows = []

    # ------------------------------------------------------------ Dateien
    def _error(self, text: str):
        self.statusBar().showMessage(text)
        QMessageBox.warning(self, APP_NAME, text)

    def _save_path(self, title: str, name: str, flt: str) -> str:
        path, _ = QFileDialog.getSaveFileName(self, title, name, flt)
        return path

    def _write(self, path: str, action):
        if not path:
            return
        try:
            action(path)
            self.statusBar().showMessage(f"Gespeichert: {os.path.basename(path)}")
        except (OSError, ValueError) as exc:
            self._error(str(exc))

    def save_room(self):
        if not self.engine.map.scans:
            self._error("Es wurde noch kein Raum erfasst.")
            return
        self._write(self._save_path("Raum speichern", "raum.npz", "Raum (*.npz)"), self.engine.save_room)

    def load_room(self):
        path, _ = QFileDialog.getOpenFileName(self, "Raum laden", "", "Raum (*.npz)")
        if not path:
            return
        try:
            degrees = self.engine.load_room(path)
        except Exception as exc:  # fremde oder beschädigte Datei
            self._error(f"Raum konnte nicht geladen werden: {exc}")
            return
        self.sp_offset.blockSignals(True)
        self.sp_offset.setValue(degrees)
        self.sp_offset.blockSignals(False)
        self._had_data = False
        self.view.fit()
        self.update_ui()

    def export_walls(self, kind: str):
        try:
            text = (export.walls_svg if kind == "svg" else export.walls_dxf)(self.engine.walls)
        except ValueError as exc:
            self._error(str(exc))
            return
        path = self._save_path("Grundriss speichern", f"grundriss.{kind}", f"{kind.upper()} (*.{kind})")

        def write(p):
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)

        self._write(path, write)

    def export_points(self):
        pts = self.view.points.copy()
        self._write(self._save_path("Messpunkte speichern", "punkte.csv", "CSV (*.csv)"),
                    lambda p: export.write_points_csv(p, pts))

    def export_png(self):
        img = self.view.grab()

        def write(p):
            if not img.save(p, "PNG"):
                raise OSError("Bild konnte nicht gespeichert werden.")

        self._write(self._save_path("Ansicht speichern", "ansicht.png", "PNG (*.png)"), write)

    def export_events(self):
        rows = list(self.log_rows)
        self._write(self._save_path("Ereignisse speichern", "ereignisse.csv", "CSV (*.csv)"),
                    lambda p: export.write_events_csv(p, rows))

    def closeEvent(self, e):
        self.disconnect_source()
        super().closeEvent(e)


def selftest(app: QApplication) -> int:
    """Prüft die gebaute Anwendung ohne Hardware (für GitHub Actions)."""
    from .sim import Simulator

    win = MainWindow()
    win.show()
    sim = Simulator()
    win.engine.start_capture()
    for _ in range(int(20 * sim.rate)):
        win.feed(sim.next_scan())
    win.after_scans()
    app.processEvents()
    ok = win.engine.mode == DETECT and len(win.engine.walls) > 3 and bool(win.engine.tracker.visible_tracks())
    ok = ok and not win.grab().isNull()
    list_ports()  # pyserial muss mit eingepackt sein
    ok = ok and "serial" in sys.modules
    win.close()
    return 0 if ok else 1


def main() -> int:
    test = "--selbsttest" in sys.argv
    if test:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.STYLE)
    app.setWindowIcon(make_icon())
    if test:
        return selftest(app)
    win = MainWindow()
    win.show()
    return app.exec()
