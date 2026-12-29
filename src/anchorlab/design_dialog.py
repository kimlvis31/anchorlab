"""Interactive design studio. Project changes only through explicit apply."""

from copy import deepcopy
import json
from pathlib import Path
from threading import Event
import numpy as np
from PySide6.QtCore import Qt, QRunnable, QThreadPool, QTimer, QByteArray, QBuffer, QIODevice
from PySide6.QtWidgets import (
    QDialog,
    QCheckBox,
    QSpinBox,
    QProgressBar,
    QScrollArea,
    QGridLayout,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QFileDialog,
    QMessageBox,
    QSizePolicy,
)
from .window import widget, layout, label, btn, row, Spin, STYLE
from .charts import num
from .trial_dialog import combo, EXTRA, WorkerSignals
from .design import default_config, polygon
from .design_io import export_design, load_config
from .design_charts import DesignMaps
from .audit import study
from .model import parameters
from .engine import predict

OBJECTIVES = {
    "mean": "평균 RMSE 최소",
    "p95": "P95 RMSE 최소",
    "max": "최대 RMSE 최소",
    "coverage": "목표 면적 최대",
    "robust": "단일 고장 최악 평균 최소",
}
KINDS = ("evaluation", "installation", "forbidden")
INTS = {"n": (3, 61), "budget": (2, 400), "seed": (0, 2147483647), "draws": (1, 100)}
SIZES = {"spacing": 300, "xy_sigma": 10, "z_sigma": 10}
SIDES = ("before", "after")


def checked_config(project, cfg):
    if (
        not isinstance(cfg, dict)
        or set(cfg) != set(default_config(project))
        or cfg["objective"] not in OBJECTIVES
    ):
        raise ValueError("설계 조건 파일의 항목이나 목표가 맞지 않습니다.")
    cfg = deepcopy(cfg)
    for key, (lo, hi) in INTS.items():
        if type(cfg[key]) is not int or not lo <= cfg[key] <= hi:
            raise ValueError(f"{key} 허용 범위는 {lo}~{hi}입니다.")
    for key, hi in SIZES.items():
        if (
            type(cfg[key]) not in (int, float)
            or not 0 <= cfg[key] <= hi
            or round(cfg[key], 6) != cfg[key]
        ):
            raise ValueError(f"{key}는 0~{hi} m, 소수점 6자리까지 허용합니다.")
    ids = {a["id"] for a in project["layouts"][project["active"]]["anchors"] if a["enabled"]}
    if not isinstance(cfg["fixed"], list) or not set(cfg["fixed"]) <= ids:
        raise ValueError("고정 목록에는 현재 배치의 활성 앵커만 사용할 수 있습니다.")
    if not isinstance(cfg["forbidden"], list) or len(cfg["forbidden"]) > 20:
        raise ValueError("설치 금지 영역은 최대 20개입니다.")

    def check(p):
        if not isinstance(p, list) or len(p) > 64:
            raise ValueError("영역은 꼭짓점 64개까지 지정할 수 있습니다.")
        v = polygon(p)
        if np.max(np.abs(v)) > project["radius"] + 1e-9:
            raise ValueError("영역이 현재 평가 범위보다 큽니다. 원본 프로젝트를 먼저 여세요.")
        return np.clip(v, -project["radius"], project["radius"]).tolist()

    for key in KINDS[:2]:
        cfg[key] = check(cfg[key])
    cfg["forbidden"] = [check(p) for p in cfg["forbidden"]]
    return cfg


class Task(QRunnable):
    def __init__(self, p, cfg, stop, signals):
        super().__init__()
        self.p, self.cfg, self.stop, self.signals = p, cfg, stop, signals

    def run(self):
        try:
            r = study(self.p, self.cfg, cancelled=self.stop.is_set, progress=self.signals.percent.emit)
        except InterruptedError:
            self.signals.finished.emit(None, "계산을 취소했습니다.")
        except Exception as exc:
            self.signals.finished.emit(None, str(exc))
        else:
            self.signals.finished.emit(r, "")


class DesignDialog(QDialog):
    def __init__(self, project, parent=None, *, auto=True):
        super().__init__(parent)
        self.project = deepcopy(project)
        self.base = self.project["layouts"][self.project["active"]]
        self.cfg = default_config(project)
        self.busy = self.closing = False
        self.result = None
        self.kind = None
        self.points = []
        self.stop = Event()
        self.pool = QThreadPool(self)
        self.signals = WorkerSignals(self)
        self.setWindowTitle("AnchorLab    /    배치 설계")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1380, 900)
        self.setStyleSheet(STYLE + EXTRA)
        self.loading = True
        shell = layout(self, gap=0)
        head = widget("head")
        bar = layout(head, True, pad=11, gap=9)
        bar.addWidget(label("AnchorLab", "brand"))
        bar.addWidget(label("  BETA  03", "mark"))
        bar.addWidget(
            label(f"     배치 설계     /     {'AB'[project['active']]}     ·     XY 좌표 최적화", "fine")
        )
        bar.addStretch()
        self.load_btn = btn("조건 열기", self.load, "file")
        self.save_btn = btn("조건 저장", self.save, "file")
        self.export_btn = btn("보고서 내보내기", self.export, "file")
        self.apply_btn = btn(
            "제안 배치 적용",
            self.accept,
            "export",
            "현재 배치에 적용하고 창을 닫습니다. 주 화면에서 Ctrl+Z로 되돌릴 수 있습니다.",
        )
        for b in [
            self.load_btn,
            self.save_btn,
            self.export_btn,
            self.apply_btn,
            btn("닫기", self.reject, "file"),
        ]:
            bar.addWidget(b)
        shell.addWidget(head)
        work = layout(horiz=True, gap=0)
        shell.addLayout(work, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(295)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        side = widget("side")
        scroll.setWidget(side)
        work.addWidget(scroll)
        self.side(layout(side, pad=13, gap=8))
        body = layout(pad=12, gap=9)
        work.addLayout(body, 1)
        self.body(body)
        self.signals.percent.connect(self.progress.setValue)
        self.signals.finished.connect(self.finish)
        self.set_config(self.cfg)
        if auto:
            QTimer.singleShot(0, self.run)

    def side(self, col):
        p = self.project
        col.addLayout(row(label("설계 조건", "section"), None, label(f"±{num(p['radius'])} m", "live")))
        self.controls = widget("side")
        a = layout(self.controls, gap=7)
        col.addWidget(self.controls)
        self.goal = combo(list(OBJECTIVES.values()))
        self.goal.currentIndexChanged.connect(self.invalidate)
        a.addWidget(self.goal)
        self.fields = {}

        def field(key, title):
            if key in INTS:
                w = QSpinBox()
                w.setRange(*INTS[key])
                w.setKeyboardTracking(False)
            else:
                w = Spin(0, SIZES[key], 6, 0.001)
            self.fields[key] = w
            w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            w.valueChanged.connect(self.invalidate)
            pair = row(label(title, "quiet"), w)
            pair.setStretch(0, 5)
            pair.setStretch(1, 4)
            a.addLayout(pair)

        field("n", "한 축 셀 수")
        field("budget", "탐색 시도 수")
        field("seed", "난수 시드")
        field("spacing", "최소 간격 (m)")
        a.addWidget(label("고정할 앵커", "heading"))
        self.fixed = {}
        grid = QGridLayout()
        for item in self.base["anchors"]:
            if not item["enabled"]:
                continue
            k = len(self.fixed)
            c = QCheckBox(item["id"])
            self.fixed[item["id"]] = c
            c.toggled.connect(self.invalidate)
            grid.addWidget(c, k // 4, k % 4)
        a.addLayout(grid)
        a.addWidget(widget("ruler"))
        a.addWidget(label("영역 그리기", "heading"))
        self.kind_box = combo(["평가 영역", "설치 가능 영역", "설치 금지 영역"])
        self.draw = btn("그리기", self.begin, "small")
        self.clear = btn(
            "초기화",
            self.reset_area,
            "small",
            "선택한 종류를 초기화합니다. 금지 영역은 전체 해제합니다.",
        )
        a.addLayout(row(self.kind_box, self.draw, self.clear))
        self.tools = widget("side")
        t = layout(self.tools, True)
        for b in [
            btn("점 취소", self.pop, "small"),
            btn("영역 완성", self.complete, "small"),
            btn("취소", self.abort, "small"),
        ]:
            t.addWidget(b)
        a.addWidget(self.tools)
        self.poly_note = label("", "quiet")
        self.poly_note.setWordWrap(True)
        a.addWidget(self.poly_note)
        a.addWidget(widget("ruler"))
        a.addWidget(label("설치 오차 시험", "heading"))
        field("xy_sigma", "X, Y 각 σ (m)")
        field("z_sigma", "높이 σ (m)")
        field("draws", "설치 반복 수")
        col.addStretch()
        self.go = btn("최적 배치 탐색", self.run, "go")
        col.addWidget(self.go)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        col.addWidget(self.progress)
        self.info = label("", "note")
        self.info.setWordWrap(True)
        col.addWidget(self.info)
        col.addWidget(
            label(f"목표 {num(p['threshold'])} m   ·   태그 높이 {num(p['tag_z'])} m", "quiet")
        )

    def body(self, a):
        self.mode = combo(
            ["이론 RMSE", "설치 오차 포함 RMSE"]
            + [f"{name} 고장 · RMSE" for name in self.fixed]
            + ["GN 목표 미달률"]
        )
        self.log = QCheckBox("로그 척도")
        self.log.setChecked(True)
        self.view_status = label("", "live")
        a.addLayout(row(self.mode, self.log, None, self.view_status))
        self.mode.currentIndexChanged.connect(self.render)
        self.log.toggled.connect(self.render)
        card = widget()
        ar = layout(card, pad=9, gap=4)
        a.addWidget(card, 1)
        self.maps = DesignMaps()
        self.maps.vertex.connect(self.add)
        self.maps.picked.connect(self.pick)
        ar.addWidget(self.maps, 1)
        self.hint = label("", "quiet")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setWordWrap(True)
        ar.addWidget(self.hint)
        board = widget()
        a.addWidget(board)
        detail = layout(board, pad=10, gap=6)
        self.table_mode = combo(
            ["설계 요약", "내부 · 외부", "단일 앵커 고장", "비선형 검증", "앵커 좌표"]
        )
        self.table_mode.currentIndexChanged.connect(self.table_data)
        self.caption = label("", "quiet")
        self.caption.setWordWrap(False)
        detail.addLayout(row(self.table_mode, None, self.caption))
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(25)
        self.table.setAlternatingRowColors(True)
        self.table.setFixedHeight(132)
        detail.addWidget(self.table)
        self.risk = label("", "quiet")
        self.risk.setWordWrap(True)
        detail.addWidget(self.risk)

    def set_config(self, cfg):
        cfg = checked_config(self.project, cfg)
        self.loading = True
        self.cfg = cfg
        self.goal.setCurrentIndex(list(OBJECTIVES).index(cfg["objective"]))
        for k, w in self.fields.items():
            w.setValue(cfg[k])
        for key, c in self.fixed.items():
            c.setChecked(key in cfg["fixed"])
        self.loading = False
        self.abort()
        self.invalidate()

    def options(self):
        return {
            **deepcopy(self.cfg),
            **{k: w.value() for k, w in self.fields.items()},
            "objective": list(OBJECTIVES)[self.goal.currentIndex()],
            "fixed": [k for k, c in self.fixed.items() if c.isChecked()],
        }

    def explain(self, text, bad=False):
        self.info.setText(text)
        self.info.setStyleSheet("color:#993807;background:#fff0df;" if bad else "")

    def begin(self):
        self.kind = KINDS[self.kind_box.currentIndex()]
        self.points = []
        self.invalidate()
        self.draft()

    def draft(self):
        editing = self.kind is not None
        self.tools.setVisible(editing)
        for b in [self.draw, self.kind_box, self.clear, self.load_btn, self.save_btn, self.go]:
            b.setEnabled(not editing)
        if editing:
            self.poly_note.setText(f"지도에 꼭짓점 3개 이상을 찍으세요. 현재 {len(self.points)}개")
        else:
            self.poly_note.setText(
                f"평가 {len(self.cfg['evaluation'])}점  ·  설치 {len(self.cfg['installation'])}점  ·  금지 {len(self.cfg['forbidden'])}곳"
            )
        self.maps.set_draft(self.kind, self.points)

    def add(self, x, y):
        if self.kind and len(self.points) < 64:
            self.points.append([round(x, 6), round(y, 6)])
            self.draft()

    def pop(self):
        if self.points:
            self.points.pop()
        self.draft()

    def abort(self):
        self.kind = None
        self.points = []
        self.draft()

    def complete(self):
        cfg = self.options()
        if self.kind == "forbidden":
            cfg["forbidden"].append(self.points)
        else:
            cfg[self.kind] = self.points
        try:
            self.set_config(cfg)
        except ValueError:
            self.explain(
                "서로 다른 점 3개 이상으로 선이 겹치지 않는 영역을 그리세요. 금지 영역은 최대 20개입니다.",
                True,
            )

    def reset_area(self):
        key = KINDS[self.kind_box.currentIndex()]
        self.cfg[key] = default_config(self.project)[key]
        self.draft()
        self.invalidate()

    def invalidate(self):
        if self.loading or self.busy:
            return
        self.result = None
        self.export_btn.setEnabled(False)
        self.apply_btn.setEnabled(False)
        self.progress.setValue(0)
        self.view_status.setText("설계 대기")
        self.explain(
            "조건을 확인하고 탐색을 실행하세요. 앵커 개수와 높이는 주 화면에서 바꿀 수 있습니다."
        )
        self.render()
        self.table_data()

    def run(self):
        if self.closing or self.kind:
            return
        if self.busy:
            self.stop.set()
            self.go.setEnabled(False)
            return
        self.invalidate()
        self.cfg = checked_config(self.project, self.options())
        self.busy = True
        self.stop = Event()
        self.go.setText("계산 취소")
        for w in [self.controls, self.load_btn, self.save_btn]:
            w.setEnabled(False)
        self.view_status.setText("탐색 및 검증 중")
        self.explain("제약에 맞는 배치를 찾고 같은 거리 잡음으로 기존 배치와 제안 배치를 검증합니다.")
        self.pool.start(Task(deepcopy(self.project), deepcopy(self.cfg), self.stop, self.signals))

    def finish(self, r, error):
        if self.closing:
            return
        self.busy = False
        for w in [self.controls, self.load_btn, self.save_btn, self.go]:
            w.setEnabled(True)
        self.go.setText("다시 탐색")
        if r is None or self.stop.is_set():
            self.invalidate()
            self.explain(
                "계산을 취소했습니다."
                if self.stop.is_set()
                else {
                    "no feasible layout found within search budget": "제약에 맞는 배치를 찾지 못했습니다. 영역, 고정 앵커, 최소 간격을 확인하거나 시도 수를 늘리세요.",
                    "evaluation mask has no cells": "평가 영역에 셀이 없습니다. 격자와 제외 영역을 확인하세요.",
                    "need at least three uniquely identified active anchors": "활성 앵커가 3개 이상 필요합니다.",
                }.get(error, error),
                True,
            )
            return
        self.result = r
        self.progress.setValue(100)
        self.export_btn.setEnabled(True)
        self.apply_btn.setEnabled(r["recommended"])
        self.view_status.setText(
            f"제약 충족 {r['evaluated']} / {self.cfg['budget']}회   ·   {int(r['mask'].sum()):,}셀"
        )
        a, b = (r[k]["audit"] for k in SIDES)
        self.explain(
            f"GN 채택 후 목표 달성률\n{a['success']:.2f}%   →   {b['success']:.2f}%   ·   각 {a['attempts']:,}쌍"
        )
        self.render()
        self.table_data()

    def render(self):
        r = self.result
        index = self.mode.currentIndex()
        self.key = "install_rmse" if index == 1 else "rmse"
        self.mode.setEnabled(bool(r))
        percent = bool(r) and index == self.mode.count() - 1
        self.log.setVisible(not percent)
        if r:
            panels = []
            for side, name in zip(SIDES, ["기존 배치", "제안 배치"]):
                layout_data = deepcopy(r[side]["layout"])
                values = r[side][self.key]
                if percent:
                    values = np.full(r["mask"].shape, np.nan)
                    values[r["mask"]] = 100 * (~r[side]["audit_hit"]).mean(axis=1)
                elif index >= 2:
                    failed = r[side]["failures"][index - 2]["id"]
                    values = r[side]["failure_rmse"][index - 2]
                    for a in layout_data["anchors"]:
                        if a["id"] == failed:
                            a["enabled"] = False
                    name += f"    /    {failed} 고장"
                panels.append((name, values, layout_data))
            axis = r["axis"]
            self.hint.setText(
                "같은 범례와 평가 셀 사용   ·   흰 실선은 평가 영역, 남색 점선은 설치 영역, 빨간 선은 금지 영역"
            )
        else:
            n = self.fields["n"].value()
            axis = (2 * np.arange(n) + 1 - n) * self.project["radius"] / n
            try:
                a, kw = parameters(self.project, self.project["active"])
                values = predict(a, np.stack(np.meshgrid(axis, axis), axis=-1), **kw)["rmse"]
            except ValueError:
                values = np.full((n, n), np.nan)
            panels = [("기존 배치   /   이론 RMSE 미리보기", values, self.base)]
            self.hint.setText(
                "흰 실선은 평가 영역, 남색 점선은 설치 영역, 빨간 선은 설치 금지 영역입니다."
            )
        self.maps.set_data(
            axis, panels, self.options(), self.log.isChecked(), unit="%" if percent else "m"
        )
        if percent:
            self.hint.setText(
                "빨강은 8쌍 모두 미달한 셀입니다. 셀을 눌러 제안 배치의 미달 사유를 확인하세요."
            )

    def pick(self, x, y):
        self.maps.set_selected(x, y)
        if not self.result:
            return
        axis = self.result["axis"]
        j, i = int(np.argmin(abs(axis - y))), int(np.argmin(abs(axis - x)))
        v = [num(values[j, i]) for _, values in self.maps.panels]
        if not self.result["mask"][j, i]:
            self.hint.setText("평가 대상에서 제외된 셀입니다.")
            return
        unit = self.maps.unit
        desc = f"({num(x)}, {num(y)}) m    ·    기존 {v[0]} {unit}    →    제안 {v[1]} {unit}"
        if unit == "%":
            idx = int(np.count_nonzero(self.result["mask"].ravel()[: j * len(axis) + i]))
            post = self.result["after"]
            n, f, o, s = np.bincount(post["audit_code"][idx], minlength=4)
            desc += f"    ·    제안 미달  실패 {f} / 이탈 {o} / 불일치 {s} / 오차 초과 {n - post['audit_hit'][idx].sum()}"
        self.hint.setText(desc)

    def table_data(self):
        t = self.table
        t.clear()
        self.caption.clear()
        self.risk.clear()
        r = self.result
        if not r:
            t.setColumnCount(0)
            t.setRowCount(0)
            self.caption.setText("탐색 후 같은 영역에서 두 배치를 비교합니다.")
            return
        self.risk.setText(
            (
                "GN 검증에서 채택률과 목표 달성률이 유지되거나 개선됐습니다."
                if r["recommended"]
                else "GN 검증에서 채택률 또는 목표 달성률이 하락했거나 달성이 없어 적용을 보류했습니다."
            )
            + "  모의시험 결과이며 전역 최적성은 보장하지 않습니다."
        )
        self.risk.setStyleSheet("color:#137467" if r["recommended"] else "color:#ac4010")
        rows = []
        mode = self.table_mode.currentIndex()

        def pct(v):
            return "—" if not np.isfinite(v) else f"{v:.2f}%"

        heads = ["배치", "유효 / 전체", "평균 (m)", "P95 (m)", "최대 (m)", "목표 면적"]

        def stats(title, s):
            rows.append(
                [
                    title,
                    f"{s['valid']} / {s['cells']}",
                    num(s["mean"]),
                    num(s["p95"]),
                    num(s["max"]),
                    pct(s["coverage"]) if s["cells"] else "—",
                ]
            )

        for k, title in zip(SIDES, ["기존", "제안"]):
            part = r[k]
            if mode == 0:
                self.caption.setText(
                    "설치 행은 위치 오차를 포함한 선형 예측입니다."
                    if r["before"]["feasible"]
                    else "기존 배치는 지정한 설치 제약을 벗어납니다."
                )
                stats(title, part["stats"])
                stats(title + " · 설치", part["installation"])
            if mode == 1:
                self.caption.setText("배치마다 활성 앵커의 볼록껍질을 기준으로 구분합니다.")
                stats(title + " · 내부", part["inside"])
                stats(title + " · 외부", part["outside"])
            if mode == 2:
                self.caption.setText("앵커 한 대를 끄고 동일한 영역을 다시 계산합니다.")
                for f in part["failures"]:
                    stats(title + " · " + f["id"], f)
            if mode == 3:
                self.caption.setText("셀당 8쌍 · GN 두 초기점 · 0.01 m 이내 일치 · 분모는 전체 시도")
                heads = [
                    "배치",
                    "시도 쌍",
                    "계산 실패",
                    "범위 이탈",
                    "해 불일치",
                    "채택",
                    "채택 후 달성",
                ]
                z = part["audit"]
                rows.append(
                    [
                        title,
                        str(z["attempts"]),
                        *[
                            pct(z[m])
                            for m in ["failure", "outside", "disagreement", "accepted", "success"]
                        ],
                    ]
                )
        if mode == 4:
            heads = ["활성 앵커", "기존 X (m)", "기존 Y (m)", "제안 X (m)", "제안 Y (m)", "높이 (m)"]
            self.caption.setText("제안 적용 시 선택 배치의 XY만 바뀝니다. Ctrl+Z로 복구할 수 있습니다.")
            for a, b in zip(r["before"]["layout"]["anchors"], r["after"]["layout"]["anchors"]):
                if a["enabled"]:
                    rows.append([a["id"], *[num(v) for v in [a["x"], a["y"], b["x"], b["y"], a["z"]]]])
        t.setColumnCount(len(heads))
        t.setHorizontalHeaderLabels(heads)
        t.setRowCount(len(rows))
        for i, items in enumerate(rows):
            for j, value in enumerate(items):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setToolTip(value)
                t.setItem(i, j, item)

    def load(self):
        path, _ = QFileDialog.getOpenFileName(self, "설계 조건 열기", "", "JSON (*.json)")
        if path:
            try:
                self.set_config(load_config(path))
            except Exception as e:
                QMessageBox.warning(self, "열기 실패", str(e))

    def save(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "설계 조건 저장", "design-config.json", "JSON (*.json)"
        )
        if path:
            try:
                Path(path).write_text(
                    json.dumps(self.options(), ensure_ascii=False, indent=2), encoding="utf-8"
                )
            except OSError as e:
                QMessageBox.warning(self, "저장 실패", str(e))

    def write_run(self, folder):
        if self.busy or not self.result:
            raise ValueError("먼저 탐색을 실행하세요.")
        data = QByteArray()
        buf = QBuffer(data)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        if not self.grab().save(buf, "PNG"):
            raise OSError("화면 저장 실패")
        buf.close()
        return export_design(folder, self.project, self.cfg, self.result, bytes(data))

    def export(self):
        folder = QFileDialog.getExistingDirectory(self, "설계 보고서를 저장할 상위 폴더")
        if folder:
            try:
                dest = self.write_run(folder)
                self.explain("보고서 저장 완료\n" + dest.name)
                self.info.setToolTip(str(dest))
            except Exception as e:
                QMessageBox.warning(self, "내보내기 실패", str(e))

    def shutdown(self):
        self.closing = True
        self.stop.set()
        self.pool.waitForDone()

    def done(self, code):
        self.shutdown()
        super().done(code)
