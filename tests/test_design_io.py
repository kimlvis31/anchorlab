from __future__ import annotations

import csv
import hashlib
import json

import numpy as np
import pytest

from anchorlab.model import example
from anchorlab.storage import load_project
from anchorlab.design_io import export_design, load_config


def sample_result(project):
    axis = np.array([-0.5, 0.5])
    mask = np.array([[True, False], [True, True]])
    layout = json.loads(json.dumps(project["layouts"][project["active"]]))
    stats = {"cells": 3, "valid": 3, "mean": 0.1, "p95": 0.2, "max": 0.3, "coverage": 80.0}
    audit = {
        "attempts": 12,
        "success": 90.0,
        "outside": 1.0,
        "failure": 2.0,
        "disagreement": 3.0,
        "accepted": 85.0,
    }
    state = {
        "layout": layout,
        "rmse": np.array([[0.1, np.nan], [0.2, 0.3]]),
        "install_rmse": np.array([[0.4, np.nan], [0.5, 0.6]]),
        "stats": stats,
        "installation": stats,
        "audit": audit,
        "audit_code": np.zeros((3, 8), dtype=np.uint8),
        "audit_hit": np.ones((3, 8), dtype=bool),
        "failures": [
            {"id": "A1", "cells": 3, "valid": 2, "mean": 0.1, "p95": 0.2, "max": 0.3, "coverage": 66.0}
        ],
    }
    return {"axis": axis, "mask": mask, "before": state, "after": state, "evaluated": 24}


def test_export_writes_reproducible_bundle_and_preserves_inactive_layout(tmp_path):
    project = example()
    result = sample_result(project)
    png = b"\x89PNG\r\n\x1a\nfixture"
    out = export_design(tmp_path, project, {"n": 2, "seed": 7}, result, png)
    assert out.is_dir()
    expected = {
        "original.alproj",
        "proposed.alproj",
        "config.json",
        "workspace.png",
        "design.npz",
        "cells.csv",
        "failures.csv",
        "report.md",
        "manifest.json",
    }
    assert {p.name for p in out.iterdir()} == expected
    original = load_project(out / "original.alproj")
    proposed = load_project(out / "proposed.alproj")
    assert original["layouts"][1 - project["active"]] == project["layouts"][1 - project["active"]]
    assert proposed["layouts"][1 - project["active"]] == project["layouts"][1 - project["active"]]
    assert (out / "workspace.png").read_bytes() == png
    with (out / "cells.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 3
    assert rows[0]["before_predicted_rmse_m"] == "0.10000000000000001"
    assert rows[0]["after_installation_rmse_m"] == "0.40000000000000002"
    with (out / "failures.csv").open(encoding="utf-8-sig", newline="") as stream:
        failures = list(csv.DictReader(stream))
    assert [r["design"] for r in failures] == ["before", "after"]
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "## 비선형 검증 결과" in report and "성공률 (%)" in report
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    for name, digest in manifest["files_sha256"].items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
    assert manifest["audit"]["before"] == result["before"]["audit"]
    assert manifest["recommended"] is None
    with np.load(out / "design.npz", allow_pickle=False) as archive:
        assert (
            archive["before_audit_hit"].shape == (3, 8) and archive["before_audit_hit"].dtype.kind == "b"
        )
        assert archive["after_installation_rmse"].shape == (2, 2)
    assert export_design(tmp_path, project, {"n": 2}, result, png) != out


def test_load_config_reads_json_object(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"n": 25, "objective": "p95"}\n', encoding="utf-8")
    assert load_config(path) == {"n": 25, "objective": "p95"}
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(path)


def test_export_rejects_bad_png_and_cleans_partial_folder(tmp_path):
    project = example()
    with pytest.raises(ValueError):
        export_design(tmp_path, project, {}, sample_result(project), b"")
    assert list(tmp_path.iterdir()) == []
