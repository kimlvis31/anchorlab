import csv
import json
from pathlib import Path
import numpy as np
import pytest
from anchorlab.storage import export_run, load_project, save_project, validate_project

ROOT = Path(__file__).resolve().parents[1]


def project(active=0):
    layouts = []
    for name, hy in (("A", 0.225), ("B", 0.25)):
        pts = [(-0.25, -hy), (0.25, -hy), (0.25, hy), (-0.25, hy)]
        layouts.append(
            {
                "name": name,
                "anchors": [
                    {"id": f"{name}{i + 1}", "x": x, "y": y, "z": 0.0, "enabled": True, "sigma": 0.001}
                    for i, (x, y) in enumerate(pts)
                ],
            }
        )
    return {
        "schema_version": 1,
        "layouts": layouts,
        "active": active,
        "tag_z": 0.0,
        "radius": 3.0,
        "step": 0.05,
        "sigma": 0.001,
        "noise": "fixed",
        "rate": 0.1,
        "threshold": 0.1,
        "exclude": [0.0, 0.0],
        "selected": [1.0, 0.0],
    }


def test_examples_roundtrip():
    for name, active in (("rectangle.alproj", 0), ("square.alproj", 1)):
        loaded = load_project(ROOT / "examples" / name)
        assert loaded["active"] == active
        assert len(loaded["layouts"]) == 2
        assert [a["id"] for a in loaded["layouts"][0]["anchors"]] == ["A1", "A2", "A3", "A4"]


def test_save_load_roundtrip(tmp_path):
    original = project(1)
    path = tmp_path / "nested" / "sample.alproj"
    save_project(path, original)
    assert load_project(path) == original


def test_validation_rejects_duplicate_anchor_id_and_nonfinite():
    value = project()
    value["layouts"][0]["anchors"][1]["id"] = "A1"
    with pytest.raises(ValueError, match="ID"):
        validate_project(value)
    value = project()
    value["step"] = float("nan")
    with pytest.raises(ValueError, match="유한"):
        validate_project(value)


def test_export_run_writes_safe_arrays_and_masked_csv(tmp_path):
    value = project()
    mask = np.array([[True, False], [True, True]])
    one = {
        "x": np.array([-1.0, 1.0]),
        "y": np.array([-2.0, 2.0]),
        "rmse": np.arange(4.0).reshape(2, 2),
        "gdop": np.ones((2, 2)),
        "valid": mask.copy(),
        "reason": np.full((2, 2), "ok"),
        "mask": mask,
        "cov": np.tile(np.eye(2), (2, 2, 1, 1)),
    }
    two = dict(one, rmse=one["rmse"] + 10)
    first = export_run(tmp_path, value, [one, two], "rmse")
    second = export_run(tmp_path, value, [one, two], "gdop")
    assert first != second
    assert load_project(first / "settings.alproj") == value
    with np.load(first / "results.npz", allow_pickle=False) as data:
        assert data["layout_0_mask"].tolist() == mask.tolist()
        assert data["layout_1_rmse"][0, 0] == 10
    with (first / "summary.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == int(mask.sum()) * 2
    assert rows[0]["x"] == "-1"
    manifest = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["metric"] == "rmse" and manifest["numpy_version"]


def test_export_rejects_bad_shape_without_leaving_partial_run(tmp_path):
    bad = {
        "x": np.array([0.0]),
        "y": np.array([0.0]),
        "rmse": np.zeros((2, 2)),
        "gdop": np.zeros((1, 1)),
        "valid": np.ones((1, 1), dtype=bool),
        "reason": np.full((1, 1), "ok"),
        "mask": np.ones((1, 1), dtype=bool),
        "cov": np.zeros((1, 1, 2, 2)),
    }
    good = dict(bad, rmse=np.zeros((1, 1)))
    with pytest.raises(ValueError, match="shape"):
        export_run(tmp_path, project(), [good, bad], "rmse")
    assert list(tmp_path.iterdir()) == []


def test_export_keeps_invalid_cell_nan_in_npz_and_blanks_csv(tmp_path):
    value = project()

    def result():
        cov = np.tile(np.eye(2), (1, 2, 1, 1)).astype(float)
        cov[0, 1] = np.nan
        return {
            "x": np.array([-1.0, 1.0]),
            "y": np.array([0.0]),
            "rmse": np.array([[0.1, np.nan]]),
            "gdop": np.array([[1.0, np.nan]]),
            "valid": np.array([[True, False]]),
            "reason": np.array([["ok", "invalid"]]),
            "mask": np.array([[True, True]]),
            "cov": cov,
        }

    run = export_run(tmp_path, value, [result(), result()], "rmse")
    with np.load(run / "results.npz", allow_pickle=False) as arrays:
        assert np.isnan(arrays["layout_0_rmse"][0, 1])
        assert np.isnan(arrays["layout_0_cov"][0, 1]).all()
    with (run / "summary.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    invalid = rows[1]
    assert invalid["rmse"] == "" and invalid["gdop"] == ""
    assert invalid["cov_00"] == "" and invalid["cov_11"] == ""


def test_export_rejects_nan_for_valid_cell_and_any_inf(tmp_path):
    def result(rmse):
        return {
            "x": np.array([0.0]),
            "y": np.array([0.0]),
            "rmse": np.array([[rmse]]),
            "gdop": np.ones((1, 1)),
            "valid": np.ones((1, 1), dtype=bool),
            "reason": np.full((1, 1), "ok"),
            "mask": np.ones((1, 1), dtype=bool),
            "cov": np.zeros((1, 1, 2, 2)),
        }

    with pytest.raises(ValueError, match="유효 셀 rmse"):
        export_run(tmp_path, project(), [result(np.nan), result(1.0)], "rmse")
    assert list(tmp_path.iterdir()) == []
    with pytest.raises(ValueError, match="inf"):
        export_run(tmp_path, project(), [result(np.inf), result(1.0)], "rmse")
    assert list(tmp_path.iterdir()) == []
