import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from anchorlab.research_charts import ReversalChart, ProfileChart


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_reversal_render_and_hover(app):
    chart = ReversalChart()
    chart.resize(850, 470)
    rows = [
        dict(
            angle_deg=a,
            eta=e,
            delta=(a - 15) * 0.001,
            lo=-0.01,
            hi=0.01,
            neg_a=1,
            neg_b=2,
            unresolved=0,
        )
        for a in (0, 15, 30)
        for e in (0.1, 0.2)
    ]
    chart.set_data(rows, "Gaussian")
    chart.show()
    app.processEvents()
    assert not chart.grab().isNull()
    assert len(chart._cells) == 6
    QTest.mouseMove(chart, QPoint(100, 100))


def test_profile_render_gaps_and_validation(app):
    chart = ProfileChart()
    chart.resize(850, 470)
    u = np.linspace(0, 3, 100)
    d = 1 + u
    s = np.ones(100)
    d[45] = np.nan
    chart.set_data(u, d, s, 0.3, 0.7, 0.05)
    chart.show()
    app.processEvents()
    assert not chart.grab().isNull()
    with pytest.raises(ValueError):
        chart.set_data(u, d[:-1], s, None, None, 0.05)
