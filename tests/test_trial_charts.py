import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from anchorlab.trial_charts import TrialMaps


def test_maps_render_and_pick():
    _app = QApplication.instance() or QApplication([])
    w = TrialMaps()
    w.resize(990, 420)
    a = np.array([-1.0, 0.0, 1.0])
    v = np.arange(9, dtype=float).reshape(3, 3)
    v[0, 0] = np.nan
    w.set_data(a, [("A", v), ("B", v + 1)], (-2.0, 8.0), False, "m", [(0, "A", 0.0, 0.0, True)], None)
    assert not w.grab().isNull()
    p = w._point(w._rects()[1], 1.0, -1.0)
    found = []
    w.picked.connect(lambda x, y: found.append((x, y)))
    QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=p.toPoint())
    assert found == [(1.0, -1.0)]
    w.set_selected(0.0, 1.0)
    assert w.selected == (0.0, 1.0)
    assert w._image(np.zeros((3, 3))).pixelColor(1, 1).lightness() > 200


def test_bad_contract():
    _app = QApplication.instance() or QApplication([])
    w = TrialMaps()
    with pytest.raises(ValueError):
        w.set_data([0, 1], [("x", np.zeros((3, 3)))], (0, 1), False, "m", [], None)
    with pytest.raises(ValueError):
        w.set_data([0, 1], [("x", np.zeros((2, 2)))], (0, 1), True, "m", [], None)


def test_log_zero_uses_minimum_color():
    _app = QApplication.instance() or QApplication([])
    w = TrialMaps()
    values = np.array([[0.0, 0.1], [1.0, np.nan]])
    w.set_data([0.0, 1.0], [("log", values)], (0.1, 1.0), True, "m", [], None)
    image = w.images[0]
    assert image.pixelColor(0, 1) == image.pixelColor(1, 1)
    assert image.pixelColor(1, 0) != image.pixelColor(0, 1)
