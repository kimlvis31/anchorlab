import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from anchorlab.design_charts import DesignMaps


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_shared_scale_and_pick_and_drawing(app):
    w = DesignMaps()
    axis = np.array([-1.0, 0.0, 1.0])
    layout = {"anchors": [{"id": "A", "x": 0, "y": 0, "enabled": True}]}
    w.set_data(
        axis,
        [("A", np.ones((3, 3)), layout), ("B", np.full((3, 3), 10.0), layout)],
        {"evaluation": [[-1, -1], [1, -1], [0, 1]], "installation": [], "forbidden": []},
    )
    assert w.limits == (1.0, 10.0)
    w.resize(700, 300)
    w.show()
    app.processEvents()
    assert not w.grab().isNull()
    rect = w._rects()[0]
    picked, vertices = [], []
    w.picked.connect(lambda x, y: picked.append((x, y)))
    w.vertex.connect(lambda x, y: vertices.append((x, y)))
    QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=w._point(rect, 0.23, 0.31).toPoint())
    assert picked == [(0.0, 0.0)]
    w.set_draft("evaluation", [[-0.5, -0.5], [0, 0]])
    QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=w._point(rect, 0.23, 0.31).toPoint())
    assert len(vertices) == 1 and abs(vertices[0][0] - 0.23) < 0.03 and abs(vertices[0][1] - 0.31) < 0.03
    assert len(picked) == 1
    assert not w.grab().isNull()
    w.close()


def test_empty_and_constant_values(app):
    w = DesignMaps()
    a = np.arange(2.0)
    w.set_data(a, [("A", np.full((2, 2), np.nan), {})], {}, True)
    assert w.limits == (0.001, 1.0)
    w.set_data(a, [("A", np.full((2, 2), 2.0), {})], {}, False)
    assert w.limits == (1.5, 2.5)
    with pytest.raises(ValueError):
        w.set_draft("other", [])
