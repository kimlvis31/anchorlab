"""Paired design maps with shared color scale and editable polygon overlays."""

import numpy as np
from PySide6.QtCore import Qt, Signal, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from .trial_charts import TrialMaps
from .charts import INK, font


class DesignMaps(TrialMaps):
    vertex = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(600, 280)
        self.config = {}
        self.layouts = []
        self.draft_kind = None
        self.draft = []

    def set_data(self, axis, panels, config, log=True, unit="m"):
        panels = list(panels)
        if not panels:
            raise ValueError("at least one panel required")
        values = [np.asarray(p[1], dtype=float) for p in panels]
        finite = np.concatenate([v[np.isfinite(v) & (v > 0 if log else True)] for v in values])
        if finite.size:
            lo, hi = float(finite.min()), float(finite.max())
            if lo == hi:
                lo, hi = (lo / 2, hi * 2) if log else (lo - 0.5, hi + 0.5)
        else:
            lo, hi = (0.001, 1.0) if log else (0.0, 1.0)
        if unit == "%":
            lo, hi, log = 0.0, 100.0, False
        self.config = dict(config)
        self.layouts = [p[2] for p in panels]
        super().set_data(
            axis, [(p[0], v) for p, v in zip(panels, values)], (lo, hi), log, unit, [], self.selected
        )

    def set_draft(self, kind, points):
        if kind not in (None, "evaluation", "installation", "forbidden"):
            raise ValueError("unknown drawing mode")
        self.draft_kind = kind
        self.draft = [tuple(map(float, p)) for p in points]
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.axis is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for rect, layout in zip(self._rects(), self.layouts):
            painter.save()
            painter.setClipRect(rect.adjusted(-3, -3, 3, 3))
            polygons = [
                (self.config.get("evaluation", []), "#ffffff", Qt.PenStyle.SolidLine),
                (self.config.get("installation", []), "#153d6e", Qt.PenStyle.DashLine),
            ]
            polygons += [
                (poly, "#b32239", Qt.PenStyle.DashDotLine) for poly in self.config.get("forbidden", [])
            ]
            for points, color, style in polygons:
                if len(points) < 2:
                    continue
                poly = QPolygonF([self._point(rect, *point) for point in points])
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor("#30475b"), 4))
                painter.drawPolygon(poly) if len(points) >= 3 else painter.drawPolyline(poly)
                painter.setPen(QPen(QColor(color), 2, style))
                painter.drawPolygon(poly) if len(points) >= 3 else painter.drawPolyline(poly)
            for anchor in layout.get("anchors", []):
                if not anchor.get("enabled", True):
                    continue
                pt = self._point(rect, anchor["x"], anchor["y"])
                painter.setPen(QPen(QColor("white"), 2))
                painter.setBrush(QColor(INK))
                painter.drawEllipse(pt, 4, 4)
                if self.unit == "%":
                    continue
                painter.setFont(font(10, True))
                text = str(anchor.get("id", ""))
                fixed = text in self.config.get("fixed", [])
                w = painter.fontMetrics().horizontalAdvance(text) + 10
                x = pt.x() + 5 if pt.x() < rect.right() - w - 6 else pt.x() - w - 5
                y = pt.y() - 18 if pt.y() > rect.top() + 19 else pt.y() + 4
                badge = QRectF(x, y, w, 15)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#8b4824" if fixed else "#133b50"))
                painter.drawRoundedRect(badge, 3, 3)
                painter.setPen(QColor("white"))
                painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)
            if self.draft_kind and self.draft:
                pts = QPolygonF([self._point(rect, *point) for point in self.draft])
                painter.setPen(QPen(QColor("#ffeb74"), 3, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                if len(pts) > 1:
                    painter.drawPolyline(pts)
                for pt in pts:
                    painter.setBrush(QColor("#ffeb74"))
                    painter.drawEllipse(pt, 4, 4)
            painter.restore()
        painter.end()

    def mousePressEvent(self, event):
        if self.draft_kind and event.button() == Qt.MouseButton.LeftButton and self.axis is not None:
            for rect in self._rects():
                if rect.contains(event.position()):
                    step = self.axis[1] - self.axis[0]
                    edge = self.axis[0] - step / 2
                    span = step * len(self.axis)
                    x = edge + (event.position().x() - rect.left()) / rect.width() * span
                    y = edge + (rect.bottom() - event.position().y()) / rect.height() * span
                    self.vertex.emit(float(x), float(y))
                    event.accept()
                    return
            return
        super().mousePressEvent(event)
