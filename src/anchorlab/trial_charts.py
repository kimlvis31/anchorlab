"""Side-by-side Monte Carlo maps with a shared metric scale."""

import math
import numpy as np
from PySide6.QtCore import Qt, Signal, QRectF, QPointF
from PySide6.QtGui import QColor, QPainter, QPen, QImage, QLinearGradient
from PySide6.QtWidgets import QWidget
from .charts import STOPS, DIVERGING, LUT, D_LUT, font, num, INK


class TrialMaps(QWidget):
    picked = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(740, 310)
        self.resize(990, 420)
        self.setMouseTracking(True)
        self.axis = None
        self.panels = []
        self.images = []
        self.limits = (0.0, 1.0)
        self.log = False
        self.unit = "m"
        self.anchors = []
        self.selected = None
        self.hover = None

    def set_data(self, axis, panels, limits, log, unit, anchors, selected):
        axis = np.asarray(axis, dtype=float)
        if axis.ndim != 1 or len(axis) < 2 or not np.isfinite(axis).all() or np.any(np.diff(axis) <= 0):
            raise ValueError("axis must contain ascending finite cell centers")
        if not np.allclose(np.diff(axis), np.diff(axis)[0]):
            raise ValueError("axis must be evenly spaced")
        lo, hi = map(float, limits)
        if not np.isfinite([lo, hi]).all() or lo >= hi or (log and lo <= 0):
            raise ValueError("invalid color limits")
        if not 1 <= len(panels) <= 3:
            raise ValueError("one to three panels required")
        converted = [(str(t), np.asarray(v, dtype=float)) for t, v in panels]
        if any(v.shape != (len(axis), len(axis)) for _, v in converted):
            raise ValueError("panel values must have shape (len(axis), len(axis))")
        self.axis, self.panels, self.limits = axis.copy(), converted, (lo, hi)
        self.log, self.unit = bool(log), str(unit)
        self.anchors, self.selected, self.hover = list(anchors), selected, None
        self.images = [self._image(v) for _, v in converted]
        self.update()

    def _image(self, values):
        lo, hi = self.limits
        valid = np.isfinite(values)
        if self.log:
            valid &= values >= 0
            fraction = np.log(np.maximum(np.where(valid, values, lo), lo) / lo) / math.log(hi / lo)
        elif lo < 0:
            # Zero stays at the neutral center even with asymmetric limits.
            fraction = np.where(
                values < 0, 0.5 * (values - lo) / (-lo), 0.5 + 0.5 * values / max(hi, 1e-30)
            )
        else:
            fraction = (np.where(valid, values, lo) - lo) / (hi - lo)
        fraction = np.where(valid, fraction, 0.0)
        lut = D_LUT if lo < 0 else LUT
        rgb = lut[np.rint(np.clip(fraction, 0, 1) * 1023).astype(int)].copy()
        rgb[~valid] = (151, 161, 170)
        pixels = np.ascontiguousarray(rgb[::-1])
        h, w = pixels.shape[:2]
        return QImage(pixels.data, w, h, w * 3, QImage.Format.Format_RGB888).copy()

    def set_selected(self, x, y):
        self.selected = (float(x), float(y))
        self.update()

    def _rects(self):
        count = len(self.panels)
        if not count:
            return []
        margin, gap = 47.0, 48.0
        width = (self.width() - 2 * margin - gap * (count - 1)) / count
        size = max(1.0, min(width, self.height() - 160.0))
        return [
            QRectF(
                margin + i * (width + gap) + (width - size) / 2,
                39 + max(0, self.height() - size - 150) * 0.45,
                size,
                size,
            )
            for i in range(count)
        ]

    def _point(self, rect, x, y):
        step = self.axis[1] - self.axis[0]
        edge = self.axis[0] - step / 2
        span = step * len(self.axis)
        return QPointF(
            rect.left() + (x - edge) / span * rect.width(),
            rect.bottom() - (y - edge) / span * rect.height(),
        )

    def _cell(self, rect, pos):
        if not rect.contains(pos):
            return None
        n = len(self.axis)
        i = min(n - 1, max(0, int((pos.x() - rect.left()) / rect.width() * n)))
        j = min(n - 1, max(0, int((rect.bottom() - pos.y()) / rect.height() * n)))
        return i, j

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("white"))
        if self.axis is None:
            p.setPen(QColor(INK))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "결과 없음")
            p.end()
            return
        rects = self._rects()
        for k, (rect, (title, values), image) in enumerate(zip(rects, self.panels, self.images)):
            p.setFont(font(14, True))
            p.setPen(QColor(INK))
            p.drawText(
                QRectF(rect.left() - 5, rect.top() - 31, rect.width() + 10, 25),
                Qt.AlignmentFlag.AlignCenter,
                title,
            )
            p.drawImage(rect, image)
            p.setPen(QPen(QColor("#9aadb9"), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(rect)
            labels = []
            for idx, name, x, y, enabled in self.anchors:
                if not enabled:
                    continue
                pt = self._point(rect, x, y)
                if rect.contains(pt):
                    p.setPen(QPen(QColor("white"), 2))
                    p.setBrush(QColor(INK))
                    p.drawEllipse(pt, 4, 4)
                    # Suppress overlapping labels, retaining every anchor marker.
                    if all((pt - old).manhattanLength() > 35 for old in labels):
                        p.setFont(font(11, True))
                        p.setPen(QColor(INK))
                        p.drawText(pt + QPointF(6, -5), str(name))
                        labels.append(pt)
            if self.selected is not None:
                pt = self._point(rect, *self.selected)
                if rect.contains(pt):
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(QColor("white"), 3))
                    p.drawEllipse(pt, 6, 6)
                    p.setPen(QPen(QColor(INK), 1))
                    p.drawEllipse(pt, 6, 6)
            p.setFont(font(11))
            p.setPen(QColor("#365069"))
            step = self.axis[1] - self.axis[0]
            edge = self.axis[0] - step / 2
            end = self.axis[-1] + step / 2
            ticks = [edge, 0.0, end] if edge < 0 < end else [edge, end]
            for value in ticks:
                point = self._point(rect, value, value)
                p.drawLine(QPointF(point.x(), rect.bottom()), QPointF(point.x(), rect.bottom() + 4))
                p.drawText(
                    QRectF(point.x() - 27, rect.bottom() + 4, 54, 16),
                    Qt.AlignmentFlag.AlignCenter,
                    num(value),
                )
                p.drawLine(QPointF(rect.left() - 4, point.y()), QPointF(rect.left(), point.y()))
                p.drawText(
                    QRectF(rect.left() - 45, point.y() - 8, 39, 16),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    num(value),
                )
            p.drawText(
                QRectF(rect.left(), rect.bottom() + 20, rect.width(), 18),
                Qt.AlignmentFlag.AlignCenter,
                "X (m)",
            )
            p.save()
            p.translate(rect.left() - 23, rect.center().y() - rect.height() / 4)
            p.rotate(-90)
            p.drawText(QRectF(-40, -15, 80, 15), Qt.AlignmentFlag.AlignCenter, "Y (m)")
            p.restore()
            if self.hover is not None:
                i, j = self.hover
                p.drawText(
                    QRectF(rect.left() - 8, rect.bottom() + 39, rect.width() + 16, 20),
                    Qt.AlignmentFlag.AlignCenter,
                    f"({num(self.axis[i])}, {num(self.axis[j])})  {num(values[j, i])} {self.unit}",
                )
        y = max(r.bottom() for r in rects) + 64
        left, right = 120.0, self.width() - 45.0
        p.setFont(font(11, True))
        p.setPen(QColor(INK))
        p.drawText(QRectF(12, y - 5, 100, 22), Qt.AlignmentFlag.AlignCenter, self.unit)
        grad = QLinearGradient(left, 0, right, 0)
        for i, color in enumerate(DIVERGING if self.limits[0] < 0 else STOPS):
            grad.setColorAt(i / 6, QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawRoundedRect(QRectF(left, y, right - left, 10), 3, 3)
        p.setPen(QColor("#365069"))
        p.setFont(font(11))
        lo, hi = self.limits
        for f in (0.0, 0.25, 0.5, 0.75, 1.0):
            value = (
                lo * (hi / lo) ** f
                if self.log
                else (
                    lo + (0 - lo) * f * 2
                    if lo < 0 and f <= 0.5
                    else (hi * (f - 0.5) * 2 if lo < 0 else lo + (hi - lo) * f)
                )
            )
            p.drawText(
                QRectF(left + (right - left) * f - 42, y + 12, 84, 20),
                Qt.AlignmentFlag.AlignCenter,
                num(value),
            )
        p.end()

    def mouseMoveEvent(self, event):
        self.hover = next(
            (cell for rect in self._rects() if (cell := self._cell(rect, event.position())) is not None),
            None,
        )
        self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.axis is not None:
            for rect in self._rects():
                cell = self._cell(rect, event.position())
                if cell is not None:
                    i, j = cell
                    self.picked.emit(float(self.axis[i]), float(self.axis[j]))
                    event.accept()
                    return
        super().mousePressEvent(event)
