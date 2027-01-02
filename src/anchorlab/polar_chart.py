"""Interactive polar plot for directional positioning uncertainty."""

from __future__ import annotations
import math
import numpy as np
from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget


class PolarChart(QWidget):
    anglePicked = Signal(float)
    COLORS = {"A": "#007C83", "B": "#D66B24"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.degrees = np.array([], dtype=float)
        self.curves = {}
        self._metric = "rmse"
        self.log = False
        self.selected = 0.0
        self.show_pointer = True
        self._dragging = False
        self.setMinimumSize(280, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_pointer_visible(self, visible):
        self.show_pointer = bool(visible)
        self.setCursor(Qt.CursorShape.ArrowCursor if self.show_pointer else Qt.CursorShape.BlankCursor)
        self.update()

    def set_data(self, degrees, curves, metric, log, selected):
        angles = np.asarray(degrees, dtype=float)
        if angles.ndim != 1:
            raise ValueError("degrees must be one-dimensional")
        checked = {}
        for name, values in curves.items():
            array = np.asarray(values, dtype=float)
            if array.shape != angles.shape:
                raise ValueError("curves must match degrees")
            checked[name] = array.copy()
        self.degrees, self.curves = angles.copy(), checked
        self._metric, self.log = metric, bool(log)
        self.selected = float(selected) % 360.0
        self.update()

    def set_angle(self, degrees):
        self.selected = float(degrees) % 360.0
        self.update()

    def _geometry(self):
        # Reserve room for degree labels and radial values on every side.
        r = max(1.0, min((self.width() - 92) / 2, (self.height() - 76) / 2))
        return QPointF(self.width() / 2, self.height() / 2), r

    def _scale(self):
        values = [a[np.isfinite(a) & (a >= 0)] for a in self.curves.values()]
        values = [a for a in values if len(a)]
        if not values:
            return (1e-3, 1.0) if self.log else (0.0, 1.0)
        all_values = np.concatenate(values)
        maximum = float(np.max(all_values))
        if maximum <= 0:
            return (1e-3, 1.0) if self.log else (0.0, 1.0)
        if not self.log:
            step = 10 ** (math.floor(math.log10(maximum / 4)) - 1)
            return (0.0, 4 * step * math.ceil(maximum * 1.02 / (4 * step)))
        positive = all_values[all_values > 0]
        if not len(positive):
            return (1e-3, 1.0)
        upper = 10 ** math.ceil(math.log10(maximum))
        lower = 10 ** math.floor(math.log10(float(np.min(positive))))
        if lower >= upper:
            lower = upper / 10
        return (lower, upper)

    def _fraction(self, value, lower, upper):
        if not np.isfinite(value) or value < 0 or (self.log and value <= 0):
            return None
        if self.log:
            return max(0.0, min(1.0, math.log10(max(value, lower) / lower) / math.log10(upper / lower)))
        return max(0.0, min(1.0, value / upper))

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.fillRect(self.rect(), QColor("white"))
            center, radius = self._geometry()
            lower, upper = self._scale()
            small = min(self.width(), self.height()) < 380
            font = QFont("Malgun Gothic")
            font.setPixelSize(10 if small else 12)
            painter.setFont(font)
            for i in range(1, 5):
                fraction = i / 4
                painter.setPen(QPen(QColor("#d9e4e9"), 1))
                painter.drawEllipse(center, radius * fraction, radius * fraction)
                value = lower * (upper / lower) ** fraction if self.log else upper * fraction
                unit = "m" if self._metric == "rmse" else "×"
                painter.setPen(QColor("#607989"))
                painter.drawText(
                    QPointF(center.x() + 4, center.y() - radius * fraction - 3), f"{value:.3g} {unit}"
                )
            if self.log:
                painter.setPen(QColor("#607989"))
                painter.drawText(QPointF(center.x() + 4, center.y() + 14), f"최소 {lower:.3g}")
            for angle in range(0, 360, 30):
                a = math.radians(angle)
                c, s = math.cos(a), math.sin(a)
                painter.setPen(QPen(QColor("#e4ecef"), 1))
                painter.drawLine(center, QPointF(center.x() + radius * c, center.y() - radius * s))
                painter.setPen(QColor("#526d7b"))
                x = center.x() + (radius + 20) * c
                y = center.y() - (radius + 20) * s
                painter.drawText(
                    QRectF(x - 24, y - 10, 48, 20), int(Qt.AlignmentFlag.AlignCenter), f"{angle}°"
                )
            for name, values in self.curves.items():
                pen = QPen(QColor(self.COLORS.get(name, "#526d7b")), 2)
                if name == "B":
                    pen.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(pen)
                path = QPainterPath()
                active = False
                for angle, value in zip(self.degrees, values):
                    f = self._fraction(value, lower, upper)
                    if f is None or not np.isfinite(angle):
                        active = False
                        continue
                    rad = math.radians(float(angle))
                    point = QPointF(
                        center.x() + radius * f * math.cos(rad), center.y() - radius * f * math.sin(rad)
                    )
                    if active:
                        path.lineTo(point)
                    else:
                        path.moveTo(point)
                        active = True
                # Close the seam only when both adjacent endpoint samples are valid.
                if (
                    len(values) > 1
                    and self._fraction(values[0], lower, upper) is not None
                    and self._fraction(values[-1], lower, upper) is not None
                    and self.degrees[-1] - self.degrees[0] > 350
                ):
                    first = self._fraction(values[0], lower, upper)
                    rad = math.radians(float(self.degrees[0]))
                    path.lineTo(
                        QPointF(
                            center.x() + radius * first * math.cos(rad),
                            center.y() - radius * first * math.sin(rad),
                        )
                    )
                painter.drawPath(path)
            if self.show_pointer:
                a = math.radians(self.selected)
                painter.setPen(QPen(QColor("#364f60"), 1, Qt.PenStyle.DashLine))
                painter.drawLine(
                    center, QPointF(center.x() + radius * math.cos(a), center.y() - radius * math.sin(a))
                )
                if len(self.degrees):
                    index = int(np.argmin(np.abs((self.degrees - self.selected + 180) % 360 - 180)))
                    for name, values in self.curves.items():
                        f = self._fraction(values[index], lower, upper)
                        if f is None:
                            continue
                        point = QPointF(
                            center.x() + radius * f * math.cos(a), center.y() - radius * f * math.sin(a)
                        )
                        painter.setPen(QPen(QColor("white"), 2))
                        painter.setBrush(QColor(self.COLORS.get(name, "#526d7b")))
                        painter.drawEllipse(point, 4.5, 4.5)
        finally:
            painter.end()

    def _pick(self, point):
        center, _ = self._geometry()
        dx, dy = point.x() - center.x(), center.y() - point.y()
        if dx == 0 and dy == 0:
            return
        angle = math.degrees(math.atan2(dy, dx)) % 360.0
        self.set_angle(angle)
        self.anglePicked.emit(angle)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._pick(event.position())
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._pick(event.position())
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            event.accept()
        else:
            super().mouseReleaseEvent(event)
