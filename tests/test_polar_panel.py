from copy import deepcopy
import csv
import json
from pathlib import Path

import numpy as np
import pytest

from anchorlab.window import Window
from anchorlab.storage import load_project


@pytest.fixture
def ui(qtbot):
    window = Window()
    qtbot.addWidget(window, before_close_func=lambda w: w.shutdown())
    window.show()
    window.tabs[3].click()
    yield window
    window.shutdown()


def test_independent_range_and_controls(ui, qtbot):
    p = ui.polar
    original = deepcopy(ui.project)
    assert ui.stack.currentWidget() is p and not ui.log.isChecked()
    p.slider.setValue(1000)
    assert p.radius.value() == 10
    p.radius.setValue(1.234)
    assert p.profile["radius_m"] == 1.234
    assert ui.project == original and not ui.dirty
    p.both.click()
    assert set(p.chart.curves) == {"A", "B"}
    ui.metric_key.setCurrentIndex(1)
    np.testing.assert_equal(p.chart.curves["B"], p.profile["layouts"][1]["gdop"])
    p.blocks["A"][4][1].click()
    assert p.angle.value() == p.stats["A"]["max_deg"]
    p.chart.anglePicked.emit(359.98)
    assert p.angle.value() == p.chart.selected == 0
    ui.change_view(0)
    assert ui.log.isChecked() and ui.grid_controls.isVisible()
    ui.change_view(3)
    assert p.radius.value() == 1.234 and not ui.log.isChecked()
    ui.reset_view()
    assert p.radius.value() == ui.project["radius"]
    qtbot.waitUntil(lambda: not ui.busy, timeout=15000)


def test_circle_export_and_live_edit(ui, tmp_path):
    example = Path(__file__).resolve().parents[1] / "examples" / "polar-triangle.alproj"
    assert ui.open_file(example)
    p = ui.polar
    assert p.radius.value() == 30
    assert p.opposite["A"][0].text().endswith("6.964 m")
    assert not p.radius.geometry().intersects(p.slider.geometry())
    out = ui.write_run(tmp_path)
    assert load_project(out / "project.alproj") == ui.project
    assert (out / "workspace.png").stat().st_size > 0
    meta = json.loads((out / "polar.json").read_text(encoding="utf-8"))
    assert meta["radius_m"] == 30 and meta["selected_deg"] == 90 and meta["visible"] == ["A"]
    with (out / "azimuth.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3600
    assert [float(row["A_rmse_m"]) for row in rows[::900]] == pytest.approx(
        [11.24725866, 7.44362497, 11.24725866, 6.96362497]
    )
    p.radius.setValue(1)
    assert p.chart.curves["A"][[900, 2700]] == pytest.approx([0.01961471, 0.00355765], abs=1e-8)
    ui.change("sigma", 0.002)
    assert p.chart.curves["A"][900] == pytest.approx(0.01961471 * 2)
    ui.switch(1)
    assert list(p.chart.curves) == ["B"]
    ui.switch(0)
    p.radius.setValue(0.5)
    assert p.blocks["A"][2].text() == "계산 불가"
    ui.log.click()
    assert p.chart.log and not p.chart.grab().isNull()
    ui.dirty = False
