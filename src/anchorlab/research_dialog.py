"""Separate known-clock workspace. No mutation of the TDoA project."""

import csv
import hashlib
import json
import platform
from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QMessageBox,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QWidget,
)

from . import __version__
from .observation_panel import ObservationPanel
from .range_study import (
    CORNERS,
    DISTRIBUTIONS,
    crossings,
    evaluate,
    profile,
    range_field,
    reference,
    transition,
)
from .research_charts import ProfileChart, ReversalChart
from .reversal import simulate
from .surface import Surface
from .window import STYLE, Spin, btn, label, layout, row


def spin(low, high, value, dp=3, step=0.01, width=90):
    box = Spin(low, high, dp, step)
    box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    box.setFixedWidth(width)
    box.setValue(value)
    return box


def combo(*names):
    box = QComboBox()
    box.addItems(names)
    return box


def status(text=""):
    info = label(text, "quiet")
    info.setWordWrap(True)
    return info


class Batch(QThread):
    progress = Signal(int)

    def __init__(self, tasks, parent):
        super().__init__(parent)
        self.tasks = tasks
        self.rows = []
        self.problem = None

    def run(self):
        try:
            for task in self.tasks:
                if self.isInterruptionRequested():
                    break
                self.rows.append(simulate(*task))
                self.progress.emit(len(self.rows))
        except Exception as exc:  # noqa: BLE001 - relay worker failures to GUI
            self.problem = str(exc)


class ResearchDialog(QDialog):
    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = project
        self.job = None
        self.setWindowTitle(f"AnchorLab {__version__}   ·   절대거리 연구실")
        self.resize(1250, 820)
        self.setStyleSheet(
            STYLE
            + """
        QDialog {background:#eef4f8;}
        QTabWidget::pane{background:white;border:1px solid #cedde5;}
        QTabBar::tab{background:#deebf1;padding:9px 18px;font-weight:bold;}
        QTabBar::tab:selected{background:#143d54;color:white;}
        """
        )
        base = layout(self, pad=14, gap=10)
        base.addLayout(
            row(
                label("절대거리 연구실", "heading"),
                label("시계 오프셋 없음   /   독립 거리 오차   /   2D", "live"),
                None,
                btn("분석 묶음 저장", self.save, "export"),
                btn("닫기", self.reject),
            )
        )
        self.tabs = QTabWidget()
        base.addWidget(self.tabs, 1)

        def page(name):
            w = QWidget()
            self.tabs.addTab(w, name)
            return layout(w, pad=13, gap=9)

        grid = page("01   역전 영역")
        section = page("02   단면과 기울기")
        surface = page("03   절대거리 3D")
        self.observations = ObservationPanel()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.observations)
        self.tabs.addTab(scroll, "04   거리 로그와 안테나")
        self.side = spin(0.01, 100, 1.0, 3, 0.1)
        self.noise = spin(0.00001, 20, 0.1, 6, 0.01, 115)
        self.angle = spin(0, 45, 30, 2, 1)
        self.extent = spin(0.72, 100, 3.0, 2, 0.1)
        self.eps = spin(0.1, 8, 5, 1, 0.5)
        self.dist = combo("정규분포", "균등분포")
        self.count = combo("256", "1024", "4096", "8192", "32768")
        self.count.setCurrentIndex(3)
        self.seed = QSpinBox()
        self.seed.setRange(0, 2147483647)
        self.seed.setValue(20261230)
        self.grid_mode = combo("현재 한 점", "빠른 지도  12 × 8", "전체 지도  45 × 32")
        self.run_btn = btn("모의시험", self.compute, "export")
        self.stop_btn = btn("중지", self.stop)
        self.stop_btn.setEnabled(False)
        self.load_btn = btn("기본 지도 복원", self.load_reference)
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(125)
        self.progress.hide()
        self.info = status()
        self.info.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self.point = status()
        self.heat = ReversalChart()
        self.heat.picked.connect(self.pick_cell)
        grid.addLayout(
            row(
                self.dist,
                self.load_btn,
                None,
                label("표본"),
                self.count,
                label("시드"),
                self.seed,
                self.grid_mode,
                self.run_btn,
                self.stop_btn,
            )
        )
        grid.addLayout(row(self.info, self.progress))
        grid.addWidget(self.heat, 1)
        grid.addWidget(self.point)
        grid.addWidget(
            status(
                "A는 1차 이론의 첫 봉우리, B는 외접원 최솟점입니다. 같은 잡음으로 두 지점을 비교합니다. 45°에서는 B가 앵커와 겹칩니다. 음수 거리도 포함합니다. 셀 클릭으로 입력을 바꾸고 ‘현재 한 점’으로 재계산하세요."
            )
        )
        self.line = ProfileChart()
        self.metrics = status()
        section.addLayout(
            row(
                label("단면 최대 r/L"),
                self.extent,
                label("허용 편차 ε (%)"),
                self.eps,
                None,
                label("0° 변의 중앙   ·   45° 꼭짓점", "quiet"),
            )
        )
        section.addWidget(self.line, 1)
        section.addWidget(self.metrics)
        self.map = Surface()
        self.map_mode = combo(
            "정사각형 네 모서리", "프로젝트 배치 A", "프로젝트 배치 B"
        )
        self.radius = spin(0.01, 500, 1.2, 3, 0.2)
        self.height_scale = spin(0.1, 5, 1.0, 1, 0.1)
        self.map_info = status()
        surface.addLayout(
            row(
                self.map_mode,
                label("반폭 (m)"),
                self.radius,
                label("높이 배율"),
                self.height_scale,
                btn("시점 초기화", self.map.reset_view),
                None,
                label("휠 확대 · 드래그 회전", "quiet"),
            )
        )
        surface.addWidget(self.map, 1)
        surface.addWidget(self.map_info)
        self.geometry_bar = QWidget()
        bar = layout(self.geometry_bar, True, 0)
        self.conditions = label("", "live")
        bar.addLayout(
            row(
                label("정사각형 L (m)"),
                self.side,
                label("거리 σᵣ (m)"),
                self.noise,
                label("방위각 θ (°)"),
                self.angle,
                None,
                self.conditions,
            )
        )
        base.addWidget(self.geometry_bar)
        self.tabs.currentChanged.connect(self.tab_changed)
        self.last_point = None
        self.map.zoomRequested.connect(
            lambda f: self.radius.setValue(self.radius.value() * f)
        )
        self.map.picked.connect(self.pick)
        self.height_scale.valueChanged.connect(self.map.set_height)
        for w in (self.side, self.noise, self.angle, self.extent, self.eps):
            w.valueChanged.connect(self.update_profile)
        for w in (self.side, self.noise, self.radius):
            w.valueChanged.connect(self.update_map)
        self.map_mode.currentIndexChanged.connect(self.update_map)
        self.dist.currentIndexChanged.connect(self.load_reference)
        self.update_profile()
        self.update_map()
        self.load_reference()

    @property
    def busy(self):
        return self.job is not None

    def tab_changed(self, i):
        self.geometry_bar.setVisible(i != 3)
        self.side.setEnabled(i != 2 or self.map_mode.currentIndex() == 0)
        self.angle.setEnabled(i != 2)
        self.conditions.setVisible(i != 2)

    def update_profile(self):
        length, sigma, theta = self.side.value(), self.noise.value(), self.angle.value()
        eps = self.eps.value() / 100
        self.values = profile(theta, self.extent.value())
        self.line.set_data(*self.values, eps)
        _, _, _, a, b = self.values
        self.conditions.setText(
            f"η = σᵣ/L = {sigma / length:.5g}    ·    원거리 기울기 {sigma / length:.5g} m/m"
        )
        points = (
            "45°에서는 첫 봉우리와 골짜기가 없고 앵커 위치의 미분이 정의되지 않습니다."
            if a is None
            else f"A   r = {a * length:.5g} m, RMSE = {sigma * float(evaluate(a, theta)[0]):.6g} m      |      B   r = {b * length:.5g} m, RMSE = {sigma:.6g} m"
        )
        self.metrics.setText(
            points
            + f"\n모든 방향에서 기울기의 상대 편차가 {eps:.1%} 이하인 범위는 r ≥ {length * transition(eps):.5g} m입니다.   d(RMSE)/dr = η D′"
        )
        self.last_point = None
        self.describe()

    def update_map(self):
        rad = self.radius.value()
        self.xy = np.linspace(-rad, rad, 101)
        i = self.map_mode.currentIndex()
        if i:
            anchors = [
                a for a in self.project["layouts"][i - 1]["anchors"] if a["enabled"]
            ]
            self.xyz = np.array([[a["x"], a["y"], a["z"]] for a in anchors], float)
            self.tag_z = self.project["tag_z"]
        else:
            self.xyz = np.column_stack((CORNERS * self.side.value(), np.zeros(4)))
            self.tag_z = 0.0
        self.field = (
            range_field(self.xyz, self.xy, self.xy, self.noise.value(), self.tag_z)
            if len(self.xyz) >= 2
            else np.full((101, 101), np.nan)
        )
        ok = self.field[np.isfinite(self.field)]
        limits = (float(ok.min()), float(ok.max())) if len(ok) else (0.0, 1.0)
        visible = [
            (str(k + 1), x, y)
            for k, (x, y, z) in enumerate(self.xyz)
            if max(abs(x), abs(y)) <= rad
        ]
        self.map.set_data(self.xy, self.xy, self.field, visible, None, limits)
        self.tab_changed(self.tabs.currentIndex())
        self.map_text = (
            f"독립 절대거리 · {len(self.xyz)}개 앵커 · 태그 z = {self.tag_z:g} m · 공통 σᵣ 적용 · 선형 축  {limits[0]:.5g} ~ {limits[1]:.5g} m · 계산 불가 {self.field.size - len(ok)}점"
            if len(ok)
            else "계산 가능한 격자점이 없습니다."
        )
        self.map_info.setText(self.map_text)

    def pick(self, x, y):
        i, j = [np.argmin(abs(self.xy - v)) for v in (x, y)]
        self.map.selected = self.xy[i], self.xy[j]
        self.map.update()
        self.map_info.setText(
            self.map_text
            + f"\n({self.xy[i]:.4g}, {self.xy[j]:.4g}) m   RMSE {self.field[j, i]:.6g} m"
        )

    @property
    def law(self):
        return DISTRIBUTIONS[self.dist.currentIndex()]

    def load_reference(self):
        self.last_point = None
        self.rows = reference(self.law)
        self.grid_source = "기본 지도"
        self.seed.setValue(int(self.rows[0]["seed"]))
        self.show_grid()

    def pick_cell(self, angle, eta):
        if not self.busy:
            self.angle.setValue(angle)
            self.noise.setValue(self.side.value() * eta)

    def show_grid(self):
        self.edges = list(crossings(self.rows))
        self.heat.scale_override = 0.0141 if self.grid_source == "기본 지도" else None
        self.heat.set_data(self.rows, self.dist.currentText())
        r = self.rows[0]
        n = sum(v["hi"] < 0 for v in self.rows)
        self.info.setText(
            f"{self.grid_source}    {len(self.rows):,}셀   ·   셀당 {int(r['samples']):,}회   ·   시드 {int(r['seed'])}   ·   95% 구간 전체가 음수인 셀 {n}개"
        )
        self.describe()

    def describe(self):
        if not hasattr(self, "rows"):
            return
        a, e = self.angle.value(), self.noise.value() / self.side.value()
        self.heat.selection = None
        self.heat.update()
        if a == 45:
            self.point.setText("45°에서 A/B 비교는 정의되지 않습니다.")
            return
        r = self.last_point
        prefix = "직접 계산"
        if r is None:
            r = min(
                self.rows,
                key=lambda q: (
                    ((q["angle_deg"] - a) / 45) ** 2 + ((q["eta"] - e) / 0.16) ** 2
                ),
            )
            prefix = (
                "가장 가까운 지도 셀"
                if abs(r["angle_deg"] - a) > 1e-9 or abs(r["eta"] - e) > 1e-9
                else "지도 셀"
            )
        if r is not self.last_point:
            self.heat.selection = (r["angle_deg"], r["eta"])
        boundary = "  ·  ".join(
            ("진입" if row["branch"] == "enter" else "이탈")
            + f" η ≈ {row['eta_zero']:.4f}"
            for row in self.edges
            if row["angle_deg"] == r["angle_deg"]
        )
        m = self.side.value() * 1000
        state = "역전" if r["hi"] < 0 else ("정순" if r["lo"] > 0 else "판정 유보")
        self.point.setText(
            f"{prefix}   {r['angle_deg']:g}°   η={r['eta']:.5g}   |   A {r['rmse_a'] * m:.3f} mm   B {r['rmse_b'] * m:.3f} mm   |   Δ {r['delta'] * m:+.3f} mm   [ {r['lo'] * m:+.3f}, {r['hi'] * m:+.3f} ]   {state}\n표본 {int(r['samples']):,} · 시드 {int(r['seed'])} · 음수 포함 A {r['neg_a']:.2%}, B {r['neg_b']:.2%} · 미해결 {int(r['unresolved'])}건    |    {boundary or '해당 각도의 경계 추정 없음'}"
        )

    def compute(self):
        mode = self.grid_mode.currentIndex()
        if mode == 0:
            if self.angle.value() >= 45:
                self.describe()
                return
            pts = [(self.angle.value(), self.noise.value() / self.side.value())]
        else:
            pts = [
                (a, round(e * 0.005, 12))
                for a in range(0, 45, 4 if mode == 1 else 1)
                for e in range(4 if mode == 1 else 1, 33, 4 if mode == 1 else 1)
            ]
        self.job = Batch(
            [
                (a, e, int(self.count.currentText()), self.seed.value(), self.law)
                for a, e in pts
            ],
            self,
        )
        self.job.finished.connect(self.finish)
        self.job.progress.connect(self.progress.setValue)
        self.progress.setRange(0, len(pts))
        self.progress.setValue(0)
        self.progress.show()
        self.set_running(True)
        self.job.start()

    def set_running(self, running):
        self.stop_btn.setEnabled(running)
        for w in (
            self.load_btn,
            self.run_btn,
            self.dist,
            self.grid_mode,
            self.seed,
            self.count,
            self.geometry_bar,
            self.tabs.tabBar(),
        ):
            w.setEnabled(not running)

    def stop(self):
        if self.job:
            self.job.requestInterruption()

    def finish(self):
        job = self.job
        if not job:
            return
        self.job = None
        self.set_running(False)
        self.progress.hide()
        if job.problem:
            QMessageBox.warning(self, "모의시험", job.problem)
        elif len(job.rows) == len(job.tasks):
            if len(job.rows) == 1:
                self.last_point = job.rows[0]
                self.describe()
            else:
                self.last_point = None
                self.rows = job.rows
                self.grid_source = "사용자 계산"
                self.show_grid()
        else:
            self.show_grid()
            self.info.setText("중지됨 · 이전 결과 유지    " + self.info.text())
        job.deleteLater()

    def shutdown(self):
        if self.job:
            self.stop()
            self.job.wait()

    def done(self, code):
        self.shutdown()
        super().done(code)

    def save(self):
        folder = QFileDialog.getExistingDirectory(self, "분석 결과의 상위 폴더")
        if folder:
            try:
                target = self.write_run(folder)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "저장 오류", str(exc))
            else:
                QMessageBox.information(self, "분석 묶음 저장", str(target))

    def write_run(self, folder):
        dest = Path(folder) / datetime.now().strftime("range-%Y%m%d-%H%M%S-%f")
        dest.mkdir(parents=True)

        def table(name, rows, fields=None):
            with (dest / name).open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fields or list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)

        table("grid.csv", self.rows)
        table(
            "boundaries.csv",
            list(crossings(self.rows)),
            [
                "angle_deg",
                "eta_zero",
                "eta_left",
                "eta_right",
                "branch",
                "eta_over_nearest",
                "both_significant",
                "unresolved_max",
            ],
        )
        if self.last_point:
            table("point.csv", [self.last_point])
        length = self.side.value()
        sigma = self.noise.value()
        u, d, s, a, b = self.values
        np.savetxt(
            dest / "profile.csv",
            np.column_stack((u, d, s, u * length, d * sigma, s * sigma / length)),
            delimiter=",",
            comments="",
            header="u,D,D_prime,r_m,linearized_rmse_m,slope",
        )
        x, y = np.meshgrid(self.xy, self.xy)
        np.savetxt(
            dest / "range_map.csv",
            np.column_stack((x.ravel(), y.ravel(), self.field.ravel())),
            delimiter=",",
            comments="",
            header="x_m,y_m,linearized_rmse_m",
        )
        for w, name in [
            (self.heat, "reversal"),
            (self.line, "profile"),
            (self.map, "surface"),
        ]:
            if not w.isVisible():
                w.resize(1120, 530)
            if not w.grab().save(str(dest / (name + ".png"))):
                raise OSError(name)
        config = {
            "version": __version__,
            "python": platform.python_version(),
            "numpy": np.__version__,
            "model": "known-clock independent ranges; synthetic",
            "distribution": self.law,
            "grid": self.grid_source,
            "angle_deg": self.angle.value(),
            "side_m": length,
            "sigma_m": sigma,
            "eta": sigma / length,
            "peak_u": a,
            "valley_u": b,
            "epsilon": self.eps.value() / 100,
            "transition_m": length * transition(self.eps.value() / 100),
            "map_anchors_m": self.xyz.tolist(),
            "map_tag_z_m": self.tag_z,
            "map_half_width_m": self.radius.value(),
            "map_height_scale": self.height_scale.value(),
            "profile_extent_u": self.extent.value(),
            "samples_per_cell": int(self.rows[0]["samples"]),
            "grid_seed": int(self.rows[0]["seed"]),
            "point_seed": int(self.last_point["seed"]) if self.last_point else None,
            "delta": "(RMSE_A-RMSE_B)/L; paired pointwise 95% MC intervals",
            "negative_ranges": "retained",
            "sha256": {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in dest.iterdir()
            },
        }
        (dest / "manifest.json").write_text(
            json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return dest
