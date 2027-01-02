import math
import numpy as np
from PySide6.QtCore import Qt, Signal, QPointF
from PySide6.QtGui import QColor, QPainter, QPen, QBrush, QPolygonF
from PySide6.QtWidgets import QWidget


class Surface(QWidget):
    picked = Signal(float, float)
    zoomRequested = Signal(float)
    cameraChanged = Signal(object)
    _stops = ("#254485", "#2075b6", "#149caa", "#59c595", "#ead661", "#f18b45", "#c83f42")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(250, 200)
        self.x = self.y = self.values = None
        self.anchors, self.selected, self.limits = [], None, (0.0, 1.0)
        self.log, self.unit = False, "m"
        self.show_pointer = True
        self.title = ""
        self._empty_message = "계산 중"
        self.azimuth, self.elevation, self.height_scale = -0.8, 0.65, 1.0
        self.pan = QPointF(0, 0)
        self._last = self._press = None
        self._button = None
        self._dragging = False

    def set_data(self, x, y, values, anchors, selected, limits, log=False, unit="m"):
        x, y, values = (
            np.asarray(x, dtype=float),
            np.asarray(y, dtype=float),
            np.asarray(values, dtype=float),
        )
        if x.ndim != 1 or y.ndim != 1 or values.shape != (len(y), len(x)):
            raise ValueError("values must have shape (len(y), len(x))")
        if not len(x) or not len(y) or np.any(np.diff(x) <= 0) or np.any(np.diff(y) <= 0):
            raise ValueError("coordinates must be nonempty and strictly ascending")
        self.x, self.y, self.values = x, y, values
        self.anchors, self.selected, self.limits = list(anchors), selected, tuple(limits)
        self.log, self.unit = bool(log), unit
        self.update()

    def set_pointer_visible(self, visible):
        self.show_pointer = bool(visible)
        self.setCursor(Qt.CursorShape.ArrowCursor if visible else Qt.CursorShape.BlankCursor)
        self.update()

    def clear_data(self, message="계산 중"):
        """Remove stale results and show a status message until data arrives."""
        self.x = self.y = self.values = None
        self.anchors, self.selected = [], None
        self._empty_message = str(message)
        self.update()

    def set_camera(self, camera):
        """Apply a cameraChanged state without emitting it again.

        State is (azimuth, elevation, pan_x, pan_y, dragging). Height is
        intentionally independent so each panel can retain its own scale.
        """
        azimuth, elevation, pan_x, pan_y, dragging = camera
        self.azimuth, self.elevation = float(azimuth), float(elevation)
        self.pan = QPointF(float(pan_x), float(pan_y))
        self._dragging = bool(dragging)
        self.update()

    def _emit_camera(self):
        self.cameraChanged.emit((
            self.azimuth, self.elevation, self.pan.x(), self.pan.y(), self._dragging
        ))

    def reset_view(self):
        self.azimuth, self.elevation = -0.8, 0.65
        self.pan = QPointF(0, 0)
        self._dragging = False
        self._emit_camera()
        self.update()

    def set_height(self, value):
        self.height_scale = max(0.0, float(value))
        self.update()

    def _fraction(self, value):
        lo, hi = self.limits
        if self.log:
            if value <= 0 or lo <= 0 or hi <= 0:
                return float("nan")
            value, lo, hi = math.log10(value), math.log10(lo), math.log10(hi)
        return max(0.0, min(1.0, (value - lo) / (hi - lo))) if hi > lo else 0.0

    def _color(self, fraction):
        t = max(0.0, min(1.0, fraction)) * (len(self._stops) - 1)
        i = min(int(t), len(self._stops) - 2)
        a, b, f = QColor(self._stops[i]), QColor(self._stops[i + 1]), t - i
        return QColor.fromRgbF(
            a.redF() * (1 - f) + b.redF() * f,
            a.greenF() * (1 - f) + b.greenF() * f,
            a.blueF() * (1 - f) + b.blueF() * f,
        )

    def _plot_scale(self):
        # Reserve label margins even when each comparison panel gets half the width.
        return min((self.width() - 80) * 0.68, self.height() * 0.66)

    def _project(self, x, y, z):
        ca, sa = math.cos(self.azimuth), math.sin(self.azimuth)
        ce, se = math.cos(self.elevation), math.sin(self.elevation)
        rx, ry = ca * x - sa * y, sa * x + ca * y
        scale = self._plot_scale()
        return QPointF(
            self.width() * 0.48 + self.pan.x() + scale * rx,
            self.height() * 0.59 + self.pan.y() + scale * (-se * ry - ce * z),
        )

    def _xy(self, x, y):
        sx = max(float(self.x[-1] - self.x[0]), 1e-9)
        sy = max(float(self.y[-1] - self.y[0]), 1e-9)
        span = max(sx, sy)
        return (x - (self.x[0] + self.x[-1]) / 2) / span, (y - (self.y[0] + self.y[-1]) / 2) / span

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("white"))
        p.setPen(QColor("#142f46"))
        if self.values is None:
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._empty_message)
            self._draw_title(p)
            p.end()
            return
        nx, ny = len(self.x), len(self.y)
        step = max(1, math.ceil(max(nx, ny) / (24 if self._dragging else 70)))
        ix = list(range(0, nx, step))
        iy = list(range(0, ny, step))
        if ix[-1] != nx - 1:
            ix.append(nx - 1)
        if iy[-1] != ny - 1:
            iy.append(ny - 1)
        faces = []
        for j0, j1 in zip(iy, iy[1:]):
            for i0, i1 in zip(ix, ix[1:]):
                # Skip a patch containing a hole, including when using LOD.
                patch = self.values[j0 : j1 + 1, i0 : i1 + 1]
                if not np.isfinite(patch).all() or (self.log and np.any(patch <= 0)):
                    continue
                corners = [(i0, j0), (i1, j0), (i1, j1), (i0, j1)]
                fs = [self._fraction(float(self.values[j, i])) for i, j in corners]
                if not all(math.isfinite(f) for f in fs):
                    continue
                coords = [self._xy(self.x[i], self.y[j]) for i, j in corners]
                points = [
                    self._project(a, b, f * 0.45 * self.height_scale) for (a, b), f in zip(coords, fs)
                ]
                depth = (
                    sum(math.sin(self.azimuth) * a + math.cos(self.azimuth) * b for a, b in coords) / 4
                )
                faces.append((depth, points, sum(fs) / 4))
        for _, points, f in sorted(faces, key=lambda item: item[0], reverse=True):
            color = self._color(f)
            p.setPen(QPen(QColor(255, 255, 255, 65), 0.45))
            p.setBrush(QBrush(color))
            p.drawPolygon(QPolygonF(points))
        p.setPen(QPen(QColor("#142f46"), 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        origin = self._xy(self.x[0], self.y[0])
        xe = self._xy(self.x[-1], self.y[0])
        ye = self._xy(self.x[0], self.y[-1])
        o = self._project(*origin, 0)
        xp = self._project(*xe, 0)
        yp = self._project(*ye, 0)
        zp = self._project(*origin, 0.45 * self.height_scale)
        p.drawLine(o, xp)
        p.drawLine(o, yp)
        p.drawLine(o, zp)
        p.drawText(xp + QPointF(4, 14), "X (m)")
        p.drawText(yp + QPointF(4, 14), "Y (m)")
        p.drawText(xp + QPointF(4, 28), f"{self.x[-1]:.4g}")
        p.drawText(yp + QPointF(4, 28), f"{self.y[-1]:.4g}")
        origin_label = f"{self.x[0]:.4g}, {self.y[0]:.4g}"
        label_x = min(max(3, o.x() - 32), self.width() - p.fontMetrics().horizontalAdvance(origin_label) - 3)
        p.drawText(QPointF(label_x, o.y() + 15), origin_label)
        p.drawText(zp + QPointF(4, -4), "GDOP (×)" if self.unit in ("×", "gdop") else "RMSE (m)")
        p.drawText(o + QPointF(4, -4), f"{self.limits[0]:.4g}")
        p.drawText(zp + QPointF(4, 12), f"{self.limits[1]:.4g}")
        labels = []
        for name, x, y in self.anchors:
            a, b = self._xy(x, y)
            point = self._project(a, b, 0)
            p.setBrush(QColor("#142f46"))
            p.drawEllipse(point, 4, 4)
            if any((point - other).manhattanLength() < 26 for other in labels):
                continue
            labels.append(point)
            p.drawText(
                point
                + QPointF(
                    -22 if point.x() < self.width() * 0.48 + self.pan.x() else 6,
                    -7 if point.y() < self.height() * 0.59 + self.pan.y() else 15,
                ),
                str(name)[:4],
            )
        if self.show_pointer and self.selected is not None:
            a, b = self._xy(*self.selected)
            i = int(np.argmin(abs(self.x - self.selected[0])))
            j = int(np.argmin(abs(self.y - self.selected[1])))
            f = self._fraction(float(self.values[j, i]))
            if not np.isfinite(self.values[j, i]) or not math.isfinite(f):
                self._draw_title(p)
                p.end()
                return
            point = self._project(a, b, f * 0.45 * self.height_scale)
            p.setBrush(QColor("#f18b45"))
            p.drawEllipse(point, 5, 5)
        self._draw_title(p)
        p.end()

    def _draw_title(self, painter):
        if not self.title:
            return
        painter.save()
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        text = metrics.elidedText(str(self.title), Qt.TextElideMode.ElideRight, max(0, self.width() - 32))
        bounds = metrics.boundingRect(text).adjusted(-8, -5, 8, 5)
        bounds.moveTopLeft(self.rect().topLeft() + QPointF(8, 8).toPoint())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 235))
        painter.drawRoundedRect(bounds, 4, 4)
        painter.setPen(QColor("#142f46"))
        painter.drawText(bounds.adjusted(8, 5, -8, -5), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
        painter.restore()

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta:
            self.zoomRequested.emit(0.85 ** (delta / 120.0))
            event.accept()
        else:
            event.ignore()

    def mousePressEvent(self, event):
        self._last = self._press = event.position()
        self._button = event.button()
        self._dragging = False
        event.accept()

    def mouseMoveEvent(self, event):
        if self._last is None:
            return
        delta = event.position() - self._last
        if (event.position() - self._press).manhattanLength() > 3:
            self._dragging = True
        if self._dragging and self._button == Qt.MouseButton.LeftButton:
            self.azimuth += delta.x() * 0.008
            self.elevation = max(0.1, min(1.45, self.elevation + delta.y() * 0.008))
        elif self._dragging and self._button == Qt.MouseButton.MiddleButton:
            self.pan += delta
        self._last = event.position()
        if self._dragging:
            self._emit_camera()
        self.update()

    def mouseReleaseEvent(self, event):
        if self._button == Qt.MouseButton.LeftButton and not self._dragging and self.values is not None:
            # Select the closest projected surface grid point.
            xx, yy = np.meshgrid(self.x, self.y)
            span = max(float(self.x[-1] - self.x[0]), float(self.y[-1] - self.y[0]), 1e-9)
            xx = (xx - (self.x[0] + self.x[-1]) / 2) / span
            yy = (yy - (self.y[0] + self.y[-1]) / 2) / span
            lo, hi = self.limits
            with np.errstate(invalid="ignore", divide="ignore"):
                data = np.log10(self.values) if self.log else self.values
                if self.log and lo > 0 and hi > 0:
                    lo, hi = math.log10(lo), math.log10(hi)
                f = np.clip((data - lo) / (hi - lo), 0, 1) if hi > lo else np.zeros_like(data)
            f = np.where(np.isfinite(self.values) & (self.values > 0 if self.log else True), f, np.nan)
            ca, sa = math.cos(self.azimuth), math.sin(self.azimuth)
            scale = self._plot_scale()
            px = self.width() * 0.48 + self.pan.x() + scale * (ca * xx - sa * yy)
            py = (
                self.height() * 0.59
                + self.pan.y()
                + scale
                * (
                    -math.sin(self.elevation) * (sa * xx + ca * yy)
                    - math.cos(self.elevation) * f * 0.45 * self.height_scale
                )
            )
            distances = (px - event.position().x()) ** 2 + (py - event.position().y()) ** 2
            if np.isfinite(distances).any():
                j, i = np.unravel_index(np.nanargmin(distances), distances.shape)
                if distances[j, i] <= 400:
                    self.picked.emit(float(self.x[i]), float(self.y[j]))
        was_dragging = self._dragging
        self._last = self._press = self._button = None
        self._dragging = False
        if was_dragging:
            self._emit_camera()
        self.update()
