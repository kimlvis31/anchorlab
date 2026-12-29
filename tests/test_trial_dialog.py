import csv
import numpy as np
import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QTableWidget
from anchorlab.model import example
from anchorlab.trial_dialog import TrialDialog, METRIC_LABELS
from anchorlab.window import Window


@pytest.fixture
def dialog(qtbot):
    p = example()
    d = TrialDialog(p, auto=False)
    qtbot.addWidget(d, before_close_func=lambda w: w.shutdown())
    d.show()
    d.n.setValue(5)
    d.trials.setValue(5)
    p["threshold"] = 123.0
    assert d.project["threshold"] == 0.1
    yield d
    d.shutdown()


def test_inspect_save_restore(qtbot, dialog, tmp_path):
    d = dialog
    d.go.click()
    qtbot.waitUntil(lambda: not d.busy, timeout=8000)
    assert d.result and d.export_btn.isEnabled()
    d.pick(0, 0)
    assert d.indices == (2, 2)
    for view in range(3):
        d.view.setCurrentIndex(view)
        d.start_index.setCurrentIndex(view % 2)
        for k, key in enumerate(METRIC_LABELS):
            d.metric_box.setCurrentIndex(k)
            assert len(d.maps.panels) == (3 if view != 2 else (1 if key == "separation" else 2))
            d.log.toggle()
    assert d.cells[1, 7].text() == "5 / 5"
    counts = []

    def check_table():
        modal = QApplication.activeModalWidget()
        counts.append(modal.findChild(QTableWidget).rowCount())
        modal.reject()

    QTimer.singleShot(10, check_table)
    d.samples.click()
    assert counts == [5]
    folder = d.write_run(tmp_path)
    with (folder / "metrics.csv").open(encoding="utf-8-sig") as stream:
        first = next(csv.DictReader(stream))
        assert float(first["miss"]) == 100 - float(first["success"])
        assert float(first["outside"]) == d.outside[0, 0, 0, 0]
    raw = d.result["raw"]
    d.seed.setValue(17)
    assert d.result is None and not d.export_btn.isEnabled()
    with pytest.raises(ValueError):
        d.write_run(tmp_path)
    d.read_run(folder)
    for k, a in raw.items():
        np.testing.assert_array_equal(a, d.result["raw"][k])
    assert d.seed.value() == 20261229
    loaded = d.result
    (folder / "metrics.csv").write_text("changed")
    with pytest.raises(ValueError):
        d.read_run(folder)
    assert d.result is loaded


def test_cancel_and_bad_inputs(qtbot, dialog):
    d = dialog
    d.go.click()
    d.go.click()
    qtbot.waitUntil(lambda: not d.busy, timeout=8000)
    assert not d.export_btn.isEnabled() and d.result is None
    d.n.setValue(81)
    d.trials.setValue(100)
    assert not d.go.isEnabled()
    d.n.setValue(3)
    for w in d.starts[1]:
        w.setValue(0)
    d.go.click()
    assert not d.busy and "다르게" in d.blank.text()


def test_open_from_main_window(qtbot):
    w = Window()
    qtbot.addWidget(w, before_close_func=lambda win: win.shutdown())
    w.show()
    qtbot.waitUntil(lambda: not w.busy, timeout=10000)
    opened = []

    def close_dialog():
        active = QApplication.activeModalWidget()
        opened.append(isinstance(active, TrialDialog))
        if active:
            active.reject()

    QTimer.singleShot(100, close_dialog)
    w.trial_btn.click()
    assert opened == [True]
    w.shutdown()
