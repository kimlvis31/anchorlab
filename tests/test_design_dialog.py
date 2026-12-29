from copy import deepcopy
import numpy as np
import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from anchorlab.design_dialog import DesignDialog, checked_config
from anchorlab.design_io import load_config
from anchorlab.design import default_config
from anchorlab.model import example
from anchorlab.window import Window
from anchorlab.storage import load_project


def test_design_drawing_export_and_invalidate(qtbot, tmp_path):
    p = example()
    d = DesignDialog(p, auto=False)
    qtbot.addWidget(d, before_close_func=lambda w: w.shutdown())
    d.show()
    d.fields["n"].setValue(9)
    d.fields["budget"].setValue(8)
    d.begin()
    d.add(-2.0, -2.0)
    d.complete()
    assert d.kind == "evaluation" and not d.go.isEnabled()
    d.add(2.0, -2.0)
    d.add(0.0, 2.0)
    d.add(-2.0, 2.0)
    d.pop()
    d.complete()
    assert len(d.options()["evaluation"]) == 3 and d.go.isEnabled()
    d.go.click()
    qtbot.waitUntil(lambda: not d.busy, timeout=15000)
    assert d.result and d.export_btn.isEnabled()
    for i, n in enumerate([4, 4, 8, 2, 4]):
        d.table_mode.setCurrentIndex(i)
        assert d.table.rowCount() == n
    d.mode.setCurrentIndex(d.mode.count() - 1)
    assert d.maps.unit == "%" and d.maps.limits == (0.0, 100.0) and not d.maps.log
    d.pick(0.0, 0.0)
    assert "불일치" in d.hint.text()
    d.mode.setCurrentIndex(2)
    np.testing.assert_array_equal(d.maps.panels[0][1], d.result["before"]["failure_rmse"][0])
    assert not d.maps.layouts[0]["anchors"][0]["enabled"]
    d.mode.setCurrentIndex(1)
    d.pick(0.0, 0.0)
    assert d.key == "install_rmse"
    out = d.write_run(tmp_path)
    assert load_config(out / "config.json") == d.options()
    assert load_project(out / "original.alproj") == p
    with np.load(out / "design.npz") as f:
        np.testing.assert_array_equal(f["after_audit_code"], d.result["after"]["audit_code"])
    d.fixed["A1"].click()
    assert not d.export_btn.isEnabled() and d.result is None
    d.go.click()
    d.go.click()
    qtbot.waitUntil(lambda: not d.busy, timeout=10000)
    assert not d.apply_btn.isEnabled()
    d.shutdown()


def test_main_applies_only_active_layout_and_undo(qtbot):
    w = Window()
    qtbot.addWidget(w, before_close_func=lambda win: win.shutdown())
    w.show()
    qtbot.waitUntil(lambda: not w.busy, timeout=10000)
    p = deepcopy(w.project)
    ticks = [0]

    def apply_once():
        modal = QApplication.activeModalWidget()
        ticks[0] += 1
        if isinstance(modal, DesignDialog):
            if modal.apply_btn.isEnabled():
                modal.apply_btn.click()
                return
            if ticks[0] > 160 or (not modal.busy and ticks[0] > 3):
                modal.reject()
                return
        QTimer.singleShot(60, apply_once)

    QTimer.singleShot(60, apply_once)
    w.design_btn.click()
    assert w.project["layouts"][0] != p["layouts"][0] and w.project["layouts"][1] == p["layouts"][1]
    w.undo()
    assert w.project == p
    w.shutdown()


def test_config_rejects_bad_values():
    p = example()
    for bad in (
        dict(n=1000),
        dict(draws=0),
        dict(fixed=["X"]),
        dict(spacing=float("nan")),
        dict(evaluation=[[9, 9], [1, 0], [0, 1]]),
    ):
        with pytest.raises(ValueError):
            checked_config(p, {**default_config(p), **bad})
