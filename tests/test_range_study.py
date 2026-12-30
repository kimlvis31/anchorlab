import hashlib
import json

import numpy as np
import pytest

from anchorlab.model import example
from anchorlab.range_study import (
    CORNERS,
    crossings,
    evaluate,
    extrema,
    profile,
    range_field,
    reference,
    transition,
)
from anchorlab.research_dialog import ResearchDialog


@pytest.mark.parametrize("theta", [0, 5, 15, 30, 40, 44, 44.99, 45])
def test_exact_profile(theta):
    u = np.array([0, 0.4, 0.5, 0.6, 0.71, 0.9, 1.5, 2.7, 10.0])
    d, s = evaluate(u, theta)
    vec = np.array([np.cos(np.deg2rad(theta)), np.sin(np.deg2rad(theta))])
    directions = u[:, None, None] * vec - CORNERS
    directions /= np.linalg.norm(directions, axis=2, keepdims=True)
    fisher = directions.transpose(0, 2, 1) @ directions
    np.testing.assert_allclose(
        d, np.sqrt(np.trace(np.linalg.inv(fisher), axis1=1, axis2=2)), rtol=1e-10
    )
    x = u[1:]
    numeric = (evaluate(x + 1e-6, theta)[0] - evaluate(x - 1e-6, theta)[0]) / 2e-6
    np.testing.assert_allclose(s[1:], numeric, atol=1e-6, rtol=1e-6)
    a, b = extrema(theta)
    if theta == 45:
        assert a is b is None
        assert np.isnan(evaluate(np.sqrt(0.5), theta)[0])
        assert np.isnan(profile(theta, 1)[1]).any()
    else:
        assert a < b and evaluate(a, theta)[0] > 1
        assert evaluate(b, theta)[0] == pytest.approx(1)
        np.testing.assert_allclose(evaluate([a, b], theta)[1], 0, atol=1e-7)


@pytest.mark.parametrize("eps", [0.08, 0.05, 0.01, 0.001])
def test_asymptote(eps):
    t = transition(eps)
    assert evaluate(t, 45)[1] == pytest.approx(1 - eps)
    for a in range(46):
        assert max(abs(evaluate(np.linspace(t, 50, 200), a)[1] - 1)) < eps + 1e-12
    with pytest.raises(ValueError):
        transition(0.2)


def test_independent_absolute_ranges():
    corners = np.column_stack((CORNERS, np.zeros(4)))
    assert range_field(corners, [0], [0], 0.1)[0, 0] == pytest.approx(0.1)
    assert np.isnan(range_field(corners, [0.5], [0.5], 0.1)[0, 0])
    assert range_field(corners, [0], [0], 0.1, 1)[0, 0] == pytest.approx(
        0.1 * np.sqrt(3)
    )
    assert np.isnan(range_field(corners[:2], [0], [-0.5], 0.1)[0, 0])


@pytest.mark.parametrize("law", ["gaussian", "uniform"])
def test_embedded_grid(law):
    rows = reference(law)
    assert len({(r["eta"], r["angle_deg"]) for r in rows}) == 1440
    assert all(
        r["samples"] == 8192
        and r["lo"] <= r["delta"] <= r["hi"]
        and r["delta"] == pytest.approx(r["rmse_a"] - r["rmse_b"])
        for r in rows
    )
    edges = [r for r in crossings(rows) if r["angle_deg"] == 40]
    assert [r["branch"] for r in edges] == ["enter", "exit"]
    assert 0.02 < edges[0]["eta_zero"] < 0.04 and 0.05 < edges[1]["eta_zero"] < 0.08


def test_workspace(qtbot, tmp_path):
    project = example()
    w = ResearchDialog(project)
    qtbot.addWidget(w)
    w.show()
    w.dist.setCurrentIndex(1)
    w.heat.picked.emit(40, 0.05)
    assert w.angle.value() == 40 and w.noise.value() == 0.05
    assert "진입" in w.point.text() and "이탈" in w.point.text()
    w.count.setCurrentIndex(0)
    w.compute()
    qtbot.waitUntil(lambda: not w.busy, timeout=10000)
    assert w.last_point["samples"] == 256
    target = w.write_run(tmp_path)
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf8"))
    assert (target / "point.csv").exists()
    for name, digest in manifest["sha256"].items():
        assert hashlib.sha256((target / name).read_bytes()).hexdigest() == digest
    w.tabs.setCurrentIndex(2)
    w.map_mode.setCurrentIndex(1)
    assert not w.side.isEnabled()
    w.tabs.setCurrentIndex(0)
    w.angle.setValue(45)
    w.compute()
    assert not w.busy and "정의되지" in w.point.text()
    w.grid_mode.setCurrentIndex(2)
    w.compute()
    w.stop()
    qtbot.waitUntil(lambda: not w.busy, timeout=10000)
    assert len(w.rows) == 1440 and project == example()
    w.shutdown()
