import numpy as np
import pytest
from PySide6.QtWidgets import QApplication
from anchorlab.surface import Surface


def test_surface_contract():
    _app = QApplication.instance() or QApplication([])
    widget = Surface()
    x = np.array([0.0, 1.0, 2.0])
    y = np.array([0.0, 2.0])
    values = np.array([[1.0, 2.0, np.nan], [3.0, 4.0, 5.0]])
    widget.set_data(x, y, values, [("A", 0.0, 0.0)], None, (1.0, 5.0))
    assert widget.values[1, 0] == 3.0
    widget.resize(640, 480)
    assert not widget.grab().isNull()
    with pytest.raises(ValueError):
        widget.set_data(x, y, values.T, [], None, (1.0, 5.0))
    widget.azimuth = 1.2
    widget.set_data(x, y, values, [], None, (1.0, 5.0))
    assert widget.azimuth == 1.2
    widget.reset_view()
    assert widget.azimuth != 1.2
