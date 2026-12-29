"""v0.2 dialog. Each run is an isolated snapshot of the workspace."""

from copy import deepcopy
from collections import Counter
from threading import Event
from time import perf_counter

import numpy as np
from PySide6.QtCore import (
    Qt,
    QObject,
    Signal,
    QRunnable,
    QThreadPool,
    QTimer,
    QByteArray,
    QBuffer,
    QIODevice,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QWidget,
    QFileDialog,
    QComboBox,
    QSpinBox,
    QProgressBar,
    QScrollArea,
    QStackedWidget,
    QCheckBox,
    QSizePolicy,
    QGridLayout,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QAbstractItemView,
    QHeaderView,
)
from .window import widget, label, layout, row, btn, Spin, STYLE
from .trials import simulate, default_options, prepare, LIMIT
from .trial_charts import TrialMaps
from .quality import trial_quality, KOREAN
from .trial_io import export_trials, load_trials
from .charts import num
from .model import scale_bounds

NAMES = ("WLS · 1회", "Gauss–Newton", "Levenberg–Marquardt")
METRIC_LABELS = {
    "screened_success": (
        "채택 후 목표 달성률",
        "%",
        "두 해 모두 완료 · 범위 내 · 일치하고 선택 초기점 오차가 목표 이내인 비율 / 전체",
    ),
    "retained": (
        "두 해 채택률",
        "%",
        "두 초기점 모두 완료하고 ±범위 내에서 해 분리 기준 이하인 비율 / 전체",
    ),
    "screened_rmse": (
        "채택 후 RMSE",
        "m",
        "두 해 채택 표본에서 선택 초기점의 수평 RMSE · 채택 표본이 없으면 회색",
    ),
    "pair_failure": ("두 해 계산 실패율", "%", "두 초기점 중 하나 이상 계산 실패 / 전체"),
    "pair_outside": ("두 해 범위 이탈률", "%", "두 계산 완료 후 하나 이상 범위 이탈 / 전체"),
    "pair_disagreement": ("범위 내 불일치율", "%", "두 계산 완료 · 범위 내이면서 해 불일치 / 전체"),
    "miss": ("원본 목표 미달률", "%", "목표 초과 또는 계산 실패 / 모든 시도"),
    "rmse": ("원본 RMSE", "m", "계산 완료 표본의 거리 오차 제곱평균제곱근"),
    "ratio": ("RMSE / 이론값", "×", "1보다 크면 모의 오차가 이론값보다 큽니다."),
    "failure": ("계산 실패율", "%", "반복 한도, 특이점 등으로 해를 얻지 못한 비율"),
    "outside": ("평가 영역 이탈률", "%", "계산 완료 중 추정 좌표가 ±범위를 벗어난 비율"),
    "separation": (
        "초기점별 해 분리율",
        "%",
        "두 초기점 모두 완료한 쌍 중 해의 거리가 기준을 넘은 비율",
    ),
    "p95": ("거리 오차 P95", "m", "각 셀의 계산 완료 표본에서 구한 거리 오차 95백분위"),
    "bias": ("편향 크기", "m", "계산 완료 표본의 평균 오차 벡터 길이"),
    "iterations": ("평균 반복 수", "회", "실패를 포함한 모든 시도의 평균 선형화 횟수"),
}
EXTRA = """
QDialog {background:#eaf0f5;}
QLabel#section {font-size:16px;color:#173950;font-weight:bold;}
QLabel#result {font:600 14px 'Segoe UI';color:#103a54;}
QLabel#caution {font-size:12px;color:#9e4927;background:#fff2e7;border-radius:5px;padding:6px;}
QLabel#fine {font-size:12px;color:#c0dce5;}
QLabel#note {color:#146b71;background:#dff4ef;padding:7px;border-radius:4px;font-size:12px;}
QSpinBox {padding:5px 6px;border:1px solid #bfd2de;border-radius:5px;background:white;}
QProgressBar{border:none;border-radius:4px;background:#d6e4ee;}
QProgressBar::chunk{background:#0b9e90;border-radius:4px;}
QPushButton#go{color:white;background:#087967;border:none;font-weight:bold;min-height:27px;}
QPushButton#go:hover{background:#046256;}
QLabel#tableHead{font-size:12px;color:#45657a;background:#eaf2f6;padding:4px 2px;}
"""


class WorkerSignals(QObject):
    percent = Signal(int)
    finished = Signal(object, str)


class TrialTask(QRunnable):
    def __init__(self, project, config, stop, signals):
        super().__init__()
        self.project, self.config, self.stop, self.signals = project, config, stop, signals

    def run(self):
        try:
            data = simulate(
                self.project, self.config, cancelled=self.stop.is_set, progress=self.signals.percent.emit
            )
        except InterruptedError:
            self.signals.finished.emit(None, "계산 취소됨")
        except Exception as exc:
            self.signals.finished.emit(None, str(exc))
        else:
            self.signals.finished.emit(data, "")


def combo(items):
    c = QComboBox()
    c.addItems(items)
    return c


def percent(x):
    return "—" if x is None or not np.isfinite(x) else f"{x:.2f}%"


class TrialDialog(QDialog):
    def __init__(self, project, parent=None, *, auto=True):
        super().__init__(parent)
        self.setWindowTitle("AnchorLab  ·  측위 알고리즘 비교")
        self.setStyleSheet(STYLE + EXTRA)
        self.resize(1370, 895)
        self.setMinimumSize(1040, 670)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.project = deepcopy(project)
        self.result = None
        self.busy = False
        self.closing = False
        self.initializing = True
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.stop = Event()
        self.signals = WorkerSignals(self)
        shell = layout(self, gap=0)
        top = widget("head")
        bar = layout(top, True, pad=13, gap=10)
        bar.addWidget(label("AnchorLab", "brand"))
        bar.addWidget(label("  BETA  03", "mark"))
        bar.addSpacing(12)
        bar.addWidget(label("측위 알고리즘 비교    /    TDoA 모의시험", "fine"))
        bar.addStretch()
        self.open_btn = btn("시험 열기", self.load_dialog, "file")
        self.export_btn = btn("시험 내보내기", self.save_dialog, "export")
        self.export_btn.setEnabled(False)
        for b in (self.open_btn, self.export_btn, btn("닫기", self.reject, "file")):
            bar.addWidget(b)
        shell.addWidget(top)
        work = layout(horiz=True, gap=0)
        shell.addLayout(work, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(260)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        side = widget("side")
        scroll.setWidget(side)
        work.addWidget(scroll)
        self.build_controls(layout(side, pad=14, gap=9))
        body = layout(pad=13, gap=10)
        work.addLayout(body, 1)
        self.build_body(body)
        self.signals.percent.connect(self.progress.setValue)
        self.signals.finished.connect(self.on_result)
        self.set_controls(default_options(self.project))
        self.initializing = False
        self.invalidate()
        if auto:
            QTimer.singleShot(0, self.start)

    def build_controls(self, col):
        col.addWidget(label("시험 조건", "section"))
        self.controls = QWidget()
        form = layout(self.controls, gap=8)
        col.addWidget(self.controls)

        def field(name, w):
            pair = row(label(name, "quiet"), w)
            pair.setStretch(0, 4)
            pair.setStretch(1, 5)
            form.addLayout(pair)
            w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

        def integer(name, lo, hi):
            c = QSpinBox()
            c.setRange(lo, hi)
            c.setKeyboardTracking(False)
            c.valueChanged.connect(self.invalidate)
            field(name, c)
            return c

        self.which = combo(["배치 A", "배치 B"])
        self.which.currentIndexChanged.connect(self.invalidate)
        field("시험 배치", self.which)
        self.conditions = label("", "note")
        self.conditions.setWordWrap(True)
        form.addWidget(self.conditions)
        self.n = integer("한 축 셀 수", 3, 81)
        self.trials = integer("셀별 반복", 2, 2000)
        self.seed = integer("난수 시드", 0, 2147483647)
        self.max_iter = integer("반복 상한", 2, 200)
        form.addWidget(widget("ruler"))
        form.addWidget(label("초기 위치    X, Y (m)", "heading"))
        self.starts = []
        for i in range(2):
            pair = [Spin(-1000, 1000, 5, 0.1) for _ in range(2)]
            for s in pair:
                s.valueChanged.connect(self.invalidate)
            form.addLayout(row(label(str(i + 1), "quiet"), *pair))
            self.starts.append(pair)
        self.separation = Spin(0.000001, 1000, 6, 0.005)
        self.separation.valueChanged.connect(self.invalidate)
        field("해 분리 (m)", self.separation)
        self.workload = label("", "quiet")
        self.workload.setWordWrap(True)
        col.addWidget(self.workload)
        self.go = btn("모의시험 실행", self.start, "go")
        col.addWidget(self.go)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        col.addWidget(self.progress)
        self.runtime = label("", "quiet")
        self.runtime.setWordWrap(True)
        col.addWidget(self.runtime)
        col.addStretch()
        caveat = label(
            "두 해가 범위 안에서 일치해야 채택합니다. WLS는 한 번만 갱신하므로 두 해가 크게 다를 수 있습니다. 실측 미검증.",
            "caution",
        )
        caveat.setWordWrap(True)
        col.addWidget(caveat)

    def build_body(self, body):
        self.view = combo(["알고리즘 3종", "이론과 GN · LM", "초기점 1 vs 2"])
        self.metric_box = combo([item[0] for item in METRIC_LABELS.values()])
        self.start_index = combo(["초기점 1", "초기점 2"])
        self.method = combo(NAMES)
        self.method.setCurrentIndex(2)
        self.log = QCheckBox("로그 척도")
        self.log.setChecked(True)
        toolbar = row(self.view, self.metric_box, self.start_index, self.method, None, self.log)
        body.addLayout(toolbar)
        card = widget()
        body.addWidget(card, 1)
        area = layout(card, pad=10, gap=3)
        self.title = label("", "heading")
        self.scale_desc = label("", "quiet")
        area.addLayout(row(self.title, None, self.scale_desc))
        self.stack = QStackedWidget()
        self.maps = TrialMaps()
        self.maps.picked.connect(self.pick)
        self.blank = label("", "section")
        self.blank.setWordWrap(True)
        self.blank.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(self.blank)
        self.stack.addWidget(self.maps)
        area.addWidget(self.stack, 1)
        self.hint = label("", "quiet")
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        area.addWidget(self.hint)
        board = widget()
        body.addWidget(board)
        box = layout(board, pad=11, gap=6)
        self.cell_desc = label("", "heading")
        self.samples = btn("표본 상세", self.show_samples, "small")
        box.addLayout(row(self.cell_desc, None, self.samples))
        grid = QGridLayout()
        grid.setVerticalSpacing(4)
        grid.setHorizontalSpacing(3)
        self.cells = {}
        for j, t in enumerate(
            [
                "알고리즘",
                "채택 후 달성",
                "원본 달성",
                "셀 실패",
                "원본 RMSE (m)",
                "셀 P95 (m)",
                "해 분리",
                "완료 / 시도",
            ]
        ):
            for i in range(4):
                w = label(t if not i else "—", "tableHead" if not i else ("result" if j else "heading"))
                w.setAlignment(Qt.AlignmentFlag.AlignCenter)
                w.setMinimumWidth(0)
                w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                grid.addWidget(w, i, j)
                self.cells[i, j] = w
            grid.setColumnStretch(j, [13, 16, 11, 11, 15, 14, 11, 12][j])
        box.addLayout(grid)
        self.warn = label("", "quiet")
        self.warn.setWordWrap(True)
        box.addWidget(self.warn)
        for c in [self.view, self.metric_box, self.start_index, self.method]:
            c.currentIndexChanged.connect(self.render)
        self.log.toggled.connect(self.render)

    def set_controls(self, cfg):
        self.initializing = True
        self.which.setCurrentIndex(cfg["index"])
        for key in ["n", "trials", "seed", "max_iter"]:
            getattr(self, key).setValue(cfg[key])
        self.separation.setValue(cfg["separation_m"])
        for boxes, point in zip(self.starts, cfg["starts"]):
            for box, v in zip(boxes, point):
                box.setValue(v)
        self.initializing = False

    def options(self):
        return dict(
            index=self.which.currentIndex(),
            n=self.n.value(),
            trials=self.trials.value(),
            seed=self.seed.value(),
            max_iter=self.max_iter.value(),
            separation_m=self.separation.value(),
            starts=[[s.value() for s in boxes] for boxes in self.starts],
        )

    def describe(self):
        p = self.project
        n = sum(a["enabled"] for a in p["layouts"][self.which.currentIndex()]["anchors"])
        noise = {
            "fixed": f"공통 σ  {num(p['sigma'])} m",
            "per_anchor": "앵커별 σ",
            "rate": f"거리 비례  {num(p['rate'])}%",
        }[p["noise"]]
        self.conditions.setText(
            f"활성 앵커 {n}개   ·   ±{num(p['radius'])} m\n태그 Z  {num(p['tag_z'])} m   ·   {noise}\n표본 목표 오차  {num(p['threshold'])} m"
        )
        count = self.n.value() ** 2 * self.trials.value()
        self.workload.setText(
            f"{self.n.value()} × {self.n.value()} 셀   ·   관측 최대 {count:,}개\n3개 알고리즘 × 2개 초기점"
        )
        self.go.setEnabled(count <= LIMIT)
        return count

    def invalidate(self):
        if self.initializing or self.busy:
            return
        self.result = None
        self.samples.setEnabled(False)
        self.export_btn.setEnabled(False)
        self.stack.setCurrentIndex(0)
        self.cell_desc.setText("선택 셀")
        for (i, _), w in self.cells.items():
            if i:
                w.setText("—")
        self.warn.clear()
        self.title.setText("시험 대기")
        self.scale_desc.clear()
        self.hint.setText("앵커와 오차 모델은 비교 창을 열 때의 프로젝트를 사용합니다.")
        self.progress.setValue(0)
        self.runtime.clear()
        count = self.describe()
        self.blank.setText(
            "왼쪽에서 조건을 확인하고 모의시험을 실행하세요."
            if count <= LIMIT
            else f"격자 또는 반복을 줄여 주세요. 최대 관측 수는 {LIMIT:,}개입니다."
        )
        self.render()

    def start(self):
        if self.closing:
            return
        if self.busy:
            self.stop.set()
            self.go.setEnabled(False)
            self.go.setText("취소 중")
            return
        self.invalidate()
        config = self.options()
        try:
            prepare(self.project, config)
        except ValueError as exc:
            self.blank.setText(str(exc))
            return
        self.elapsed = perf_counter()
        self.busy = True
        self.stop = Event()
        self.go.setText("계산 취소")
        self.title.setText("모의시험 진행 중")
        self.blank.setText("동일한 거리차 표본으로 세 알고리즘을 계산하고 있습니다.")
        self.open_btn.setEnabled(False)
        self.controls.setEnabled(False)
        self.pool.start(TrialTask(deepcopy(self.project), config, self.stop, self.signals))

    def on_result(self, result, error):
        if self.closing:
            return
        self.busy = False
        self.controls.setEnabled(True)
        self.open_btn.setEnabled(True)
        self.go.setText("다시 실행")
        self.go.setEnabled(True)
        if self.stop.is_set() or result is None:
            self.invalidate()
            self.blank.setText("계산을 취소했습니다." if self.stop.is_set() else error)
            return
        self.use_result(result, f"{perf_counter() - self.elapsed:.2f}초")

    def use_result(self, result, elapsed):
        self.result = result

        self.decisions, self.checked = trial_quality(result, self.project["radius"])
        cfg = result["config"]
        self.progress.setValue(100)
        self.export_btn.setEnabled(True)
        self.stack.setCurrentWidget(self.maps)
        self.runtime.setText(
            f"{elapsed}   ·   {cfg['attempts']:,}회 계산\n중앙 제외 {cfg['excluded']}셀   ·   무효 {cfg['invalid']}셀"
        )
        valid = result["raw"]["status"] == "ok"
        beyond = (np.abs(result["raw"]["xy"]) > self.project["radius"]).any(-1)
        with np.errstate(invalid="ignore", divide="ignore"):
            self.outside = (valid & beyond).sum(-1) * 100.0 / valid.sum(-1)
        self.selected = self.project["selected"]
        self.pick(*self.selected)
        self.render()

    def render(self):
        mode = self.view.currentIndex()
        key = list(METRIC_LABELS)[self.metric_box.currentIndex()]
        if mode == 1:
            key = "rmse"
        self.metric_box.setVisible(mode != 1)
        self.method.setVisible(mode == 2)
        self.start_index.setVisible(True)
        self.log.setVisible(key in ("rmse", "screened_rmse", "ratio", "p95", "bias"))
        if not self.result:
            return
        r = self.result
        cfg = r["config"]
        b = self.start_index.currentIndex()
        name, unit, hint = METRIC_LABELS[key]
        values = (
            1.0e2 - r["metrics"]["success"]
            if key == "miss"
            else self.checked[key]
            if key in self.checked
            else (self.outside if key == "outside" else r["metrics"][key])
        )
        if mode == 0:
            panels = [(label_, values[j, b]) for j, label_ in enumerate(NAMES)]
        elif mode == 1:
            panels = [
                ("선형 이론", r["theory"]),
                ("Gauss–Newton", values[1, b]),
                ("Levenberg–Marquardt", values[2, b]),
            ]
            hint = "선형 이론과 동일 좌표의 모의 RMSE  ·  수치 종료 표본에 원거리 해 포함"
        else:
            m = self.method.currentIndex()
            panels = [
                (f"초기점 {k + 1}   ({num(x)}, {num(y)}) m", values[m, k])
                for k, (x, y) in enumerate(r["starts"])
            ]
            if key == "separation":
                panels = [("두 초기점의 해 분리율", values[m, 0])]
        log = self.log.isChecked() and key in ("rmse", "screened_rmse", "ratio", "p95", "bias")
        limits = (0.0, 100.0) if unit == "%" else scale_bounds([v for _, v in panels], log)
        anchors = self.project["layouts"][cfg["index"]]["anchors"]
        markers = [(j, a["id"], a["x"], a["y"], a["enabled"]) for j, a in enumerate(anchors)]
        self.maps.set_data(r["axis"], panels, limits, log, unit, markers, self.selected)
        self.title.setText(
            f"배치 {'AB'[cfg['index']]}    /    {name}    ·    {cfg['n']} × {cfg['n']} 셀"
        )
        self.scale_desc.setText(f"공통 범례   ·   {'로그' if log else '선형'}   ·   회색은 값 없음")
        self.hint.setText(hint + "    ·    지도 클릭으로 셀 조회")
        self.pick(*self.selected)

    def pick(self, x, y):
        if not self.result:
            return
        r = self.result
        cfg = r["config"]
        axis = r["axis"]
        j, i = int(np.argmin(abs(axis - y))), int(np.argmin(abs(axis - x)))
        self.selected = (float(axis[i]), float(axis[j]))
        self.maps.set_selected(*self.selected)
        b = self.start_index.currentIndex()
        self.indices = (j, i)
        theory = r["theory"][j, i]
        active = r["mask"][j, i]
        self.samples.setEnabled(bool(active))
        self.cell_desc.setText(
            f"({num(axis[i])}, {num(axis[j])}) m    ·    이론 RMSE {num(theory)} m    ·    표는 초기점 {b + 1} 기준"
        )
        self.start_index.setToolTip(
            "아래 표의 초기점을 고릅니다. 한 초기점만 표시하는 지도에도 적용됩니다."
        )
        for k, title in enumerate(("WLS 1회", "GN", "LM")):

            def get(key):
                return r["metrics"][key][k, b, j, i]

            row_values = [
                title,
                percent(np.nanmean(self.checked["screened_success"][k, b])),
                percent(get("success")),
                percent(get("failure")),
                num(get("rmse")),
                num(get("p95")),
                percent(get("separation")),
                f"{int(get('ok_count'))} / {cfg['trials']}" if active else "—",
            ]
            for c, text in enumerate(row_values):
                item = self.cells[k + 1, c]
                item.setText(text)
                item.setToolTip(text)
        if not active:
            self.warn.setText(
                "중앙 제외 영역 또는 이론상 무효 셀입니다. 이 셀의 모의시험은 수행하지 않았습니다."
            )
        else:
            self.warn.setText(
                f"첫 비율은 전체 채택 후 달성률입니다. 나머지는 선택 셀 원본입니다. 목표 ≤ {num(self.project['threshold'])} m · 원본 RMSE와 P95에 이탈 해 포함"
            )

    def show_samples(self):
        if not self.result:
            return
        r = self.result
        j, i = self.indices
        xy = np.array(self.selected)
        detail = QDialog(self)
        detail.setWindowTitle("AnchorLab  ·  선택 셀 표본")
        detail.resize(950, 580)
        l = layout(detail, pad=16, gap=12)
        l.addWidget(
            label(
                f"선택 셀   ({num(xy[0])}, {num(xy[1])}) m    /    이론 RMSE {num(r['theory'][j, i])} m",
                "section",
            )
        )
        method = combo(NAMES)
        method.setCurrentIndex(self.method.currentIndex())
        initial = combo(["초기점 1", "초기점 2"])
        initial.setCurrentIndex(self.start_index.currentIndex())
        counts = label("", "quiet")
        l.addLayout(row(method, initial, None, counts))
        table = QTableWidget(r["config"]["trials"], 8)
        table.setHorizontalHeaderLabels(
            [
                "번호",
                "종료 상태",
                "두 해 판정",
                "추정 X (m)",
                "추정 Y (m)",
                "오차 (m)",
                "반복",
                "원본 목표",
            ]
        )
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.verticalHeader().hide()
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        l.addWidget(table)
        l.addWidget(
            label(
                "ok는 한 번의 계산 완료입니다. 두 해 판정은 계산 실패 → 범위 이탈 → 해 불일치 → 채택 순으로 결정합니다.",
                "quiet",
            )
        )
        raw = r["raw"]

        def refresh():
            idx = (method.currentIndex(), initial.currentIndex(), j, i)
            status = raw["status"][idx]
            counts.setText("    ".join(f"{key} {n}" for key, n in Counter(status).items()))
            for k, (pt, st, it) in enumerate(zip(raw["xy"][idx], status, raw["iterations"][idx])):
                error = float(np.linalg.norm(pt - xy)) if st == "ok" else None
                hit = error is not None and error <= self.project["threshold"]
                for col, s in enumerate(
                    (
                        str(k + 1),
                        str(st),
                        KOREAN[int(self.decisions[idx[0], j, i, k])],
                        num(pt[0]),
                        num(pt[1]),
                        num(error),
                        str(it),
                        "달성" if hit else "미달",
                    )
                ):
                    t = QTableWidgetItem(s)
                    t.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    table.setItem(k, col, t)

        method.currentIndexChanged.connect(refresh)
        initial.currentIndexChanged.connect(refresh)
        refresh()
        detail.exec()
        detail.deleteLater()

    def write_run(self, folder):
        if self.busy or not self.result:
            raise ValueError("내보낼 완료 결과가 없습니다.")
        image = QByteArray()
        buffer = QBuffer(image)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not self.grab().save(buffer, "PNG"):
            raise OSError("화면 캡처를 저장할 수 없습니다.")
        buffer.close()
        return export_trials(folder, self.project, self.result, bytes(image))

    def save_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, "시험 결과를 저장할 상위 폴더")
        if not folder:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            target = self.write_run(folder)
            self.runtime.setText("저장 완료   " + target.name)
            self.runtime.setToolTip(str(target))
        except Exception as exc:
            QMessageBox.warning(self, "저장 실패", str(exc))
        finally:
            QApplication.restoreOverrideCursor()

    def load_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, "manifest.json이 있는 시험 폴더")
        if not folder:
            return
        try:
            self.read_run(folder)
        except Exception as exc:
            QMessageBox.warning(self, "불러오기 실패", str(exc))

    def read_run(self, folder):
        if self.busy:
            raise ValueError("시험을 먼저 중지하세요.")
        project, r = load_trials(folder)
        cfg = r["config"]
        xyz, _, _, axis, _, pred, area, mask = prepare(project, cfg)
        n, trials = cfg["n"], cfg["trials"]
        shape = (3, 2, n, n, trials)
        if (
            not np.array_equal(axis, r["axis"])
            or not np.array_equal(mask, r["mask"])
            or not np.allclose(r["theory"][mask], pred["rmse"][mask], rtol=1e-9, atol=1e-12)
            or r["starts"] != cfg["starts"]
            or cfg["threshold_m"] != project["threshold"]
            or cfg["radius_m"] != project["radius"]
            or cfg["tag_z_m"] != project["tag_z"]
            or cfg["noise"] != project["noise"]
            or cfg["reference"] != 0
            or cfg["observations"] != int(mask.sum()) * trials
            or cfg["eligible"] != int(mask.sum())
            or cfg["excluded"] != int((~area).sum())
            or cfg["invalid"] != int((area & ~mask).sum())
            or cfg["attempts"] != int(mask.sum()) * trials * 6
            or r["raw"]["xy"].shape != (*shape, 2)
            or r["raw"]["status"].shape != shape
            or r["raw"]["iterations"].shape != shape
            or r["raw"]["observations"].shape != (n, n, trials, len(xyz) - 1)
        ):
            raise ValueError("시험 정보가 저장된 좌표 또는 배열과 일치하지 않습니다.")
        self.project = project
        self.set_controls(cfg)
        self.describe()
        self.use_result(r, "저장본")
        self.go.setText("다시 실행")

    def shutdown(self):
        self.closing = True
        self.stop.set()
        self.pool.waitForDone()

    def done(self, code):
        self.shutdown()
        super().done(code)
