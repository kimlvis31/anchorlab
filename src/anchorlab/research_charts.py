"""Interactive research charts for finite-range positioning studies."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget


def _text(p, x, y, w, h, s, size=12, color="#456778", bold=False, center=False):
    f = QFont("Malgun Gothic")
    f.setPixelSize(size)
    f.setBold(bold)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(
        QRectF(x, y, w, h),
        int(
            Qt.AlignmentFlag.AlignCenter
            if center
            else Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        ),
        str(s),
    )


def _line(p, x1, y1, x2, y2, color="#dfe9ee", width=1, style=Qt.PenStyle.SolidLine):
    p.setPen(QPen(QColor(color), width, style))
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def _color(v, scale):
    t = max(-1.0, min(1.0, v / scale))
    white = np.array([248, 250, 251])
    target = np.array([190, 77, 60] if t < 0 else [0, 124, 131])
    c = white * (1 - abs(t)) + target * abs(t)
    return QColor(*[int(x) for x in c])


class ReversalChart(QWidget):
    picked = Signal(float, float)
    selection = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.distribution = ""
        self._cells = []
        self.scale_override = None
        self.setMinimumSize(300, 250)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)

    def set_data(self, rows, distribution):
        self.rows = [dict(row) for row in rows]
        self.distribution = str(distribution)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.fillRect(self.rect(), QColor("#fff"))
            self._cells = []
            if not self.rows:
                _text(
                    p,
                    0,
                    0,
                    self.width(),
                    self.height(),
                    "표시할 데이터가 없습니다",
                    15,
                    center=True,
                )
                return
            angles = sorted({float(r["angle_deg"]) for r in self.rows})
            etas = sorted({float(r["eta"]) for r in self.rows})
            data = {(float(r["angle_deg"]), float(r["eta"])): r for r in self.rows}
            left, top = 68.0, 45.0
            w = max(1.0, self.width() - 102.0)
            h = max(1.0, self.height() - 116.0)
            _text(
                p,
                left,
                5,
                w,
                28,
                f"{self.distribution}  ·  정규화 RMSE 차이 Δ",
                14,
                "#294c60",
                True,
            )
            dx = w / len(angles)
            dy = h / len(etas)
            vals = [
                abs(float(r["delta"]))
                for r in self.rows
                if np.isfinite(float(r["delta"]))
            ]
            scale = self.scale_override or max(vals, default=1.0) or 1.0
            _text(p, left + w - 200, 8, 200, 20, f"색 범위 ±{scale:.3g}", 10, "#607e8b")
            for i, a in enumerate(angles):
                for j, e in enumerate(etas):
                    row = data.get((a, e))
                    rect = QRectF(
                        left + i * dx,
                        top + (len(etas) - 1 - j) * dy,
                        dx + 0.3,
                        dy + 0.3,
                    )
                    if row is None:
                        continue
                    v = float(row["delta"])
                    lo = float(row["lo"])
                    hi = float(row["hi"])
                    p.setPen(QPen(QColor("#ffffff"), 0.5))
                    p.setBrush(
                        _color(v, scale) if np.isfinite(v) else QColor("#edf1f3")
                    )
                    p.drawRect(rect)
                    if np.isfinite(lo) and np.isfinite(hi) and lo <= 0 <= hi:
                        p.setPen(QPen(QColor(39, 60, 72, 175), 1))
                        step = 7
                        for s in np.arange(-rect.height(), rect.width(), step):
                            x1 = max(0, s)
                            y1 = max(0, -s)
                            x2 = min(rect.width(), s + rect.height())
                            y2 = min(rect.height(), rect.width() - s)
                            if x2 >= x1:
                                p.drawLine(
                                    QPointF(rect.left() + x1, rect.top() + y1),
                                    QPointF(rect.left() + x2, rect.top() + y2),
                                )
                    self._cells.append((rect, row))
            # Mark sign-change boundaries at cell edges; no interpolation through missing cells.
            p.setPen(QPen(QColor("#203c4b"), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for i, a in enumerate(angles):
                for j, e in enumerate(etas):
                    row = data.get((a, e))
                    if row is None:
                        continue
                    v = float(row["delta"])
                    y = top + (len(etas) - 1 - j) * dy
                    x = left + i * dx
                    if i + 1 < len(angles):
                        other = data.get((angles[i + 1], e))
                        if (
                            other is not None
                            and np.isfinite(v)
                            and np.isfinite(float(other["delta"]))
                            and v * float(other["delta"]) < 0
                        ):
                            p.drawLine(QPointF(x + dx, y), QPointF(x + dx, y + dy))
                    if j + 1 < len(etas):
                        other = data.get((a, etas[j + 1]))
                        if (
                            other is not None
                            and np.isfinite(v)
                            and np.isfinite(float(other["delta"]))
                            and v * float(other["delta"]) < 0
                        ):
                            p.drawLine(QPointF(x, y), QPointF(x + dx, y))
            # Major ticks follow the physical angle and noise-ratio grid.
            angle_ticks = [0, 5, 10, 15, 20, 25, 30, 35, 40, 44]
            eta_ticks = [0.005, 0.02, 0.04, 0.06, 0.08, 0.10, 0.12, 0.14, 0.16]
            if len(angles) <= 12:
                angle_ticks = angles
            for tick in angle_ticks:
                matches = [
                    i for i, value in enumerate(angles) if abs(value - tick) < 1e-8
                ]
                if not matches:
                    continue
                xx = left + (matches[0] + 0.5) * dx
                _line(p, xx, top, xx, top + h, "#d4dfe4", 1)
                _text(p, xx - 22, top + h + 4, 44, 22, f"{tick:g}°", 12, center=True)
            for tick in eta_ticks:
                matches = [
                    j for j, value in enumerate(etas) if abs(value - tick) < 1e-8
                ]
                if not matches:
                    continue
                yy = top + (len(etas) - 0.5 - matches[0]) * dy
                _line(p, left, yy, left + w, yy, "#d4dfe4", 1)
                _text(p, 0, yy - 11, 62, 22, f"{tick:g}", 12, center=True)
            for tick in (30, 40):
                matches = [
                    i for i, value in enumerate(angles) if abs(value - tick) < 1e-8
                ]
                if matches:
                    xx = left + (matches[0] + 0.5) * dx
                    _line(p, xx, top, xx, top + h, "#536b79", 1, Qt.PenStyle.DashLine)
            if self.selection is not None:
                for rect, r in self._cells:
                    if self.selection == (r["angle_deg"], r["eta"]):
                        p.setBrush(Qt.BrushStyle.NoBrush)
                        p.setPen(QPen(QColor("#17354a"), 2))
                        p.drawRect(rect)
                        break
            _text(p, left, top + h + 28, w, 22, "방향 각도 θ", 13, center=True)
            _text(p, 5, top - 27, 150, 22, "η = σᵣ / L", 13, bold=True)
            _text(
                p,
                left,
                top + h + 51,
                w,
                18,
                "적색  역전 (A < B)    ·    청록  정순 (A > B)    ·    빗금  지점별 95% 구간에 0 포함    ·    실선  추정 부호 변화",
                11,
                "#637e8c",
            )
        finally:
            p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            for rect, row in self._cells:
                if rect.contains(event.position()):
                    self.picked.emit(row["angle_deg"], row["eta"])
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        for rect, row in self._cells:
            if rect.contains(event.position()):
                s = f"각도 {float(row['angle_deg']):g}° · η {float(row['eta']):g}\nΔ {float(row['delta']):.5g}  [ {float(row['lo']):.5g}, {float(row['hi']):.5g} ]\n음수 거리 관측 A {row['neg_a']} · B {row['neg_b']} · 미해결 {row['unresolved']}\n음수 거리 관측은 모델 조건 확인이 필요합니다."
                QToolTip.showText(event.globalPosition().toPoint(), s, self)
                return
        QToolTip.hideText()
        super().mouseMoveEvent(event)


class ProfileChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.u = np.array([])
        self.d = np.array([])
        self.s = np.array([])
        self.ua = None
        self.ub = None
        self.epsilon = 0.05
        self.setMinimumSize(300, 250)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_data(self, u, d, s, ua, ub, epsilon):
        u = np.asarray(u, float)
        d = np.asarray(d, float)
        s = np.asarray(s, float)
        if u.ndim != 1 or d.shape != u.shape or s.shape != u.shape:
            raise ValueError("u, d and s must be matching one-dimensional arrays")
        self.u = u.copy()
        self.d = d.copy()
        self.s = s.copy()
        self.ua = ua
        self.ub = ub
        self.epsilon = float(epsilon)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.fillRect(self.rect(), QColor("#fff"))
            if not len(self.u):
                _text(
                    p,
                    0,
                    0,
                    self.width(),
                    self.height(),
                    "표시할 데이터가 없습니다",
                    15,
                    center=True,
                )
                return
            good = np.isfinite(self.u)
            xs = self.u[good]
            if not len(xs):
                return
            xmin, xmax = float(xs.min()), float(xs.max())
            xmax = xmax if xmax > xmin else xmin + 1
            left, right = 70.0, self.width() - 22.0
            top = 35.0
            gap = 44.0
            hh = max(30.0, (self.height() - 130 - gap) / 2)
            width = max(1.0, right - left)
            for panel, (values, title, col) in enumerate(
                (
                    (self.d, "정규화 RMSE  D = RMSE / σᵣ", "#007c83"),
                    (self.s, "정규화 기울기  D′", "#d0602d"),
                )
            ):
                ty = top + panel * (hh + gap)
                finite = values[np.isfinite(values)]
                if not len(finite):
                    continue
                ymin = float(np.min(finite))
                ymax = float(np.max(finite))
                if panel == 1:
                    ymin = min(ymin, 1 - self.epsilon)
                    ymax = max(ymax, 1 + self.epsilon)
                margin = max((ymax - ymin) * 0.08, 1e-5)
                ymin -= margin
                ymax += margin

                def pt(x, y, ty=ty, ymax=ymax, ymin=ymin):
                    return QPointF(
                        left + (x - xmin) / (xmax - xmin) * width,
                        ty + hh * (ymax - y) / (ymax - ymin),
                    )

                if panel == 1:
                    a = pt(xmin, 1 + self.epsilon).y()
                    b = pt(xmin, 1 - self.epsilon).y()
                    p.fillRect(QRectF(left, a, width, b - a), QColor("#e9f5ef"))
                    y = pt(xmin, 1).y()
                    _line(p, left, y, right, y, "#72978a", 1, Qt.PenStyle.DashLine)
                for k in range(4):
                    val = ymin + (ymax - ymin) * k / 3
                    yy = pt(xmin, val).y()
                    _line(p, left, yy, right, yy)
                    _text(p, 2, yy - 10, 62, 20, f"{val:.3g}", 10, center=True)
                for k in range(5):
                    x = xmin + (xmax - xmin) * k / 4
                    xx = pt(x, ymin).x()
                    _line(p, xx, ty, xx, ty + hh)
                    _text(p, xx - 30, ty + hh + 3, 60, 18, f"{x:.3g}", 10, center=True)
                _text(p, left, ty - 27, width, 22, title, 12, "#365b6d", True)
                p.save()
                p.setClipRect(QRectF(left, ty, width, hh))
                path = QPainterPath()
                active = False
                for x, y in zip(self.u, values):
                    if not np.isfinite(x) or not np.isfinite(y):
                        active = False
                        continue
                    q = pt(x, y)
                    if active:
                        path.lineTo(q)
                    else:
                        path.moveTo(q)
                        active = True
                p.setPen(QPen(QColor(col), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)
                for marker in (self.ua, self.ub):
                    if (
                        marker is not None
                        and np.isfinite(marker)
                        and xmin <= marker <= xmax
                    ):
                        xx = pt(float(marker), ymin).x()
                        _line(
                            p, xx, ty, xx, ty + hh, "#9a829e", 1, Qt.PenStyle.DashLine
                        )
                p.restore()
            _text(
                p,
                left,
                self.height() - 24,
                width,
                20,
                "정규화 거리 u = r / L  ·  녹색 영역: 1 ± ε",
                11,
                "#607e8b",
                center=True,
            )
        finally:
            p.end()
