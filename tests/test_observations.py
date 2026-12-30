from __future__ import annotations

import io
import json

import numpy as np
import pytest

from anchorlab.observations import (
    SYNTHETIC_DEMO_CSV,
    analyze_observations,
    demo_data,
    export_summary,
    load_calibration,
    load_gain_table,
    load_observations,
)


def test_load_and_analyze_synthetic_absolute_ranges():
    data = demo_data()
    assert data["row_count"] == 12
    assert len(data["samples"]) == 3
    result = analyze_observations(data)
    assert result["measurements"] == 12
    assert result["samples"] == 3
    assert result["range_error"]["rmse_m"] < 0.001
    assert result["position_error"]["count"] == 3
    assert result["predicted"]["calibrated"] is False
    assert result["predicted"]["calibration_mode"] == "default_1mm"
    assert any("truth 위치" in item for item in result["assumptions"])


def test_range_calibration_changes_weighted_prediction():
    data = demo_data()
    calibration = load_calibration(
        io.StringIO("range_m,sigma_m\n0.1,0.001\n2.0,0.01\n")
    )
    result = analyze_observations(data, calibration)
    assert result["predicted"]["calibrated"] is True
    assert result["predicted"]["calibration_mode"] == "range"
    assert result["predicted"]["mean_link_sigma_m"] > 0.001
    assert result["predicted"]["position_rmse_mean_m"] > 0


def test_rssi_calibration_with_directional_gain():
    data = demo_data()
    calibration = load_calibration(
        io.StringIO("effective_rssi_dbm,sigma_m\n-90,0.02\n-40,0.001\n")
    )
    gain = load_gain_table(
        io.StringIO("bearing_deg,gain_dbi\n0,2\n90,0\n180,-2\n270,0\n")
    )
    result = analyze_observations(data, calibration, gain)
    assert result["predicted"]["calibration_mode"] == "rssi"
    assert np.isfinite(result["predicted"]["weighted_gdop_mean"])


def test_rejects_inconsistent_or_incomplete_observations():
    text = SYNTHETIC_DEMO_CSV.replace("P01,0.10,0.10,0.0,A2", "P01,0.20,0.10,0.0,A2")
    with pytest.raises(ValueError, match="truth"):
        load_observations(io.StringIO(text))
    with pytest.raises(ValueError, match="3개 이상"):
        load_observations(
            io.StringIO(
                SYNTHETIC_DEMO_CSV.splitlines()[0]
                + "\n"
                + SYNTHETIC_DEMO_CSV.splitlines()[1]
            )
        )


def test_export_summary_is_valid_json(tmp_path):
    result = analyze_observations(demo_data())
    path = tmp_path / "summary.json"
    export_summary(path, result)
    assert json.loads(path.read_text(encoding="utf-8"))["samples"] == 3


def test_nonzero_tag_height_is_used_in_fit_and_range_residuals():
    rows = [
        "sample_id,truth_x_m,truth_y_m,tag_z_m,anchor_id,anchor_x_m,anchor_y_m,anchor_z_m,range_m"
    ]
    xy = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    truth = np.array([0.35, 0.42])
    tag_z = 0.7
    for i, (x, y) in enumerate(xy):
        distance = np.sqrt((truth[0] - x) ** 2 + (truth[1] - y) ** 2 + tag_z**2)
        rows.append(f"S,0.35,0.42,0.7,A{i},{x},{y},0,{distance:.12f}")
    result = analyze_observations(load_observations(io.StringIO("\n".join(rows))))
    assert result["range_error"]["rmse_m"] < 1e-10
    assert result["position_error"]["rmse_m"] < 1e-6


def test_singular_weighted_information_is_explicit_and_json_safe(tmp_path):
    rows = [
        "sample_id,truth_x_m,truth_y_m,anchor_id,anchor_x_m,anchor_y_m,anchor_z_m,range_m"
    ]
    for i, x in enumerate((-0.5, 0.0, 0.5)):
        rows.append(f"S,0,0,A{i},{x},0,0,{abs(x) + 0.1}")
    result = analyze_observations(load_observations(io.StringIO("\n".join(rows))))
    assert result["predicted"]["singular_prediction_samples"] == 1
    assert result["predicted"]["valid_prediction_samples"] == 0
    assert result["predicted"]["weighted_gdop_mean"] is None
    path = tmp_path / "summary.json"
    export_summary(path, result)
    assert (
        json.loads(path.read_text(encoding="utf-8"))["predicted"][
            "position_rmse_mean_m"
        ]
        is None
    )
