"""AnchorLab desktop workspace."""

from copy import deepcopy
import json
import math
from pathlib import Path
from threading import Event

import numpy as np
from PySide6.QtCore import (
    Qt,
    QObject,
    QRunnable,
    QThreadPool,
    Signal,
    QTimer,
    QLocale,
    QPointF,
)
from PySide6.QtGui import (
    QKeySequence,
    QShortcut,
    QPixmap,
    QPainter,
    QColor,
    QIcon,
    QPen,
)
from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QApplication,
    QLabel,
    QHBoxLayout,
    QVBoxLayout,
    QFrame,
    QPushButton,
    QComboBox,
    QDoubleSpinBox,
    QCheckBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QStackedWidget,
    QScrollArea,
    QSlider,
    QFileDialog,
    QMessageBox,
    QSizePolicy,
    QAbstractSpinBox,
)

from .charts import Map, Scale, num
from .surface import Surface
from .model import (
    inside,
    hull,
    zone_stats,
    warning,
    example,
    stats,
    calc_grid,
    scale_bounds,
    direct,
    ellipse,
)
from .storage import load_project, save_project, export_run

STYLE = """
QWidget { font-family: 'Malgun Gothic'; font-size:13px; color:#183449; }
QMainWindow, QWidget#base {background:#eaf0f5;}
QFrame#head { background:#112c42; }
QLabel#brand {color:white;font-family:'Segoe UI';font-size:23px;font-weight:700;}
QLabel#mark {color:#7be2d6; font-family:'Segoe UI';font-size:12px;font-weight:700;}
QLabel#filename {color:#c1d5e3;font-size:12px;}
QWidget#side, QScrollArea, QScrollArea>QWidget>QWidget {background:#f8fafc;border:0;}
QFrame#paper {background:white; border:1px solid #d3dfe8; border-radius:9px;}
QFrame#ruler {background:#dde6ee;max-height:1px;}
QLabel#heading {font-size:14px;font-weight:700;color:#152e46;}
QLabel#quiet {font-size:12px;color:#4c657c;}
QLabel#value {font-family:'Segoe UI';font-size:19px;font-weight:600;color:#143851;}
QLabel#live {color:#006e65;background:#dff4ef;padding:4px 9px;font-weight:700;border-radius:5px;font-size:12px;}
QPushButton {background:#ffffff;border:1px solid #c7d6e0;padding:5px 10px;min-height:18px;border-radius:5px;font-weight:600;}
QPushButton:hover {background:#e8f3f7;border-color:#7fadb5;}
QPushButton:pressed,QPushButton:checked {background:#153d55;color:white;border-color:#153d55;}
QPushButton#file {background:#203f56;color:white;border-color:#416075;}
QPushButton#file:hover {background:#375b73;}
QPushButton#export {background:#22baa5;color:#092c36;border-color:#22baa5;}
QPushButton#export:hover {background:#65d7c7;}
QPushButton:disabled, QPushButton#export:disabled {color:#91a6b3;background:#e0e8ef;border-color:#dae2e9;}
QPushButton#small {font-size:12px;padding:3px 8px;min-height:18px;}
QDoubleSpinBox,QComboBox {background:white;border:1px solid #c8d6e1;border-radius:4px;padding:4px 5px;min-height:19px;selection-background-color:#0e7e82;}
QDoubleSpinBox:focus,QComboBox:focus {border:1px solid #0c968e;}
QComboBox QAbstractItemView {background:white;color:#163a51;selection-background-color:#cfebe7;selection-color:#10344c;}
QTableWidget {border:1px solid #d7e1ea; background:white;gridline-color:#e5ebf1;selection-color:#073f54;selection-background-color:#ccece8;font-family:'Segoe UI';font-size:13px;}
QHeaderView::section {background:#e9eff5; color:#3b566b;border:0px; padding:4px;font-weight:600;font-size:12px;}
QCheckBox {spacing:6px;}
QCheckBox::indicator {width:14px;height:14px;}
QScrollBar:vertical {background:#eaf0f4; width:9px;}
QScrollBar::handle:vertical {background:#b4c5d3;border-radius:4px;min-height:23px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0px;}
QSlider::groove:horizontal {height:4px;background:#cad7e3;border-radius:2px;}
QSlider::sub-page:horizontal {background:#119083;border-radius:2px;}
QSlider::handle:horizontal {background:#0e776f;width:13px;margin:-5px 0;border-radius:6px;}
"""


def widget(name="paper"):
    obj = QFrame()
    obj.setObjectName(name)
    return obj


def label(s, kind=""):
    t = QLabel(s)
    t.setTextFormat(Qt.TextFormat.PlainText)
    t.setObjectName(kind)
    return t


def btn(s, fn, kind="", tip="", check=False):
    b = QPushButton(s)
    b.setCheckable(check)
    b.setObjectName(kind)
    b.clicked.connect(lambda checked=False: fn())
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    return b


def layout(parent=None, horiz=False, pad=0, gap=7):
    a = QHBoxLayout(parent) if horiz else QVBoxLayout(parent)
    a.setContentsMargins(pad, pad, pad, pad)
    a.setSpacing(gap)
    return a


def row(*items, gap=6):
    l = layout(horiz=True, gap=gap)
    for el in items:
        if el is None:
            l.addStretch()
        elif isinstance(el, int):
            l.addSpacing(el)
        else:
            l.addWidget(el)
    return l


class Spin(QDoubleSpinBox):
    def __init__(self, minimum, maximum, decimals=4, interval=0.01):
        super().__init__()
        self.setLocale(QLocale.c())
        self.setDecimals(decimals)
        self.setRange(minimum, maximum)
        self.setStepType(QAbstractSpinBox.StepType.DefaultStepType)
        self.setSingleStep(interval)
        self.setKeyboardTracking(False)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setMinimumWidth(64)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


class Relay(QObject):
    ready = Signal(int, object, object)


class Worker(QRunnable):
    def __init__(self, seq, project, cancel, relay):
        super().__init__()
        self.seq, self.project, self.cancel, self.relay = seq, project, cancel, relay

    def run(self):
        data = []
        errors = []
        for i in range(2):
            if self.cancel.is_set():
                return
            try:
                result = calc_grid(self.project, i, self.cancel.is_set)
                errors.append("")
            except Exception as exc:
                result = None
                errors.append(str(exc))
            data.append(result)
        if not self.cancel.is_set():
            self.relay.ready.emit(self.seq, data, errors)


def logo():
    pm = QPixmap(72, 72)
    pm.fill(QColor("#112c42"))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pts = [QPointF(12, 16), QPointF(58, 12), QPointF(60, 55), QPointF(17, 60)]
    p.setPen(QPen(QColor("#60daca"), 4))
    for i, v in enumerate(pts):
        p.drawLine(v, pts[(i + 1) % 4])
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ecfbfc"))
    for v in pts:
        p.drawEllipse(v, 6, 6)
    p.setBrush(QColor("#39d5b7"))
    p.drawEllipse(QPointF(36, 36), 9, 9)
    p.end()
    return pm


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AnchorLab  ·  TDoA 위치 오차 분석")
        self.setWindowIcon(QIcon(logo()))
        self.setStyleSheet(STYLE)
        self.setMinimumSize(1010, 620)
        self.resize(1360, 900)
        self.project = example()
        self.path = None
        self.dirty = False
        self.history = []
        self.guarded = True
        self.view = 0
        self.results = [None, None]
        self.errors = ["", ""]
        self.seq = 0
        self.cancel = Event()
        self.busy = False
        self.closing = False
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.relay = Relay(self)
        self.relay.ready.connect(self.accept_result)
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.start_job)
        self.statusTimer = QTimer(self)
        self.statusTimer.setSingleShot(True)
        self.statusTimer.timeout.connect(self.status_text)
        base = widget("base")
        self.setCentralWidget(base)
        shell = layout(base, gap=0)
        head = widget("head")
        top = layout(head, True, 0, 9)
        top.setContentsMargins(16, 10, 17, 10)
        icon = QLabel()
        icon.setPixmap(
            logo().scaledToWidth(32, Qt.TransformationMode.SmoothTransformation)
        )
        top.addWidget(icon)
        top.addWidget(label("AnchorLab", "brand"))
        top.addWidget(label("   1.0", "mark"))
        self.fname = label("", "filename")
        top.addSpacing(18)
        top.addWidget(self.fname, 1)
        self.design_btn = btn(
            "배치 설계",
            self.open_design,
            "export",
            "영역과 제약에 맞는 배치를 탐색하고 고장·설치 오차를 비교합니다.",
        )
        self.trial_btn = btn(
            "측위 알고리즘 비교",
            self.open_trials,
            "export",
            "같은 관측으로 WLS · GN · LM 모의시험",
        )
        self.export_btn = btn("결과 내보내기", self.export, "export")
        for b in (
            btn("새 프로젝트", self.new, "file"),
            btn("열기", self.open_dialog, "file", "Ctrl+O"),
            btn("저장", self.save, "file", "Ctrl+S"),
            btn("다른 이름으로", lambda: self.save(True), "file"),
            self.export_btn,
            self.trial_btn,
            self.design_btn,
            btn(
                "절대거리 연구실",
                self.open_research,
                "export",
                "정사각형 오차 역전 · 단면 · 거리 로그",
            ),
        ):
            top.addWidget(b)
        shell.addWidget(head)
        workspace = layout(horiz=True, gap=0)
        shell.addLayout(workspace, 1)
        self.left = QScrollArea()
        self.left.setWidgetResizable(True)
        self.left.setFixedWidth(332)
        self.left.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        side = widget("side")
        self.left.setWidget(side)
        workspace.addWidget(self.left)
        aside = layout(side, pad=15, gap=10)
        self.build_side(aside)
        main = layout(pad=12, gap=9)
        workspace.addLayout(main, 1)
        self.build_chart(main)
        aside.addWidget(self.polar.side)
        aside.addStretch()
        self.notice = label("", "quiet")
        self.notice.setMinimumWidth(0)
        self.notice.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.limit = label("국소 선형 예측  ·  실측 미검증", "quiet")
        main.addLayout(row(self.notice, self.limit))
        for key, fn in [
            ("Ctrl+O", self.open_dialog),
            ("Ctrl+S", self.save),
            ("Ctrl+Z", self.undo),
            ("Ctrl+Shift+S", lambda: self.save(True)),
            ("Ctrl+N", self.new),
        ]:
            QShortcut(QKeySequence(key), self, activated=fn)
        self.guarded = False
        self.sync()
        self.request(0)
        self.change_view(0)

    def build_side(self, a):
        self.revert = btn("실행 취소", self.undo, "small", "Ctrl+Z")
        a.addLayout(row(label("앵커 배치", "heading"), None, self.revert))
        self.ab = [
            btn("배치 " + s, lambda j=i: self.switch(j), check=True)
            for i, s in enumerate("AB")
        ]
        a.addLayout(
            row(*self.ab, btn("복제 →", self.clone, tip="선택 배치를 다른 배치에 복사"))
        )
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["ID", "X", "Y", "Z", "σ"])
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.horizontalHeader().setMinimumSectionSize(38)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(31)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setToolTip(
            "ID의 체크로 활성화 · 좌표와 σ는 m 단위 · 셀을 더블클릭해 편집"
        )
        self.table.itemChanged.connect(self.table_changed)
        a.addWidget(self.table)
        a.addLayout(
            row(
                label("좌표 단위 m", "quiet"),
                None,
                btn("+ 추가", self.add_anchor, "small"),
                btn("선택 삭제", self.remove_anchor, "small"),
            )
        )
        a.addWidget(widget("ruler"))
        a.addWidget(label("측정 조건", "heading"))
        self.fields = {}
        self.noise = QComboBox()
        self.noise.addItems(["공통 표준편차", "앵커별 표준편차", "거리 비례"])
        self.noise.currentIndexChanged.connect(self.change_noise)

        def field(s, w):
            l = row(label(s, "quiet"), w)
            l.setStretch(0, 1)
            l.setStretch(1, 1)
            a.addLayout(l)

        field("오차 모델", self.noise)

        def add(s, k, low, high, dp, inc):
            t = Spin(low, high, dp, inc)
            self.fields[k] = t
            t.valueChanged.connect(lambda val: self.change(k, val))
            field(s, t)

        add("표준편차 σ (m)", "sigma", 0.000001, 1000, 6, 0.0005)
        add("거리 비율 (%)", "rate", 0.000001, 100, 6, 0.01)
        add("태그 높이 (m)", "tag_z", -100, 100, 4, 0.1)
        a.addWidget(widget("ruler"))
        self.grid_controls = QWidget()
        a.addWidget(self.grid_controls)
        a = layout(self.grid_controls, gap=10)
        a.addWidget(label("평가 영역", "heading"))
        add("X, Y 범위 ± (m)", "radius", 0.1, 100, 4, 0.1)
        self.radius_slider = QSlider(Qt.Orientation.Horizontal)
        self.radius_slider.setRange(-1000, 2000)
        self.radius_slider.valueChanged.connect(
            lambda z: self.set_radius(10 ** (z / 1000))
        )
        a.addWidget(self.radius_slider)
        add("목표 격자 간격 (m)", "step", 0.0001, 100, 4, 0.005)
        add("목표 RMSE (m)", "threshold", 0, 10000, 5, 0.01)
        self.rmse_cap = Spin(0, 1e9, 6, 0.1)
        self.rmse_cap.setSpecialValueText("자동")
        self.rmse_cap.setToolTip("0은 자동입니다. 상한 이상은 같은 색과 높이로 표시하며 통계와 원본 값은 유지합니다.")
        self.rmse_cap.valueChanged.connect(self.render)
        field("표시 상한 RMSE (m)", self.rmse_cap)
        self.cut = [Spin(0, 1000, 3, 0.1) for i in range(2)]
        for i, s in enumerate(self.cut):
            s.valueChanged.connect(lambda val, j=i: self.exclude(j, val))
        a.addWidget(label("중앙 제외 영역   ·   너비 × 길이 (m)", "quiet"))
        a.addLayout(row(self.cut[0], label("×"), self.cut[1]))
        a.addWidget(widget("ruler"))
        a.addWidget(label("직접 조회   ·   X, Y (m)", "heading"))
        self.coord = [Spin(-1000, 1000, 6, 0.01) for i in range(2)]
        for w in self.coord:
            w.editingFinished.connect(self.query)
        a.addLayout(row(*self.coord, btn("중심", lambda: self.pick(0.0, 0.0), "small")))
        self.circle = QCheckBox("95% 오차 타원 표시")
        self.circle.setChecked(True)
        self.circle.toggled.connect(self.inspect)
        a.addWidget(self.circle)
        self.detail = label("", "quiet")
        self.detail.setWordWrap(True)
        a.addWidget(self.detail)

    def build_chart(self, main):
        self.side_by_side = QCheckBox("A/B 나란히")
        self.side_by_side.setToolTip("배치 A와 B를 공통 눈금으로 표시하고 두 시점을 동기화합니다.")
        self.side_by_side.toggled.connect(self.toggle_comparison)
        self.tabs = {
            0: btn("2D 지도", lambda: self.change_view(2 if self.side_by_side.isChecked() else 0), check=True),
            1: btn("3D 곡면", lambda: self.change_view(1), check=True),
            3: btn("방위각", lambda: self.change_view(3), check=True),
        }
        self.hide_pointer = QCheckBox("선택 표시 숨김")
        self.hide_pointer.setToolTip("그래프의 선택점, 오차 타원과 좌표 팝업을 숨깁니다. 마우스 커서는 그대로 보입니다.")
        self.hide_pointer.toggled.connect(self.toggle_pointer)
        self.metric_key = QComboBox()
        self.metric_key.addItems(["RMSE (m)", "GDOP (×)"])
        self.log = QCheckBox("로그 척도")
        self.log.setChecked(True)
        self.polar_log = False
        self.map_log = True
        self.live = label("계산 중", "live")
        self.lock_scale = QCheckBox("범례 고정")
        self.lock_scale.setToolTip(
            "현재 범위를 유지합니다. 범위 밖 값은 양 끝색으로 표시합니다."
        )
        self.lock_scale.toggled.connect(self.render)
        self.limits_cache = {}
        self.diff = QCheckBox("A−B 지도")
        self.diff.setToolTip(
            "두 배치가 모두 유효한 셀에서 A−B를 선형 척도로 표시합니다."
        )
        self.diff.toggled.connect(self.render)
        self.stop_btn = btn("계산 취소", self.stop_or_retry, "small")
        self.stop_btn.hide()
        main.addLayout(
            row(
                *self.tabs.values(),
                self.side_by_side,
                None,
                self.metric_key,
                self.log,
                self.lock_scale,
                btn("시점 초기화", self.reset_view),
            )
        )
        card = widget()
        main.addWidget(card, 1)
        box = layout(card, pad=10, gap=3)
        self.gridinfo = label("", "heading")
        self.height_text = label("높이 ×1", "quiet")
        self.z = QSlider(Qt.Orientation.Horizontal)
        self.z.setRange(10, 180)
        self.z.setValue(100)
        self.z.setFixedWidth(95)
        self.z.valueChanged.connect(self.height_change)
        box.addLayout(
            row(
                self.gridinfo,
                None,
                self.diff,
                self.hide_pointer,
                self.height_text,
                self.z,
                8,
                self.stop_btn,
                self.live,
            )
        )
        self.stack = QStackedWidget()
        box.addWidget(self.stack, 1)
        self.map = Map()
        self.surface = Surface()
        self.map_pair = widget("pair")
        split = layout(self.map_pair, True)
        self.both = [Map(False), Map(False)]
        for i, m in enumerate(self.both):
            split.addWidget(m, 1)
            m.cameraChanged.connect(self.both[1 - i].set_camera)
        self.surface_pair = widget("pair")
        split3d = layout(self.surface_pair, True)
        self.surfaces = [Surface(), Surface()]
        for i, surface in enumerate(self.surfaces):
            split3d.addWidget(surface, 1)
            surface.cameraChanged.connect(self.surfaces[1 - i].set_camera)
        self.delta_map = Map(False)
        for w in (self.map, self.surface, self.map_pair, self.surface_pair, self.delta_map):
            self.stack.addWidget(w)
        for w in (self.map, self.surface, *self.both, *self.surfaces, self.delta_map):
            w.picked.connect(self.pick)
            w.zoomRequested.connect(
                lambda factor: self.set_radius(self.project["radius"] * factor)
            )
        from .polar_panel import PolarPanel

        self.polar = PolarPanel(self.project["radius"])
        self.stack.addWidget(self.polar)
        self.map.moved.connect(self.move_anchor)
        self.scale = Scale()
        box.addWidget(self.scale)
        self.guide = label("", "quiet")
        self.guide.setWordWrap(True)
        self.guide.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self.guide)
        self.summary = label("", "quiet")
        self.summary.setWordWrap(True)
        self.summary.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self.summary)
        cards = layout(horiz=True, gap=8)
        main.addLayout(cards)
        self.cards = []
        self.tiles = []
        for title in ("선택점 RMSE", "선택점 GDOP", "공간 P95", "목표 이내 면적"):
            tile = widget()
            self.tiles.append(tile)
            l = layout(tile, pad=11, gap=2)
            title_widget = label(title, "quiet")
            val = label("—", "value")
            desc = label("", "quiet")
            for w in [title_widget, val, desc]:
                w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                l.addWidget(w)
            self.cards.append((val, desc))
            cards.addWidget(tile, 1)
        self.metric_key.currentIndexChanged.connect(self.render)
        self.log.toggled.connect(self.render)

    def toggle_comparison(self, enabled):
        if self.view in (0, 2):
            self.change_view(2 if enabled else 0)
        elif self.view == 1:
            self.render()

    def toggle_pointer(self, hidden):
        self.circle.setEnabled(not hidden)
        for chart in (self.map, *self.both, self.delta_map, self.polar.chart, self.surface, *self.surfaces):
            chart.set_pointer_visible(not hidden)

    def height_change(self, v):
        for surface in (self.surface, *self.surfaces):
            surface.set_height(v / 100)
        self.height_text.setText(f"높이 ×{v / 100:g}")

    def reset_view(self):
        if self.view == 3:
            self.polar.reset(self.project["radius"])
            return
        self.reset_map_view()

    def reset_map_view(self):
        for item in (self.map, self.surface, self.delta_map, *self.both, *self.surfaces):
            item.reset_view()
        self.z.setValue(100)

    def change_view(self, i):
        polar = i == 3
        if polar != (self.view == 3):
            if polar:
                self.map_log = self.log.isChecked()
            else:
                self.polar_log = self.log.isChecked()
            self.log.blockSignals(True)
            self.log.setChecked(self.polar_log if polar else self.map_log)
            self.log.blockSignals(False)
        self.view = i
        for item in (
            self.scale,
            self.summary,
            self.grid_controls,
            self.lock_scale,
            *self.tiles,
        ):
            item.setVisible(not polar)
        self.polar.side.setVisible(polar)
        if i in (0, 2):
            self.side_by_side.blockSignals(True)
            self.side_by_side.setChecked(i == 2)
            self.side_by_side.blockSignals(False)
        self.side_by_side.setVisible(not polar)
        for j, b in self.tabs.items():
            b.setChecked(j == (0 if i == 2 else i))
        self.diff.setVisible(i == 2)
        self.height_text.setVisible(i == 1)
        self.z.setVisible(i == 1)
        self.guide.setText(
            [
                "클릭  지점 조회     ·     앵커 드래그  이동     ·     휠  확대     ·     가운데 버튼  이동     ·     Ctrl + 휠  범위 조절",
                "왼쪽 드래그  회전     ·     가운데 버튼  이동     ·     휠  계산 범위 조절     ·     클릭  지점 조회",
                "공통 색상 범위     ·     휠  동시 확대     ·     가운데 버튼  동시 이동     ·     클릭  같은 좌표 비교",
                "클릭 또는 드래그로 방향 선택    ·    오른쪽 0°에서 반시계 방향    ·    최소·최대 버튼으로 해당 방향 이동",
            ][i]
        )
        self.render()

    def anchors(self, i=None):
        return self.project["layouts"][self.project["active"] if i is None else i][
            "anchors"
        ]

    def title(self):
        name = self.path.name if self.path else "새 프로젝트"
        self.fname.setText(
            ("●  " if self.dirty else "") + name[:24] + "    /    TDoA  ·  XY"
        )
        self.fname.setToolTip(str(self.path or name))
        self.fname.setMinimumWidth(0)
        self.fname.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.fname.setMinimumWidth(60)
        self.revert.setEnabled(bool(self.history))

    def sync(self):
        self.guarded = True
        p = self.project
        for i, b in enumerate(self.ab):
            b.setChecked(i == p["active"])
        self.noise.setCurrentIndex(["fixed", "per_anchor", "rate"].index(p["noise"]))
        for k, w in self.fields.items():
            w.setValue(p[k])
        self.fields["sigma"].setEnabled(p["noise"] == "fixed")
        self.fields["rate"].setEnabled(p["noise"] == "rate")
        self.radius_slider.setValue(round(math.log10(p["radius"]) * 1000))
        for w, v in zip(self.cut, p["exclude"]):
            w.setValue(v)
        for w, v in zip(self.coord, p["selected"]):
            w.setValue(v)
        t = self.table
        anchors = self.anchors()
        t.setRowCount(len(anchors))
        t.setFixedHeight(t.horizontalHeader().height() + 31 * len(anchors) + 4)
        for i, a in enumerate(anchors):
            for j, k in enumerate(["id", "x", "y", "z", "sigma"]):
                item = QTableWidgetItem(str(a[k]) if not j else f"{a[k]:.9g}")
                item.setToolTip(item.text())
                if j == 0:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    item.setCheckState(
                        Qt.CheckState.Checked
                        if a["enabled"]
                        else Qt.CheckState.Unchecked
                    )
                else:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if j == 4 and p["noise"] != "per_anchor":
                        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                        item.setText(
                            f"{p['sigma']:.6g}" if p["noise"] == "fixed" else "—"
                        )
                        item.setToolTip(
                            "공통 σ 적용"
                            if p["noise"] == "fixed"
                            else "지점별 거리 × 비율"
                        )
                        item.setForeground(QColor("#8799aa"))
                t.setItem(i, j, item)
        self.title()
        self.guarded = False

    def before(self):
        self.history.append(deepcopy(self.project))
        self.history = self.history[-60:]
        self.dirty = True

    def undo(self):
        if self.history:
            self.project = self.history.pop()
            self.dirty = True
            self.sync()
            self.request()

    def switch(self, i):
        self.dirty |= self.project["active"] != i
        self.project["active"] = i
        self.sync()
        self.render()

    def clone(self):
        self.before()
        i = 1 - self.project["active"]
        dest = self.project["layouts"][i]
        dest["anchors"] = deepcopy(self.anchors())
        for j, a in enumerate(dest["anchors"], 1):
            a["id"] = "AB"[i] + str(j)
        self.project["active"] = i
        self.sync()
        self.request()

    def add_anchor(self):
        rows = self.anchors()
        if len(rows) >= 8:
            return self.message("최대 8개까지 추가할 수 있습니다.")
        self.before()
        code = "AB"[self.project["active"]]
        name = next(
            code + str(i)
            for i in range(1, 10)
            if all(a["id"] != code + str(i) for a in rows)
        )
        rows.append(
            dict(
                id=name,
                x=0.0,
                y=round(self.project["radius"] * 0.6, 4),
                z=0.0,
                enabled=True,
                sigma=self.project["sigma"],
            )
        )
        self.sync()
        self.request()

    def remove_anchor(self):
        i = self.table.currentRow()
        if len(self.anchors()) <= 3:
            return self.message("최소 3개의 앵커가 필요합니다.")
        if i < 0:
            return self.message("삭제할 앵커를 표에서 선택하세요.")
        self.before()
        self.anchors().pop(i)
        self.sync()
        self.request()

    def table_changed(self, item):
        if self.guarded:
            return
        i, j = item.row(), item.column()
        a = self.anchors()[i]
        k = ["enabled", "x", "y", "z", "sigma"][j]
        if j == 0:
            v = item.checkState() == Qt.CheckState.Checked
        else:
            try:
                v = float(item.text())
            except ValueError:
                v = math.nan
            if not (1e-6 <= v <= 1000 if j == 4 else -100 <= v <= 100):
                self.guarded = True
                item.setText(str(a[k]))
                self.guarded = False
                return self.message(
                    "좌표는 ±100 m, σ는 0.000001~1000 m 범위로 입력하세요."
                )
        if a[k] == v:
            return
        self.before()
        a[k] = v
        self.guarded = True
        item.setToolTip(item.text())
        self.guarded = False
        self.title()
        self.request()

    def move_anchor(self, i, x, y):
        self.before()
        self.anchors()[i].update(x=x, y=y)
        self.sync()
        self.request()

    def set_radius(self, r):
        if not self.guarded:
            self.change("radius", max(0.1, min(100.0, round(r, 4))))

    def change_noise(self, i):
        self.change("noise", ["fixed", "per_anchor", "rate"][i])

    def change(self, k, v):
        if self.guarded or self.project[k] == v:
            return
        self.before()
        self.project[k] = v
        if k == "radius":
            self.project["step"] = max(
                math.ceil(v * 25 - 1e-9) / 10000, min(v, self.project["step"])
            )
            for m in (self.map, self.delta_map, *self.both):
                m.reset_view()
        self.sync()
        if k == "threshold":
            self.render()
        else:
            self.request()

    def exclude(self, i, val):
        if self.guarded:
            return
        self.before()
        self.project["exclude"][i] = val
        self.title()
        self.request()

    def query(self):
        if not self.guarded:
            self.pick(*(w.value() for w in self.coord))

    def pick(self, x, y):
        if self.project["selected"] != [x, y]:
            self.dirty = True
            self.title()
        self.project["selected"] = [x, y]
        for w, v in zip(self.coord, (x, y)):
            w.setValue(v)
        self.inspect()

    def stop_or_retry(self):
        if not self.busy:
            self.request(0)
            return
        self.seq += 1
        self.cancel.set()
        self.delay.stop()
        self.busy = False
        self.errors = ["계산 취소됨"] * 2
        self.render()
        self.live.setText("취소됨")
        self.stop_btn.setText("다시 계산")

    def request(self, ms=140):
        self.seq += 1
        self.cancel.set()
        self.cancel = Event()
        self.busy = True
        self.export_btn.setEnabled(False)
        self.live.setText("이전 결과  ·  계산 중")
        self.stop_btn.setText("계산 취소")
        self.stop_btn.show()
        self.results = [None, None]
        self.delay.start(ms)
        if self.view == 3:
            self.render()
        else:
            self.status_text()

    def start_job(self):
        self.pool.start(
            Worker(self.seq, deepcopy(self.project), self.cancel, self.relay)
        )

    def accept_result(self, seq, data, errors):
        if seq != self.seq or self.closing:
            return
        self.results = data
        self.stop_btn.hide()
        self.errors = errors
        self.busy = False
        self.export_btn.setEnabled(all(v is not None for v in data))
        self.render()

    def compare_stats(self):
        common = None
        if all(d is not None for d in self.results):
            common = np.logical_and.reduce(
                [d["mask"] & d["valid"] for d in self.results]
            )
        return [
            stats(d, self.project["threshold"], common) if d is not None else {}
            for d in self.results
        ]

    def render(self):
        i = self.project["active"]
        r = self.project["radius"]
        metric = ["rmse", "gdop"][self.metric_key.currentIndex()]
        self.stop_btn.setVisible(
            self.view != 3 and (self.busy or self.errors[0] == "계산 취소됨")
        )
        self.export_btn.setEnabled(
            self.view == 3
            or (not self.busy and all(v is not None for v in self.results))
        )
        if self.view == 3:
            self.stack.setCurrentWidget(self.polar)
            self.log.setEnabled(True)
            self.polar.refresh(self.project, metric, self.log.isChecked())
            self.gridinfo.setText("방위각별 오차    ·    0.1° 간격    ·    3,600방향")
            self.live.setText("원주 직접 계산")
            self.limit.setText("국소 선형 예측  ·  실측 미검증")
            self.limit.setStyleSheet("")
            self.limit.setToolTip("")
            self.status_text()
            return
        d = self.results[i]
        both = self.side_by_side.isChecked()
        difference = self.view == 2 and self.diff.isChecked()
        self.log.setEnabled(not difference)
        log = self.log.isChecked() and not difference
        idx = range(2) if both else [i]
        limits = scale_bounds(
            [
                np.where(self.results[j]["mask"], self.results[j][metric], np.nan)
                for j in idx
                if self.results[j] is not None
            ],
            log,
        )
        delta = None
        if difference and all(obj is not None for obj in self.results):
            a, b = self.results
            mask = a["mask"] & b["mask"]
            values = a[metric] - b[metric]
            delta = dict(x=a["x"], y=a["y"], mask=mask)
            delta[metric] = values
            finite = values[mask & np.isfinite(values)]
            extent = float(np.abs(finite).max()) if finite.size else 0
            limits = (-extent, extent) if extent > 0 else (-1e-9, 1e-9)
        key = (metric, log, difference)
        if not self.lock_scale.isChecked():
            self.limits_cache.clear()
        elif any(self.results) and (not difference or delta is not None):
            limits = self.limits_cache.setdefault(key, limits)
        self.rmse_cap.setEnabled(metric == "rmse" and not difference)
        cap = self.rmse_cap.value() if self.rmse_cap.isEnabled() else 0
        if cap:
            limits = (min(limits[0], cap / 10) if log else 0.0, cap)
        self.scale.data = (
            *limits,
            log,
            ("Δ " if difference else "") + self.metric_key.currentText() + (" · 상한" if cap else ""),
        )
        self.scale.update()
        if self.view == 1:
            self.stack.setCurrentWidget(self.surface_pair if both else self.surface)
        elif difference:
            self.stack.setCurrentWidget(self.delta_map)
        else:
            self.stack.setCurrentWidget(self.map_pair if both else self.map)
        data = self.compare_stats()
        for j in idx:
            a = [
                (k, t["id"], t["x"], t["y"], t["enabled"])
                for k, t in enumerate(self.anchors(j))
            ]
            t = self.results[j]
            s = data[j]
            title = f"배치 {'AB'[j]}" if both else ""
            if both and s:
                title += f"    목표 {num(s['percent'])}%    ·    공통 P95 {num(s['p95'])} m"
            if self.view == 1:
                surface = self.surfaces[j] if both else self.surface
                surface.title = title
                if t is None or not s["valid"]:
                    surface.clear_data(
                        self.errors[j]
                        or ("계산 중" if self.busy else "표시할 유효 셀이 없습니다.")
                    )
                else:
                    surface.set_data(
                        t["x"],
                        t["y"],
                        np.where(t["mask"], t[metric], np.nan),
                        [(name, x, y) for _, name, x, y, en in a if en],
                        None,
                        limits,
                        log,
                        "m" if metric == "rmse" else "×",
                    )
            elif not difference:
                (self.both[j] if both else self.map).set_data(
                    t, metric, a, r, limits, log, title, self.errors[j]
                )
        if difference:
            self.delta_map.set_data(
                delta,
                metric,
                [],
                r,
                limits,
                False,
                "A−B    ·    파랑  A가 작음      /      빨강  B가 작음",
                next((e for e in self.errors if e), "계산 중"),
            )
        n = len(d["x"]) if d is not None else 0
        self.gridinfo.setText(
            ("A / B" if both else "배치 " + "AB"[i])
            + f"    ·    ±{r:g} m"
            + (f"    ·    {n} × {n}    ·    셀 {num(2 * r / n)} m" if n else "")
        )
        self.live.setText(
            "계산 중"
            if self.busy
            else ("입력 확인" if any(self.errors) else "계산 완료")
        )
        s = stats(d, self.project["threshold"]) if d is not None else {}
        if s:
            self.card(2, num(s["p95"]) + " m", f"평균 {num(s['mean'])} m")
            self.card(3, num(s["percent"]) + " %", f"{s['hits']:,} / {s['total']:,} 셀")
            info = f"유효 {s['valid']:,}    ·    무효 {s['invalid']:,}    ·    제외 {s['excluded']:,}    ·    조건수 경고 {s['warnings']:,}    ·    최대 {num(s['maximum'])} m"
            if both and all(data):
                valid = np.logical_and.reduce(
                    [v["mask"] & v["valid"] for v in self.results]
                )
                info = f"공통 유효 {valid.sum():,} 셀    ·    평균 RMSE   A {num(data[0]['mean'])} m   /   B {num(data[1]['mean'])} m    ·    하단 통계는 배치 {'AB'[i]} 기준"
            if not both:
                areas = zone_stats(d, self.anchors())
                if areas:
                    info += f"    ·    평균  내부 {num(areas['inside']['mean_m'])} / 외부 {num(areas['outside']['mean_m'])} m"
            self.summary.setText(info)
        else:
            self.card(2, "—", "")
            self.card(3, "—", "")
            self.summary.setText(self.errors[i])
        self.inspect()
        self.status_text()

    def card(self, i, val, note):
        a, b = self.cards[i]
        a.setText(val)
        b.setText(note)
        b.setToolTip(note)

    def inspect(self):
        p = self.project
        xy = tuple(p["selected"])
        i = p["active"]
        points = []
        for j in range(2):
            try:
                point = direct(p, j)
            except ValueError:
                point = None
            points.append(point)
            for m in [self.both[j]] + ([self.map] if j == i else []):
                m.focus = xy
                m.show_ellipse = self.circle.isChecked()
                m.cov = point["cov"] if point and point["valid"] else None
                m.update()
            surface = self.surfaces[j]
            surface.selected = (
                xy if max(map(abs, xy)) <= p["radius"] and point and point["valid"] else None
            )
            surface.update()
        d = points[i]
        self.delta_map.focus = xy
        self.delta_map.update()
        self.surface.selected = self.surfaces[i].selected
        if self.view == 1:
            self.surface.update()
        where = inside(hull(self.anchors()), *xy)
        zone = "" if where is None else ("내부" if where else "외부")
        txt = f"({num(xy[0])}, {num(xy[1])}) m  {zone}"
        warn = warning(p, i)
        self.limit.setText(
            ("비선형 시험 주의  ·  " if warn else "") + "국소 선형 예측  ·  실측 미검증"
        )
        self.limit.setStyleSheet("color:#ae410c;font-weight:bold;" if warn else "")
        self.limit.setToolTip(
            "일부 초기점에서 비선형 해가 크게 벗어났습니다. 미시험 조건에도 오차가 발생할 수 있습니다."
        )
        if d and d["valid"]:
            a, b, _, rad, tan = ellipse(d["cov"], xy)
            self.card(0, num(d["rmse"]) + " m", txt)
            self.card(1, num(d["gdop"]) + " ×", "단위 거리 잡음 기준")
            self.detail.setText(
                f"X σ  {num(np.sqrt(d['cov'][0, 0]))} m   ·   Y σ  {num(np.sqrt(d['cov'][1, 1]))} m\n95% 반축  {num(a)} / {num(b)} m\n방사 σ  {num(rad)} m   ·   접선 σ  {num(tan)} m\n조건수  {num(d['condition'])}"
            )
        else:
            reason = str(d["reason"]) if d else "앵커 부족"
            self.card(0, "—", txt)
            self.card(1, "—", reason)
            self.detail.setText(reason)
        self.point_info = "선택점 RMSE    " + "    /    ".join(
            "AB"[j] + " " + (num(v["rmse"]) + " m" if v and v["valid"] else "산출 불가")
            for j, v in enumerate(points)
        )
        if all(v and v["valid"] for v in points):
            self.point_info += (
                f"    ·    A−B  {num(points[0]['rmse'] - points[1]['rmse'])} m"
            )
        self.status_text()

    def status_text(self):
        if self.view == 3:
            self.notice.setText(
                "지도 범위와 중앙 제외 영역은 적용하지 않습니다. P95는 유효 방향 기준입니다."
            )
            self.notice.setToolTip(self.notice.text())
            return
        self.notice.setToolTip("")
        self.notice.setText(
            "계산 중입니다. 완료 후 지도가 갱신됩니다."
            if self.busy
            else next(
                (f"배치 {'AB'[i]}  {e}" for i, e in enumerate(self.errors) if e),
                getattr(self, "point_info", ""),
            )
        )

    def message(self, s):
        self.notice.setText(s)
        self.notice.setToolTip(s)
        self.statusTimer.start(6000)

    def may_replace(self):
        if not self.dirty:
            return True
        options = QMessageBox.StandardButton
        choice = QMessageBox.question(
            self,
            "AnchorLab",
            "변경한 프로젝트를 저장할까요?",
            options.Save | options.Discard | options.Cancel,
        )
        return choice == options.Discard or (choice == options.Save and self.save())

    def new(self):
        if self.may_replace():
            self.replace_project(example(), None)

    def replace_project(self, p, path):
        self.project = p
        self.limits_cache.clear()
        self.path = path
        self.dirty = False
        self.history = []
        self.results = [None, None]
        self.errors = ["", ""]
        self.sync()
        self.reset_map_view()
        self.polar.reset(p["radius"])
        self.request(0)
        self.render()

    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "프로젝트 열기", "", "AnchorLab (*.alproj)"
        )
        if path and self.may_replace():
            self.open_file(path)

    def open_file(self, path):
        try:
            p = load_project(path)
        except ValueError as exc:
            self.message(str(exc))
            return False
        self.replace_project(p, Path(path))
        return True

    def save(self, choose=False):
        path = self.path
        if choose or not path:
            f, _ = QFileDialog.getSaveFileName(
                self,
                "프로젝트 저장",
                str(path or "AnchorLab.alproj"),
                "AnchorLab (*.alproj)",
            )
            if not f:
                return False
            path = Path(f if f.lower().endswith(".alproj") else f + ".alproj")
        try:
            save_project(path, self.project)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "저장 실패", str(exc))
            return False
        self.path = path
        self.dirty = False
        self.title()
        self.message("프로젝트 저장 완료")
        return True

    def open_design(self):
        from .design_dialog import DesignDialog

        dialog = DesignDialog(self.project, self)
        area = self.screen().availableGeometry()
        dialog.resize(min(1380, area.width() - 20), min(900, area.height() - 48))
        if dialog.exec() and dialog.result and dialog.result["recommended"]:
            self.before()
            self.project["layouts"][self.project["active"]] = deepcopy(
                dialog.result["after"]["layout"]
            )
            self.sync()
            self.request()
        dialog.deleteLater()

    def open_research(self):
        from .research_dialog import ResearchDialog

        dialog = ResearchDialog(self.project, self)
        area = self.screen().availableGeometry()
        dialog.resize(min(1350, area.width() - 20), min(875, area.height() - 48))
        dialog.exec()
        dialog.shutdown()
        dialog.deleteLater()

    def open_trials(self):
        from .trial_dialog import TrialDialog

        dialog = TrialDialog(self.project, self)
        area = self.screen().availableGeometry()
        dialog.resize(min(1370, area.width() - 20), min(895, area.height() - 48))
        dialog.exec()
        dialog.deleteLater()

    def write_run(self, folder):
        if self.view == 3:
            return self.polar.write_run(folder)
        if self.busy:
            raise ValueError("계산이 완료된 후 내보낼 수 있습니다.")
        dest = export_run(
            folder,
            self.project,
            self.results,
            ["rmse", "gdop"][self.metric_key.currentIndex()],
        )
        view_name = ["map", "surface", "compare"][self.view]
        if self.view == 2 and self.diff.isChecked():
            view_name = "difference"
        elif self.view == 1 and self.side_by_side.isChecked():
            view_name = "compare_surface"
        report = dict(
            views=view_name,
            pointer_visible=not self.hide_pointer.isChecked(),
            rmse_display_cap_m=(self.rmse_cap.value() or None) if self.rmse_cap.isEnabled() else None,
            log=self.scale.data[2],
            limits=list(self.scale.data[:2]),
            scale_locked=self.lock_scale.isChecked(),
            height_multiplier=self.z.value() / 100,
            layouts=[stats(d, self.project["threshold"]) for d in self.results],
            common_distribution=self.compare_stats(),
            zones=[zone_stats(d, self.anchors(j)) for j, d in enumerate(self.results)],
            nonlinear_warning_at_selection=[warning(self.project, j) for j in range(2)],
        )
        (dest / "statistics.json").write_text(
            json.dumps(report, indent=2, allow_nan=False), encoding="utf-8"
        )
        if not self.grab().save(str(dest / "workspace.png")):
            raise OSError("화면 이미지 저장 실패")
        return dest

    def export(self):
        if self.busy and self.view != 3:
            return
        folder = QFileDialog.getExistingDirectory(self, "결과를 저장할 폴더")
        if not folder:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            dest = self.write_run(folder)
        except Exception as exc:
            QMessageBox.warning(self, "내보내기 실패", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.message("저장 완료   " + str(dest))

    def shutdown(self):
        self.closing = True
        self.delay.stop()
        self.cancel.set()
        self.pool.waitForDone()

    def closeEvent(self, event):
        if not self.closing and not self.may_replace():
            event.ignore()
            return
        self.shutdown()
        event.accept()
