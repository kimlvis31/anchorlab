from __future__ import annotations

import math

import numpy as np
import pytest

from anchorlab import model
from anchorlab.storage import save_project


def test_example_anchor_coordinates_and_parameters():
    project = model.example()
    xyz, kwargs = model.parameters(project, 0)
    assert xyz.tolist() == [
        [-0.25, -0.225, 0.0],
        [0.25, -0.225, 0.0],
        [0.25, 0.225, 0.0],
        [-0.25, 0.225, 0.0],
    ]
    assert kwargs == {"tag_z": 0.0, "sigma": 0.001, "rate": None}
    project["noise"] = "per_anchor"
    assert model.parameters(project, 1)[1]["sigma"] == [0.001] * 4
    project["noise"] = "rate"
    assert model.parameters(project, 0)[1]["rate"] == pytest.approx(0.001)


def test_grid_axis_uses_cell_centers_and_mask_excludes_rectangle():
    project = model.example()
    project.update(radius=1.0, step=0.8, exclude=[0.4, 0.4])
    result = model.calc_grid(project, 0)
    expected = np.array([-2 / 3, 0.0, 2 / 3])
    np.testing.assert_allclose(result["x"], expected)
    np.testing.assert_allclose(result["y"], expected)
    assert result["mask"].tolist() == [[True, True, True], [True, False, True], [True, True, True]]
    assert result["rmse"].shape == (3, 3)
    assert not result["x"].flags.writeable and not result["mask"].flags.writeable


def test_grid_cancellation_and_grid_size_limits():
    project = model.example()
    assert model.calc_grid(project, 0, cancelled=lambda: True) is None
    project.update(radius=100.0, step=0.0001)
    with pytest.raises(ValueError, match="2~800"):
        model.calc_grid(project, 0)


def test_stats_counts_masked_invalid_cells_and_percentage():
    data = {
        "mask": np.array([[True, True], [False, True]]),
        "valid": np.array([[True, False], [True, True]]),
        "rmse": np.array([[0.05, np.nan], [0.01, 0.2]]),
        "condition": np.array(
            [
                [
                    2.0,
                    1.0,
                ],
                [1.0, 1e6],
            ]
        ),
    }
    got = model.stats(data, 0.1)
    assert got == {
        "total": 3,
        "valid": 2,
        "excluded": 1,
        "invalid": 1,
        "hits": 1,
        "percent": pytest.approx(100 / 3),
        "mean": pytest.approx(0.125),
        "p95": pytest.approx(0.1925),
        "maximum": 0.2,
        "warnings": 1,
    }
    common = np.array([[False, False], [False, True]])
    assert model.stats(data, 0.1, common)["mean"] == 0.2


def test_ellipse_axes_and_radial_tangential_sigma():
    major, minor, angle, radial, tangent = model.ellipse(np.eye(2), (1.0, 0.0))
    assert major == pytest.approx(math.sqrt(5.991464547))
    assert minor == pytest.approx(major)
    assert angle == pytest.approx(math.pi / 2) or angle == pytest.approx(-math.pi / 2)
    assert radial == pytest.approx(1.0) and tangent == pytest.approx(1.0)
    major, minor, _, radial, tangent = model.ellipse(np.diag([4.0, 1.0]), (1.0, 0.0))
    assert major == pytest.approx(math.sqrt(4 * 5.991464547))
    assert minor == pytest.approx(math.sqrt(5.991464547))
    assert radial == pytest.approx(2.0) and tangent == pytest.approx(1.0)


def test_scale_bounds_filters_invalid_values_and_handles_constants():
    assert model.scale_bounds([np.array([np.nan, 2.0, 0.0]), np.array([4.0, np.inf])], False) == (
        0.0,
        4.0,
    )
    assert model.scale_bounds([np.array([-1.0, 0.0, 2.0, np.nan])], True) == (2.0, 2.002)
    assert model.scale_bounds([np.array([np.nan, -1.0])], True) == (0.001, 1.0)


def test_save_project_replace_failure_preserves_original(tmp_path, monkeypatch):
    target = tmp_path / "project.alproj"
    target.write_text("original bytes", encoding="utf-8")

    def fail_replace(source, destination):
        raise OSError("simulated replace failure")

    monkeypatch.setattr("anchorlab.storage.os.replace", fail_replace)
    with pytest.raises(OSError, match="simulated"):
        save_project(target, model.example())
    assert target.read_text(encoding="utf-8") == "original bytes"
    assert list(tmp_path.iterdir()) == [target]
