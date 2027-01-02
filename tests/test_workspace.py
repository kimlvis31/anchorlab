import csv
import json
import numpy as np
import pytest
from PySide6.QtCore import Qt, QPoint
from anchorlab.model import example, hull, inside, direct, warning, zone_stats
from anchorlab.window import Window


@pytest.fixture
def ui(qtbot):
    w = Window()
    qtbot.addWidget(w, before_close_func=lambda window: window.shutdown())
    w.show()
    qtbot.waitUntil(lambda: not w.busy, timeout=12000)
    yield w
    w.shutdown()


def idle(qtbot, ui):
    qtbot.waitUntil(lambda: not ui.busy, timeout=12000)


def test_regions_and_warning():
    p = example()
    poly = hull(p["layouts"][0]["anchors"])
    assert inside(poly, 0, 0) and inside(poly, 0.25, 0.225)
    assert not inside(poly, 0.251, 0.225)
    assert not warning(p, 0)
    p["selected"] = [0.0, 0.0]
    assert warning(p, 0) and not warning(p, 1)
    p["noise"] = "rate"
    assert not warning(p, 0)


def test_last_request_and_input_recovery(ui, qtbot):
    old = ui.results
    seq = ui.seq
    for i in range(20):
        ui.fields["sigma"].setValue(0.002 + i * 0.0001)
    assert ui.seq == seq + 20
    assert not ui.export_btn.isEnabled()
    ui.accept_result(seq, old, ["stale", "stale"])
    assert ui.busy
    idle(qtbot, ui)
    ui.accept_result(seq, old, ["stale", "stale"])
    np.testing.assert_allclose(ui.results[0]["rmse"], old[0]["rmse"] * 3.9)
    assert ui.export_btn.isEnabled()
    ui.table.item(0, 1).setText("nan")
    assert ui.anchors()[0]["x"] == -0.25
    for k in (1, 2):
        ui.table.item(k, 0).setCheckState(Qt.CheckState.Unchecked)
    idle(qtbot, ui)
    assert ui.results[0] is None and not ui.export_btn.isEnabled()
    ui.undo()
    idle(qtbot, ui)
    assert ui.results[0] is not None and ui.export_btn.isEnabled()


def test_interaction_and_save(ui, qtbot, tmp_path):
    old = ui.map.pixel(-0.25, -0.225).toPoint()
    target = ui.map.pixel(-0.75, 0.4).toPoint()
    qtbot.mousePress(ui.map, Qt.MouseButton.LeftButton, pos=old)
    qtbot.mouseMove(ui.map, pos=target)
    qtbot.mouseRelease(ui.map, Qt.MouseButton.LeftButton, pos=target)
    assert ui.anchors()[0]["x"] == pytest.approx(-0.75, abs=0.02)
    ui.clone()
    idle(qtbot, ui)
    np.testing.assert_equal(ui.results[0]["rmse"], ui.results[1]["rmse"])
    ui.change_view(1)
    qtbot.mousePress(ui.surface, Qt.MouseButton.LeftButton, pos=QPoint(75, 75))
    qtbot.mouseMove(ui.surface, pos=QPoint(155, 95))
    qtbot.mouseRelease(ui.surface, Qt.MouseButton.LeftButton, pos=QPoint(155, 95))
    assert ui.surface.azimuth != -0.8
    ui.reset_view()
    assert ui.surface.azimuth == -0.8
    ui.surface.zoomRequested.emit(0.5)
    idle(qtbot, ui)
    assert ui.project["radius"] == 1.5 and len(ui.results[0]["x"]) == 60
    ui.change_view(2)
    ui.both[0].cameraChanged.emit(0.1, 0.2, 2.0)
    assert ui.both[1].camera == (0.1, 0.2, 2.0)
    ui.path = tmp_path / "배치 01.alproj"
    assert ui.save()
    ui.new()
    assert ui.open_file(ui.path or tmp_path / "배치 01.alproj")
    idle(qtbot, ui)
    assert ui.project["radius"] == 1.5
    assert ui.project["active"] == 1
    ui.change_view(0)
    qtbot.mouseClick(ui.map, Qt.MouseButton.LeftButton, pos=ui.map.pixel(0.625, -0.525).toPoint())
    assert ui.project["selected"] == pytest.approx([0.625, -0.525])


def test_grid_display_and_export(ui, qtbot, tmp_path):
    ui.switch(1)
    ui.change("step", 0.5)
    idle(qtbot, ui)
    grid = ui.results[1]
    assert grid["valid"].sum() == 140
    assert sum(s["n"] for s in zone_stats(grid, ui.anchors()).values()) == 140
    ui.change_view(1)
    ui.log.setChecked(False)
    ui.metric_key.setCurrentIndex(1)
    np.testing.assert_equal(ui.surface.values, grid["gdop"])
    ui.metric_key.setCurrentIndex(0)
    ui.log.setChecked(True)
    surf = ui.surface.values.copy()
    ui.change_view(0)
    dest = ui.write_run(tmp_path / "한글 경로")
    assert (dest / "workspace.png").stat().st_size > 1000
    assert json.loads((dest / "statistics.json").read_text())["layouts"][1]["invalid"] == 4
    with (dest / "summary.csv").open(encoding="utf-8-sig") as stream:
        rows = [r for r in csv.DictReader(stream) if r["layout_index"] == "1"]
    assert len(rows) == 144
    for r in rows:
        j, i = int(r["iy"]), int(r["ix"])
        point = [float(r["x"]), float(r["y"])]
        ui.pick(*point)
        v = direct(ui.project, 1)
        assert v["valid"] == (r["valid"] == "True")
        if v["valid"]:
            assert float(r["rmse"]) == surf[j, i] == ui.map.data["rmse"][j, i]
            assert float(ui.cards[0][0].text().split()[0]) == pytest.approx(v["rmse"], rel=0.00051)
        else:
            assert r["rmse"] == "" and np.isnan(surf[j, i])
            assert ui.cards[0][0].text() == "—"


def test_difference_scale_cancel(ui, qtbot):
    ui.lock_scale.setChecked(True)
    limits = ui.scale.data
    ui.switch(1)
    assert ui.scale.data == limits
    ui.change_view(2)
    ui.diff.setChecked(True)
    assert ui.stack.currentWidget() is ui.delta_map
    assert not ui.scale.data[2]
    assert ui.scale.data[0] == -ui.scale.data[1]
    np.testing.assert_allclose(ui.delta_map.data["rmse"], ui.results[0]["rmse"] - ui.results[1]["rmse"])
    ui.change("step", 0.1)
    ui.stop_or_retry()
    assert not ui.busy and not ui.export_btn.isEnabled()
    ui.stop_or_retry()
    idle(qtbot, ui)
    assert ui.export_btn.isEnabled() and ui.delta_map.data["rmse"].shape == (60, 60)


def test_side_by_side_surface_sync_and_export(ui, qtbot, tmp_path):
    ui.change("step", 0.25)
    idle(qtbot, ui)
    ui.change_view(0)
    ui.side_by_side.setChecked(True)
    assert ui.stack.currentWidget() is ui.map_pair

    ui.change_view(1)
    left, right = ui.surfaces
    assert ui.stack.currentWidget() is left.parentWidget()
    assert left.limits == right.limits
    ui.z.setValue(125)
    assert left.height_scale == right.height_scale == 1.25

    for source, other in ((left, right), (right, left)):
        old_azimuth = source.azimuth
        qtbot.mousePress(source, Qt.MouseButton.LeftButton, pos=QPoint(75, 75))
        qtbot.mouseMove(source, pos=QPoint(115, 95), delay=5)
        qtbot.mouseRelease(source, Qt.MouseButton.LeftButton, pos=QPoint(115, 95))
        assert source.azimuth != old_azimuth
        assert not other._dragging
        assert (other.azimuth, other.elevation, other.pan) == (
            source.azimuth, source.elevation, source.pan
        )
    qtbot.mousePress(right, Qt.MouseButton.MiddleButton, pos=QPoint(75, 75))
    qtbot.mouseMove(right, pos=QPoint(100, 85))
    qtbot.mouseRelease(right, Qt.MouseButton.MiddleButton, pos=QPoint(100, 85))
    assert left.pan == right.pan == QPoint(25, 10)
    right.zoomRequested.emit(0.5)
    idle(qtbot, ui)
    assert ui.project["radius"] == 1.5
    np.testing.assert_equal(left.x, right.x)
    ui.reset_view()
    assert left.azimuth == right.azimuth == -0.8
    assert left.elevation == right.elevation == 0.65
    assert left.pan == right.pan == QPoint(0, 0)

    ui.hide_pointer.setChecked(True)
    dest = ui.write_run(tmp_path)
    report = json.loads((dest / "statistics.json").read_text(encoding="utf-8"))
    assert report["views"] == "compare_surface"
    assert report["pointer_visible"] is False


def test_hide_pointer_preserves_selection_and_data(ui, qtbot):
    ui.change("step", 0.25)
    idle(qtbot, ui)
    ui.pick(0.9, 0.85)
    ui.map.hover = ui.map.pixel(0.5, 0.5)
    visible = ui.map.grab().toImage()
    charts = [ui.map, ui.delta_map, *ui.both, ui.surface, *ui.surfaces, ui.polar.chart]
    grid, selected = ui.map.data, ui.map.focus
    cursors = [chart.cursor().shape() for chart in charts]
    assert all(shape != Qt.CursorShape.BlankCursor for shape in cursors)

    ui.hide_pointer.setChecked(True)
    assert all(not chart.show_pointer for chart in charts)
    assert [chart.cursor().shape() for chart in charts] == cursors
    hidden = ui.map.grab().toImage()
    assert visible != hidden
    ui.map.hover = None
    assert hidden == ui.map.grab().toImage()
    ui.map.hover = ui.map.pixel(0.5, 0.5)
    center = ui.map.pixel(0, 0).toPoint()
    qtbot.mousePress(ui.map, Qt.MouseButton.MiddleButton, pos=center)
    assert ui.map.cursor().shape() == Qt.CursorShape.ClosedHandCursor
    qtbot.mouseRelease(ui.map, Qt.MouseButton.MiddleButton, pos=center)
    assert ui.map.cursor().shape() == Qt.CursorShape.CrossCursor
    ui.hide_pointer.setChecked(False)
    assert all(chart.show_pointer for chart in charts)
    assert [chart.cursor().shape() for chart in charts] == cursors
    assert ui.map.focus == selected and ui.map.data is grid
    assert ui.map.grab().toImage() == visible


def test_display_cap_and_view_switching(ui, qtbot):
    ui.change("step", 0.25)
    idle(qtbot, ui)
    ui.side_by_side.click()
    original = [r["rmse"].copy() for r in ui.results]
    ui.log.setChecked(False)
    ui.rmse_cap.setValue(0.01)
    assert ui.scale.data[:2] == (0.0, 0.01)
    ui.tabs[1].click()
    for surface, values in zip(ui.surfaces, original):
        assert surface.limits == (0.0, 0.01)
        np.testing.assert_equal(surface.values, values)
    ui.metric_key.setCurrentIndex(1)
    assert not ui.rmse_cap.isEnabled() and ui.surfaces[0].limits[1] > 0.01
    ui.metric_key.setCurrentIndex(0)
    ui.tabs[0].click()
    assert ui.stack.currentWidget() is ui.map_pair
    ui.diff.click()
    assert not ui.rmse_cap.isEnabled() and ui.scale.data[0] == -ui.scale.data[1]
    ui.tabs[1].click()
    assert ui.scale.data[:2] == (0.0, 0.01)
    ui.side_by_side.click()
    assert ui.stack.currentWidget() is ui.surface
    ui.rmse_cap.setValue(0)
    assert ui.scale.data[1] > 0.01
    for result, values in zip(ui.results, original):
        np.testing.assert_equal(result["rmse"], values)
