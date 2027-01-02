"""Rasterized metric map with one common physical transform for picking and rendering."""

import math

import numpy as np
from PySide6.QtCore import Qt, Signal, QRectF, QPointF
from PySide6.QtGui import QColor, QPainter, QPen, QImage, QFont, QLinearGradient
from PySide6.QtWidgets import QWidget

from .model import ellipse, hull

STOPS = ["#254485", "#2075b6", "#149caa", "#59c595", "#ead661", "#f18b45", "#c83f42"]
INK = "#173347"
CENTER = Qt.AlignmentFlag.AlignCenter
PALETTE = np.array([QColor(x).getRgb()[:3] for x in STOPS], float)
LUT = np.array([np.interp(np.linspace(0, 6, 1024), range(7), a) for a in PALETTE.T]).T.astype(np.uint8)


DIVERGING = ["#164b98", "#337dbe", "#99c8e6", "#f5f7fa", "#f2bf9e", "#e4764a", "#ae342c"]
D_COLORS = np.array([QColor(x).getRgb()[:3] for x in DIVERGING], float)
D_LUT = np.array([np.interp(np.linspace(0, 6, 1024), range(7), a) for a in D_COLORS.T]).T.astype(
    np.uint8
)


def num(v):
    if v is None or not np.isfinite(v):
        return "—"
    if v == 0:
        return "0"
    return f"{float(v):.4g}"


def font(px, bold=False):
    f = QFont("Malgun Gothic")
    f.setPixelSize(px)
    f.setBold(bold)
    return f


def raster(a, mask, limits, log):
    lo, hi = limits
    valid = np.isfinite(a)
    if log:
        valid &= a > 0
        frac = np.log(np.where(valid, a, lo) / lo) / math.log(hi / lo)
    else:
        frac = (np.where(valid, a, lo) - lo) / (hi - lo)
    idx = np.rint(1023 * np.clip(frac, 0, 1)).astype(int)
    rgb = (D_LUT if lo < 0 else LUT)[idx]
    rgb[~valid] = [123, 137, 151]
    rgb[~mask] = [220, 229, 236]
    pixels = np.ascontiguousarray(rgb[::-1])
    h, w = pixels.shape[:2]
    return QImage(pixels.data, w, h, w * 3, QImage.Format.Format_RGB888).copy()


class Scale(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(46)
        self.data = None

    def paintEvent(self, event):
        if self.data is None:
            return
        lo, hi, log, label = self.data
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(font(12, True))
        p.setPen(QColor(INK))
        p.drawText(QRectF(12, 0, 110, 40), CENTER, label)
        x = 149
        w = max(50, self.width() - x - 50)
        g = QLinearGradient(x, 0, x + w, 0)
        for i, col in enumerate(DIVERGING if lo < 0 else STOPS):
            g.setColorAt(i / 6, QColor(col))
        p.setBrush(g)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(x, 7, w, 9), 3, 3)
        p.setFont(font(11))
        p.setPen(QColor("#365069"))
        count = 6 if w > 510 else (4 if w > 320 else 2)
        for z in np.linspace(0, 1, count + 1):
            val = lo * (hi / lo) ** z if log else lo + (hi - lo) * z
            p.drawText(QRectF(x + w * z - 43, 18, 86, 22), CENTER, num(val))
        p.end()


class Map(QWidget):
    picked = Signal(float, float)
    moved = Signal(int, float, float)
    zoomRequested = Signal(float)
    cameraChanged = Signal(float, float, float)

    def __init__(self, editable=True):
        super().__init__()
        self.setMinimumSize(185, 190)
        self.setMouseTracking(True)
        self.editable = editable
        self.drag = None
        self.camera = (0.0, 0.0, 1.0)
        self.image = None
        self.data = None
        self.hover = None
        self.error = "계산 중"
        self.focus = None
        self.cell = None
        self.anchors = []
        self.radius = 3.0
        self.title = ""
        self.cov = None
        self.show_ellipse = True
        self.show_pointer = True
        self.setCursor(Qt.CursorShape.CrossCursor)

    def set_pointer_visible(self, visible):
        self.show_pointer = bool(visible)
        self.setCursor(Qt.CursorShape.CrossCursor if self.show_pointer else Qt.CursorShape.BlankCursor)
        self.update()

    def set_data(self, result, metric, anchors, r, limits, log, title="", error=""):
        self.anchors = anchors
        self.radius = r
        self.title = title
        self.error = error
        self.data = result
        self.metric_key = metric
        self.image = None if result is None else raster(result[metric], result["mask"], limits, log)
        self.update()

    def rect_plot(self):
        top = 37 if self.title else 10
        s = max(80, min(self.width() - 94, self.height() - top - 48))
        return QRectF((self.width() - s) / 2 + 9, top + (self.height() - top - 48 - s) / 2, s, s)

    def pixel(self, x, y):
        r = self.rect_plot()
        cx, cy, mag = self.camera
        k = mag * r.width() / (2 * self.radius)
        return r.center() + QPointF((x - cx) * k, (cy - y) * k)

    def world(self, pt):
        r = self.rect_plot()
        q = pt - r.center()
        cx, cy, mag = self.camera
        k = 2 * self.radius / (mag * r.width())
        return cx + q.x() * k, cy - q.y() * k

    def set_camera(self, x, y, mag):
        self.camera = (x, y, mag)
        self.update()

    def reset_view(self):
        self.set_camera(0, 0, 1)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("white"))
        p.setPen(QColor(INK))
        p.setFont(font(13, True))
        if self.title:
            p.drawText(QRectF(0, 4, self.width(), 28), CENTER, self.title)
        if self.image is None:
            p.drawText(self.rect(), CENTER, self.error or "계산 대기")
            p.end()
            return
        box = self.rect_plot()
        p.save()
        p.setClipRect(box)
        r = self.radius
        p.fillRect(box, QColor("#f1f5f8"))
        p.drawImage(QRectF(self.pixel(-r, r), self.pixel(r, -r)), self.image)
        cx, cy, m = self.camera
        half = r / m
        ticks = np.linspace(-half, half, 5 if box.width() < 490 else 7)
        for a in ticks:
            q = self.pixel(cx + a, cy + a)
            p.setPen(QPen(QColor(255, 255, 255, 82), 0.8))
            p.drawLine(QPointF(q.x(), box.top()), QPointF(q.x(), box.bottom()))
            p.drawLine(QPointF(box.left(), q.y()), QPointF(box.right(), q.y()))
        p.setPen(QPen(QColor(255, 255, 255, 175), 1.0, Qt.PenStyle.DashLine))
        p.drawLine(self.pixel(-r, 0), self.pixel(r, 0))
        p.drawLine(self.pixel(0, -r), self.pixel(0, r))
        boundary = hull([dict(x=x, y=y, enabled=enabled) for _, _, x, y, enabled in self.anchors])
        if len(boundary) >= 3:
            p.setPen(QPen(QColor(255, 255, 255, 205), 1.35, Qt.PenStyle.DashLine))
            for a, b in zip(boundary, boundary[1:] + boundary[:1]):
                p.drawLine(self.pixel(*a), self.pixel(*b))
        if self.show_pointer and self.focus:
            q = self.pixel(*self.focus)
            if self.show_ellipse and self.cov is not None:
                a, b, angle, _, _ = ellipse(self.cov, self.focus)
                scale = box.width() / (2 * half)
                if 0.8 < a * scale < 1e5:
                    p.save()
                    p.translate(q)
                    p.rotate(-math.degrees(angle))
                    p.setBrush(QColor(255, 255, 255, 45))
                    p.setPen(QPen(QColor(INK), 3))
                    p.drawEllipse(QPointF(), a * scale, b * scale)
                    p.setPen(QPen(QColor("#fff6b5"), 1.5))
                    p.drawEllipse(QPointF(), a * scale, b * scale)
                    p.restore()
            p.setPen(QPen(QColor(INK), 4))
            p.drawEllipse(q, 8, 8)
            p.setPen(QPen(QColor("white"), 2))
            p.drawEllipse(q, 8, 8)
            p.setBrush(QColor("white"))
            p.setPen(QPen(QColor(INK), 1))
            p.drawEllipse(q, 3, 3)
        p.setFont(font(11, True))
        for i, (idx, name, x, y, en) in enumerate(self.anchors):
            q = self.pixel(x, y)
            if self.drag and self.drag[0] == "anchor" and idx == self.drag[1]:
                q = self.drag[2]
            p.setBrush(QColor(INK if en else "#85939e"))
            p.setPen(QPen(QColor("white"), 1.8))
            p.drawRoundedRect(QRectF(q.x() - 5, q.y() - 5, 10, 10), 1.8, 1.8)
            if box.width() > 315 and r / m < 8:
                dx = -36 if x < 0 else 8
                dy = -23 if y > 0 else 4
                b = QRectF(q.x() + dx, q.y() + dy, 28, 18)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(19, 44, 66, 204))
                p.drawRoundedRect(b, 4, 4)
                p.setPen(QColor("white"))
                p.drawText(b, CENTER, str(name)[:3])
        p.restore()
        p.setPen(QColor("#435e75"))
        p.setFont(font(11))
        for a in ticks:
            q = self.pixel(cx + a, cy + a)
            fmt = lambda x: "0" if abs(x) < 1e-10 else f"{x:.3g}"
            p.drawText(QRectF(q.x() - 26, box.bottom() + 3, 52, 17), CENTER, fmt(cx + a))
            p.drawText(
                QRectF(box.left() - 51, q.y() - 10, 45, 20),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                fmt(cy + a),
            )
        p.setFont(font(11, True))
        p.drawText(QRectF(box.left(), box.bottom() + 22, box.width(), 18), CENTER, "X (m)")
        p.drawText(QRectF(box.right() + 3, box.center().y() - 12, 32, 22), CENTER, "Y (m)")
        if self.show_pointer and self.hover and box.contains(self.hover) and not self.drag:
            x, y = self.world(self.hover)
            d = self.data
            if abs(x) < r and abs(y) < r:
                i = int(abs(d["x"] - x).argmin())
                j = int(abs(d["y"] - y).argmin())
                v = d[self.metric_key][j, i]
                s = f"{d['x'][i]:.3f}, {d['y'][j]:.3f} m   ·   " + (
                    num(v) + (" m" if self.metric_key == "rmse" else "×")
                    if d["mask"][j, i]
                    else "평가 제외"
                )
                w = p.fontMetrics().horizontalAdvance(s) + 18
                b = QRectF(
                    max(2, min(self.hover.x() + 12, self.width() - w - 2)),
                    max(2, self.hover.y() - 35),
                    w,
                    25,
                )
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(14, 37, 55, 233))
                p.drawRoundedRect(b, 4, 4)
                p.setPen(QColor("white"))
                p.drawText(b, CENTER, s)
        p.end()

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        if self.image is None or not self.rect_plot().contains(e.position()):
            return
        pt = e.position()
        if e.button() == Qt.MouseButton.MiddleButton:
            self.drag = ("pan", pt, self.camera)
            self.setCursor(Qt.CursorShape.ClosedHandCursor if self.show_pointer else Qt.CursorShape.BlankCursor)
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        for idx, name, x, y, en in self.anchors if self.editable else []:
            if (pt - self.pixel(x, y)).manhattanLength() < 12:
                self.drag = ("anchor", idx, pt, pt)
                return
        self.drag = ("pick", pt)

    def mouseMoveEvent(self, e):
        pt = e.position()
        if self.drag and self.drag[0] == "anchor":
            self.drag = ("anchor", self.drag[1], pt, self.drag[3])
        elif self.drag and self.drag[0] == "pan":
            x, y, k = self.drag[2]
            delta = pt - self.drag[1]
            ratio = 2 * self.radius / k / self.rect_plot().width()
            self.set_camera(x - delta.x() * ratio, y + delta.y() * ratio, k)
            self.cameraChanged.emit(*self.camera)
        self.hover = pt
        self.update()

    def mouseReleaseEvent(self, e):
        d = self.drag
        self.drag = None
        self.setCursor(Qt.CursorShape.CrossCursor if self.show_pointer else Qt.CursorShape.BlankCursor)
        if not d or d[0] == "pan":
            return
        x, y = self.world(e.position())
        if max(abs(x), abs(y)) > self.radius:
            self.update()
            return
        if d[0] == "anchor" and (e.position() - d[3]).manhattanLength() > 3:
            self.moved.emit(d[1], round(x, 4), round(y, 4))
        elif d[0] == "pick" and self.data is not None:
            ax = self.data["x"]
            ay = self.data["y"]
            self.picked.emit(float(ax[abs(ax - x).argmin()]), float(ay[abs(ay - y).argmin()]))
        self.update()

    def wheelEvent(self, e):
        step = e.angleDelta().y() / 120 or e.pixelDelta().y() / 80
        if not step:
            return
        e.accept()
        factor = 1.18 ** max(-4, min(4, -step))
        if (e.modifiers() & Qt.KeyboardModifier.ControlModifier) and self.editable:
            self.zoomRequested.emit(factor)
            return
        x, y = self.world(e.position())
        cx, cy, k = self.camera
        z = max(0.5, min(35, k / factor))
        self.set_camera(x - (x - cx) * k / z, y - (y - cy) * k / z, z)
        self.cameraChanged.emit(*self.camera)
