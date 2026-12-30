from __future__ import annotations

import csv
import json

import numpy as np
import pytest

from anchorlab.model import example
from anchorlab.polar import polar_profile
from anchorlab.polar_io import write_polar


def test_write_polar_exports_degree_samples_and_json_summary(tmp_path):
    folder = tmp_path / "run"
    folder.mkdir()
    profile = polar_profile(example(), 1.25)
    profile["layouts"][0]["valid"][0] = False
    profile["layouts"][0]["rmse"][0] = np.nan
    profile["layouts"][0]["gdop"][0] = np.nan
    profile["layouts"][0]["reason"][0] = "fixture_invalid"
    csv_path, json_path = write_polar(folder, profile, ["A", "B"], "rmse", False, 90.0)
    assert csv_path.name == "azimuth.csv"
    assert json_path.name == "polar.json"
    assert csv_path.read_bytes().startswith(b"\xef\xbb\xbf")
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == [
            "angle_deg",
            "radius_m",
            "x_m",
            "y_m",
            "A_rmse_m",
            "A_gdop",
            "A_valid",
            "A_reason",
            "B_rmse_m",
            "B_gdop",
            "B_valid",
            "B_reason",
        ]
        rows = list(reader)
    assert len(rows) == 3600
    assert rows[0]["angle_deg"] == "0"
    assert rows[900]["angle_deg"] == "90"
    assert float(rows[0]["x_m"]) == pytest.approx(1.25)
    assert float(rows[900]["y_m"]) == pytest.approx(1.25)
    invalid = next(row for row in rows if row["A_valid"] == "False")
    assert invalid["A_rmse_m"] == "" and invalid["A_gdop"] == ""
    metadata = json.loads(json_path.read_text(encoding="utf-8"))
    assert metadata["radius_m"] == 1.25
    assert metadata["visible"] == ["A", "B"]
    assert metadata["metric"] == "rmse" and metadata["log"] is False
    assert metadata["selected_deg"] == 90.0
    assert metadata["bearing_convention"] == "+X counterclockwise"
    assert metadata["origin"] == [0.0, 0.0]
    assert metadata["resolution_deg"] == pytest.approx(0.1)
    assert metadata["excluded_zones_ignored"] is True
    assert metadata["summary_stats"]["A"]["rmse"]["valid"] == int(profile["layouts"][0]["valid"].sum())
    assert metadata["summary_stats"]["A"]["rmse"]["min_deg"] == pytest.approx(44.4)
    assert metadata["resolution_deg"] == 0.1
    assert metadata["errors"] == profile["errors"]


def test_write_polar_records_all_invalid_stats_as_nulls(tmp_path):
    profile = polar_profile(example(), 0.5)
    item = profile["layouts"][1]
    item["valid"][:] = False
    item["rmse"][:] = np.nan
    item["gdop"][:] = np.nan
    folder = tmp_path / "run"
    folder.mkdir()
    _, json_path = write_polar(folder, profile, ["B"], "gdop", True, None)
    stats = json.loads(json_path.read_text(encoding="utf-8"))["summary_stats"]["B"]["rmse"]
    assert stats["valid"] == 0
    assert stats["min"] is None and stats["mean"] is None and stats["max_deg"] is None


def test_write_polar_rejects_invalid_profile_or_destination(tmp_path):
    profile = polar_profile(example(), 0.5)
    with pytest.raises(ValueError):
        write_polar(tmp_path / "missing", profile, ["A"], "rmse", False, None)
    folder = tmp_path / "run"
    folder.mkdir()
    with pytest.raises(ValueError):
        write_polar(folder, profile, ["A"], "bad", False, None)
