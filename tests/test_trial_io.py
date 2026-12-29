from __future__ import annotations

import csv
import hashlib
import json

import numpy as np
import pytest

import anchorlab
from anchorlab.model import example
from anchorlab.trial_io import export_trials, load_trials


def sample_result():
    n, trials, receiver_count = 2, 3, 5
    axis = np.array([-0.5, 0.5], dtype=float)
    mask = np.array([[True, False], [True, True]])
    theory = np.array([[0.01, np.nan], [0.02, 0.03]])
    metrics = {
        name: np.full((3, 2, n, n), float(index + 1))
        for index, name in enumerate(
            (
                "rmse",
                "bias",
                "p95",
                "failure",
                "success",
                "separation",
                "ratio",
                "iterations",
                "ok_count",
                "joint_count",
            )
        )
    }
    metrics["rmse"][0, 1, 0, 1] = np.nan
    xy = np.zeros((3, 2, n, n, trials, 2), dtype=float)
    xy[0, 0, 0, 0, 0] = np.nan
    status = np.full((3, 2, n, n, trials), "ok", dtype="U24")
    iterations = np.ones((3, 2, n, n, trials), dtype=np.int16)
    observations = np.zeros((n, n, trials, receiver_count - 1), dtype=float)
    return {
        "config": {
            "n": n,
            "trials": trials,
            "seed": 42,
            "max_iter": 80,
            "separation_m": 0.01,
            "index": 3,
            "N": receiver_count,
        },
        "methods": ["wls", "gn", "lm"],
        "starts": [[0.0, 0.0], [1.0, 0.0]],
        "axis": axis,
        "mask": mask,
        "theory": theory,
        "metrics": metrics,
        "raw": {"xy": xy, "status": status, "iterations": iterations, "observations": observations},
    }


def assert_same_array(left, right):
    np.testing.assert_equal(left, right)


def test_export_load_roundtrip_hashes_and_metric_csv(tmp_path, monkeypatch):
    monkeypatch.setattr(anchorlab, "__version__", "0.2.0b1")
    project, result = example(), sample_result()
    png = b"\x89PNG\r\n\x1a\nfixture"
    first = export_trials(tmp_path, project, result, png)
    second = export_trials(tmp_path, project, result, png)
    assert first != second
    assert (first / "workspace.png").read_bytes() == png
    manifest = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["app_version"] == "0.2.0b1"
    assert set(manifest["files_sha256"]) == {
        "settings.alproj",
        "trials.npz",
        "metrics.csv",
        "workspace.png",
    }
    for name, digest in manifest["files_sha256"].items():
        assert hashlib.sha256((first / name).read_bytes()).hexdigest() == digest
    assert manifest["arrays"]["raw_observations"]["shape"] == [2, 2, 3, 4]
    with (first / "metrics.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 3 * 2 * 2 * 2
    assert {row["method"] for row in rows} == {"wls", "gn", "lm"}
    assert {row["start_index"] for row in rows} == {"0", "1"}
    assert rows[1]["mask"] == "False" and rows[1]["theory_m"] == ""
    loaded_project, loaded = load_trials(first)
    assert loaded_project == project
    assert (
        loaded["config"] == result["config"]
        and loaded["methods"] == result["methods"]
        and loaded["starts"] == result["starts"]
    )
    for key in ("axis", "mask", "theory"):
        assert_same_array(loaded[key], result[key])
    for key in result["metrics"]:
        assert_same_array(loaded["metrics"][key], result["metrics"][key])
    for key in result["raw"]:
        assert_same_array(loaded["raw"][key], result["raw"][key])


def test_load_rejects_modified_npz(tmp_path):
    folder = export_trials(tmp_path, example(), sample_result(), b"png bytes")
    with (folder / "trials.npz").open("ab") as stream:
        stream.write(b"tamper")
    with pytest.raises(ValueError, match="해시"):
        load_trials(folder)


def test_rejects_unsupported_result_keys_before_creating_folder(tmp_path):
    result = sample_result()
    result["unexpected"] = np.array([1])
    with pytest.raises(ValueError, match="result 항목"):
        export_trials(tmp_path, example(), result, b"png bytes")
    assert list(tmp_path.iterdir()) == []


def test_export_failure_removes_only_created_bundle(tmp_path, monkeypatch):
    sentinel = tmp_path / "keep.txt"
    sentinel.write_text("preserve", encoding="utf-8")
    import anchorlab.trial_io as trial_io

    original = trial_io._sha256

    def fail_on_csv(path):
        if path.name == "metrics.csv":
            raise OSError("injected hash failure")
        return original(path)

    monkeypatch.setattr(trial_io, "_sha256", fail_on_csv)
    with pytest.raises(OSError, match="injected"):
        trial_io.export_trials(tmp_path, example(), sample_result(), b"png bytes")
    assert sentinel.read_text(encoding="utf-8") == "preserve"
    assert list(tmp_path.iterdir()) == [sentinel]
