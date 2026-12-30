import numpy as np
import pytest
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from anchorlab.polar_chart import PolarChart


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_render_and_shared_scale(app):
    chart = PolarChart()
    chart.show()
    app.processEvents()
    chart.resize(590, 510)
    chart.show()
    app.processEvents()
    angles = np.arange(0, 360, 0.1)
    a = np.ones(len(angles))
    a[25:30] = np.nan
    b = np.full(len(angles), 3.0)
    chart.set_data(angles, {"A": a, "B": b}, "rmse", False, 90)
    assert chart._scale()[1] > 3
    assert not chart.grab().isNull()
    chart.set_data(angles, {"A": a, "B": b}, "gdop", True, 0)
    assert chart._scale()[0] > 0
    assert chart._fraction(np.nan, *chart._scale()) is None
    assert not chart.grab().isNull()


def test_mouse_bearings_and_angle(app):
    chart = PolarChart()
    chart.show()
    app.processEvents()
    chart.resize(400, 400)
    chart.show()
    received = []
    chart.anglePicked.connect(received.append)
    QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=QPoint(300, 200))
    assert received[-1] == pytest.approx(0)
    QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=QPoint(200, 100))
    assert received[-1] == pytest.approx(90)
    chart.set_angle(370)
    assert chart.selected == pytest.approx(10)


def test_shape_validation_and_empty(app):
    chart = PolarChart()
    chart.show()
    app.processEvents()
    with pytest.raises(ValueError):
        chart.set_data(np.arange(3), {"A": [1, 2]}, "rmse", False, 0)
    assert not chart.grab().isNull()
