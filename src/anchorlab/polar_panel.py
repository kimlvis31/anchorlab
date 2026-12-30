"""Interactive constant-radius TDoA predictions."""

from datetime import datetime
from pathlib import Path
import math

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import QWidget, QSlider, QCheckBox, QGridLayout, QScrollArea, QSizePolicy

from .charts import num
from .polar import angular_stats, polar_profile
from .polar_chart import PolarChart
from .polar_io import write_polar
from .storage import save_project
from .window import Spin, btn, label, layout, row, widget


class PolarPanel(QWidget):
    def __init__(self, radius):
        super().__init__()
        self.project = None
        self.profile = None
        self.radius = Spin(0.001, 100, 3, 0.1)
        self.radius.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.radius.setFixedWidth(100)
        self.radius.setValue(radius)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(-3000, 2000)
        self.slider.setToolTip("0.001 ~ 100 m  ·  정밀 조절은 숫자 입력")
        self.slider.valueChanged.connect(lambda v: self.radius.setValue(10 ** (v / 1000)))
        self.radius.valueChanged.connect(self.radius_changed)
        self.both = QCheckBox("A/B 겹쳐 보기")
        self.both.toggled.connect(self.draw)
        self.radius_changed()
        root = layout(self, gap=10)
        root.addLayout(
            row(
                label("측정 반경 (m)", "heading"),
                self.radius,
                self.slider,
                *[btn(f"{r} m", lambda v=r: self.radius.setValue(v), "small") for r in (1, 10, 30)],
                8,
                self.both,
            )
        )
        root.addWidget(widget("ruler"))
        body = layout(horiz=True, gap=8)
        root.addLayout(body, 1)
        self.chart = PolarChart()
        body.addWidget(self.chart, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(266)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body.addWidget(scroll)
        side = widget("side")
        scroll.setWidget(side)
        info = layout(side, pad=12, gap=9)
        self.angle = Spin(0, 359.9, 1, 0.1)
        self.angle.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.angle.setFixedWidth(96)
        self.angle.setWrapping(True)
        self.angle.setValue(90)
        self.angle.valueChanged.connect(self.inspect)
        self.chart.anglePicked.connect(self.select)
        info.addLayout(row(label("방위각 (°)", "heading"), None, self.angle))
        self.xy = label("", "quiet")
        info.addWidget(self.xy)
        self.blocks = {}
        self.opposite = {}
        for name in "AB":
            block = QWidget()
            box = layout(block, gap=6)
            box.addWidget(widget("ruler"))
            title = label("", "heading")
            title.setStyleSheet(f"color: {self.chart.COLORS[name]}")
            value = label("", "value")
            box.addLayout(row(title, None, value))
            opposite = label("")
            delta = label("", "quiet")
            box.addWidget(opposite)
            box.addWidget(delta)
            box.addSpacing(3)
            self.opposite[name] = opposite, delta
            detail = label("", "quiet")
            detail.setWordWrap(True)
            box.addWidget(detail)
            jumps = []
            for key in ("min", "max"):
                jump = btn("", lambda n=name, k=key: self.select(self.stats[n][k + "_deg"]), "small")
                box.addWidget(jump)
                jumps.append(jump)
            self.blocks[name] = block, title, value, detail, jumps
            info.addWidget(block)
        info.addStretch()
        note = label(
            "선택한 각도와 180° 반대쪽의 값을 비교합니다. 양수이면 선택한 방향의 값이 더 큽니다.",
            "quiet",
        )
        note.setWordWrap(True)
        info.addWidget(note)
        self.side = QWidget()
        aside = layout(self.side, gap=10)
        aside.addWidget(label("주요 방향별 예측", "heading"))
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setVerticalSpacing(6)
        aside.addLayout(self.grid)
        self.unit = label("", "quiet")
        self.grid.addWidget(self.unit, 0, 0)
        self.cells = {}
        for col, name in enumerate("AB", 1):
            title = label("배치 " + name, "heading")
            title.setStyleSheet(f"color: {self.chart.COLORS[name]}")
            labels = [title] + [label("") for _ in range(4)]
            self.cells[name] = labels
            for i, cell in enumerate(labels):
                self.grid.addWidget(cell, i, col, Qt.AlignmentFlag.AlignRight)
        for i, a in enumerate((0, 90, 180, 270), 1):
            self.grid.addWidget(
                btn(f"{a}°   {'→↑←↓'[i - 1]}", lambda v=a: self.select(v), "small"), i, 0
            )
        aside.addWidget(widget("ruler"))
        hint = label(
            "측정 반경은 원점 (0, 0)에서 태그까지의 수평 거리입니다. 그래프에서 선이 바깥쪽에 있을수록 선택한 지표가 큽니다.",
            "quiet",
        )
        hint.setWordWrap(True)
        aside.addWidget(hint)

    def reset(self, radius):
        self.angle.setValue(90)
        self.radius.setValue(radius)

    def radius_changed(self):
        with QSignalBlocker(self.slider):
            self.slider.setValue(round(1000 * math.log10(self.radius.value())))
        if self.project is not None:
            self.refresh(self.project, self.metric_name, self.logarithmic)

    def refresh(self, project, metric, log):
        self.project = project
        self.metric_name = metric
        self.logarithmic = log
        self.profile = polar_profile(project, self.radius.value())
        self.draw()

    def draw(self):
        if self.profile is None:
            return
        self.visible_names = list("AB") if self.both.isChecked() else ["AB"[self.project["active"]]]
        self.suffix = " m" if self.metric_name == "rmse" else " ×"
        self.unit.setText("RMSE (m)" if self.metric_name == "rmse" else "GDOP (×)")
        self.stats = {}
        curves = {}
        for i, name in enumerate("AB"):
            show = name in self.visible_names
            block, title, value, detail, jumps = self.blocks[name]
            block.setVisible(show)
            for cell in self.cells[name]:
                cell.setVisible(show)
            if not show:
                continue
            title.setText(("A  실선" if i == 0 else "B  점선"))
            values = self.profile["layouts"][i][self.metric_name]
            curves[name] = values
            stats = self.stats[name] = angular_stats(values)
            for cell, v in zip(self.cells[name][1:], values[::900]):
                cell.setText(num(v))
            detail.setText(
                self.profile["errors"][i]
                or f"유효 {stats['valid']:,} / 3,600   ·   P95  {num(stats['p95'])}{self.suffix}"
            )
            for button, key, text in zip(jumps, ("min", "max"), ("최소", "최대")):
                angle = stats[key + "_deg"]
                button.setEnabled(angle is not None)
                button.setText(
                    f"{text}    {num(stats[key])}{self.suffix}    ·    {angle:.1f}°"
                    if angle is not None
                    else text + "    —"
                )
        self.chart.set_data(
            self.profile["degrees"], curves, self.metric_name, self.logarithmic, self.angle.value()
        )
        self.inspect()

    def select(self, angle):
        with QSignalBlocker(self.angle):
            self.angle.setValue(round(angle * 10) % 3600 / 10)
        self.inspect()

    def inspect(self):
        if self.profile is None:
            return
        self.chart.set_angle(self.angle.value())
        idx = round(self.angle.value() * 10)
        x, y = self.profile["xy"][idx]
        self.xy.setText(f"X  {x:.5g} m     Y  {y:.5g} m")
        for name in self.visible_names:
            result = self.profile["layouts"]["AB".index(name)]
            value = self.blocks[name][2]
            value.setText(
                num(result[self.metric_name][idx]) + self.suffix if result["valid"][idx] else "계산 불가"
            )
            value.setToolTip(str(result["reason"][idx]))
            other = (idx + 1800) % 3600
            opposite, delta = self.opposite[name]
            data = result[self.metric_name]
            opposite.setText(f"반대 방향   {other / 10:.1f}°    {num(data[other])}{self.suffix}")
            diff = data[idx] - data[other]
            delta.setText(
                f"선택 - 반대    {diff:+.4g}{self.suffix}" if math.isfinite(diff) else "선택 - 반대    —"
            )

    def write_run(self, folder):
        dest = Path(folder) / datetime.now().strftime("AnchorLab_polar_%Y%m%d_%H%M%S_%f")
        dest.mkdir(parents=True)
        save_project(dest / "project.alproj", self.project)
        write_polar(
            dest,
            self.profile,
            self.visible_names,
            self.metric_name,
            self.logarithmic,
            self.angle.value(),
        )
        if not self.window().grab().save(str(dest / "workspace.png")):
            raise OSError("화면 이미지 저장 실패")
        return dest
