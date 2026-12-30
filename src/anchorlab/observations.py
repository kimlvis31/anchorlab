"""Import and analyze absolute-range observations with optional link-noise calibration.

Observation CSV columns: sample_id, truth_x_m, truth_y_m, anchor_id, anchor_x_m,
anchor_y_m, anchor_z_m, range_m. Optional columns: tag_z_m, rssi_dbm, bearing_deg.
Calibration CSV is either range_m,sigma_m or effective_rssi_dbm,sigma_m.
Directional gain CSV: bearing_deg,gain_dbi. Bearing is relative to antenna boresight.
"""

from __future__ import annotations

import csv
import io
import json
import math
from pathlib import Path

import numpy as np

OBS_REQUIRED = {
    "sample_id",
    "truth_x_m",
    "truth_y_m",
    "anchor_id",
    "anchor_x_m",
    "anchor_y_m",
    "anchor_z_m",
    "range_m",
}

# Packaged, clearly synthetic demonstration data. Values are noiseless modeled
# ranges with small deterministic offsets, not field measurements.
SYNTHETIC_DEMO_CSV = """sample_id,truth_x_m,truth_y_m,tag_z_m,anchor_id,anchor_x_m,anchor_y_m,anchor_z_m,range_m,rssi_dbm,bearing_deg
P01,0.10,0.10,0.0,A1,-0.4,-0.4,0.0,0.708106,-58.0,45
P01,0.10,0.10,0.0,A2,0.4,-0.4,0.0,0.583095,-61.0,135
P01,0.10,0.10,0.0,A3,0.4,0.4,0.0,0.424264,-55.0,225
P01,0.10,0.10,0.0,A4,-0.4,0.4,0.0,0.583095,-60.0,315
P02,0.25,-0.15,0.0,A1,-0.4,-0.4,0.0,0.696419,-66.0,25
P02,0.25,-0.15,0.0,A2,0.4,-0.4,0.0,0.291548,-51.0,155
P02,0.25,-0.15,0.0,A3,0.4,0.4,0.0,0.570088,-60.0,245
P02,0.25,-0.15,0.0,A4,-0.4,0.4,0.0,0.851469,-64.0,335
P03,-0.20,0.30,0.0,A1,-0.4,-0.4,0.0,0.728011,-60.0,55
P03,-0.20,0.30,0.0,A2,0.4,-0.4,0.0,0.921954,-64.0,125
P03,-0.20,0.30,0.0,A3,0.4,0.4,0.0,0.608276,-58.0,235
P03,-0.20,0.30,0.0,A4,-0.4,0.4,0.0,0.223607,-50.0,305
"""


def _read_rows(source: str | Path | io.TextIOBase) -> list[dict[str, str]]:
    try:
        if hasattr(source, "read"):
            text = source.read()
        else:
            text = Path(source).read_text(encoding="utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise ValueError("CSV 헤더가 없습니다.")
        return [
            {str(k).strip(): (v or "").strip() for k, v in row.items() if k is not None}
            for row in reader
        ]
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise ValueError(f"CSV를 읽지 못했습니다: {exc}") from exc


def _number(row: dict, key: str, line: int, *, optional=False) -> float | None:
    raw = row.get(key, "")
    if optional and raw == "":
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{line}행 {key} 값이 숫자가 아닙니다.") from exc
    if not math.isfinite(value):
        raise ValueError(f"{line}행 {key} 값은 유한해야 합니다.")
    return value


def load_observations(source: str | Path | io.TextIOBase) -> dict:
    rows = _read_rows(source)
    if not rows:
        raise ValueError("관측 CSV에 데이터 행이 없습니다.")
    missing = OBS_REQUIRED - set(rows[0])
    if missing:
        raise ValueError("필수 열 누락: " + ", ".join(sorted(missing)))
    anchors: dict[str, np.ndarray] = {}
    grouped: dict[str, dict] = {}
    for line, row in enumerate(rows, start=2):
        sid, aid = row.get("sample_id", ""), row.get("anchor_id", "")
        if not sid or not aid:
            raise ValueError(f"{line}행 sample_id와 anchor_id는 비어 있을 수 없습니다.")
        truth = np.array(
            [_number(row, "truth_x_m", line), _number(row, "truth_y_m", line)], float
        )
        tag_z = _number(row, "tag_z_m", line, optional=True)
        tag_z = 0.0 if tag_z is None else tag_z
        anchor = np.array(
            [
                _number(row, "anchor_x_m", line),
                _number(row, "anchor_y_m", line),
                _number(row, "anchor_z_m", line),
            ],
            float,
        )
        measured = _number(row, "range_m", line)
        rssi = _number(row, "rssi_dbm", line, optional=True)
        bearing = _number(row, "bearing_deg", line, optional=True)
        if measured <= 0:
            raise ValueError(f"{line}행 range_m은 0보다 커야 합니다.")
        if aid in anchors and not np.allclose(anchors[aid], anchor, atol=1e-9, rtol=0):
            raise ValueError(f"앵커 {aid} 좌표가 행마다 다릅니다.")
        anchors[aid] = anchor
        sample = grouped.setdefault(sid, {"truth": truth, "tag_z": tag_z, "links": []})
        if not np.allclose(
            sample["truth"], truth, atol=1e-9, rtol=0
        ) or not math.isclose(sample["tag_z"], tag_z, abs_tol=1e-9):
            raise ValueError(f"sample_id {sid}의 truth 좌표가 일치하지 않습니다.")
        if any(link["anchor_id"] == aid for link in sample["links"]):
            raise ValueError(f"sample_id {sid}에 앵커 {aid}가 중복됐습니다.")
        sample["links"].append(
            {
                "anchor_id": aid,
                "range_m": measured,
                "rssi_dbm": rssi,
                "bearing_deg": bearing,
            }
        )
    for sid, sample in grouped.items():
        if len(sample["links"]) < 3:
            raise ValueError(f"sample_id {sid}에는 앵커 측정이 3개 이상 필요합니다.")
    return {"anchors": anchors, "samples": grouped, "row_count": len(rows)}


def load_calibration(source: str | Path | io.TextIOBase) -> dict:
    rows = _read_rows(source)
    if not rows:
        raise ValueError("보정 CSV에 데이터 행이 없습니다.")
    fields = set(rows[0])
    if {"range_m", "sigma_m"}.issubset(fields):
        xkey, mode = "range_m", "range"
    elif {"effective_rssi_dbm", "sigma_m"}.issubset(fields):
        xkey, mode = "effective_rssi_dbm", "rssi"
    else:
        raise ValueError(
            "보정 열은 range_m,sigma_m 또는 effective_rssi_dbm,sigma_m이어야 합니다."
        )
    points = [
        (_number(row, xkey, i), _number(row, "sigma_m", i))
        for i, row in enumerate(rows, 2)
    ]
    if len(points) < 2 or any(s <= 0 for _, s in points):
        raise ValueError(
            "보정표에는 서로 다른 축의 양의 sigma 값이 2개 이상 필요합니다."
        )
    points.sort()
    if any(points[i][0] >= points[i + 1][0] for i in range(len(points) - 1)):
        raise ValueError("보정표 축 값은 중복 없이 증가해야 합니다.")
    return {
        "mode": mode,
        "x": np.array([p[0] for p in points]),
        "sigma": np.array([p[1] for p in points]),
    }


def load_gain_table(
    source: str | Path | io.TextIOBase | None,
) -> tuple[np.ndarray, np.ndarray] | None:
    if source is None:
        return None
    rows = _read_rows(source)
    if not rows or not {"bearing_deg", "gain_dbi"}.issubset(rows[0]):
        raise ValueError("방향 이득표에는 bearing_deg,gain_dbi 열이 필요합니다.")
    values = sorted(
        (_number(row, "bearing_deg", i) % 360, _number(row, "gain_dbi", i))
        for i, row in enumerate(rows, 2)
    )
    angles = np.array([v[0] for v in values])
    gain = np.array([v[1] for v in values])
    if len(angles) < 2 or np.any(np.diff(angles) <= 0):
        raise ValueError("방향 이득표 각도는 중복 없이 2개 이상이어야 합니다.")
    return angles, gain


def _gain_at(bearing: np.ndarray, table: tuple[np.ndarray, np.ndarray]) -> np.ndarray:
    angles, gain = table
    # Periodic linear interpolation includes the wrap between last and first bin.
    xp = np.r_[angles[-1] - 360, angles, angles[0] + 360]
    yp = np.r_[gain[-1], gain, gain[0]]
    return np.interp(np.mod(bearing, 360), xp, yp)


def _summary(values: list[float]) -> dict:
    a = np.asarray(values, dtype=float)
    if not len(a):
        return {
            "count": 0,
            "bias_m": None,
            "std_m": None,
            "rmse_m": None,
            "p95_abs_m": None,
        }
    return {
        "count": len(a),
        "bias_m": float(a.mean()),
        "std_m": float(a.std(ddof=1)) if len(a) > 1 else 0.0,
        "rmse_m": float(np.sqrt(np.mean(a * a))),
        "p95_abs_m": float(np.percentile(np.abs(a), 95)),
    }


def _position_fit(
    anchors: np.ndarray,
    ranges: np.ndarray,
    weights: np.ndarray,
    start: np.ndarray,
    tag_z: float,
) -> np.ndarray:
    p = np.asarray(start, float).copy()
    for _ in range(80):
        dxy = p[None, :] - anchors[:, :2]
        dist = np.maximum(np.linalg.norm(dxy, axis=1), 1e-9)
        predicted = np.hypot(dist, tag_z - anchors[:, 2])
        jac = dxy / predicted[:, None]
        residual = predicted - ranges
        h = jac.T @ (weights[:, None] * jac)
        g = jac.T @ (weights * residual)
        try:
            step = np.linalg.solve(h + np.eye(2) * 1e-12, g)
        except np.linalg.LinAlgError:
            break
        if not np.isfinite(step).all():
            break
        p -= step
        if np.linalg.norm(step) < 1e-8:
            break
    return p


def analyze_observations(
    data: dict, calibration: dict | None = None, gain_table=None
) -> dict:
    """Analyze range residuals, unweighted position estimates and calibrated local information."""
    if not isinstance(data, dict) or not data.get("samples"):
        raise ValueError("관측 데이터가 비어 있습니다.")
    if (
        calibration is not None
        and calibration.get("mode") == "rssi"
        and gain_table is not None
        and any(
            link["bearing_deg"] is None
            for s in data["samples"].values()
            for link in s["links"]
        )
    ):
        raise ValueError(
            "방향 이득표를 쓰려면 모든 관측 링크에 bearing_deg가 필요합니다."
        )
    residuals, by_anchor, position_errors, predicted = [], {}, [], []
    uncalibrated = calibration is None
    for sample in data["samples"].values():
        aids = [link["anchor_id"] for link in sample["links"]]
        anchors = np.array([data["anchors"][aid] for aid in aids], dtype=float)
        measured = np.array([link["range_m"] for link in sample["links"]], dtype=float)
        truth = sample["truth"]
        truth_3d = np.r_[truth, sample["tag_z"]]
        geometric = np.linalg.norm(anchors - truth_3d, axis=1)
        err = measured - geometric
        residuals.extend(err.tolist())
        for aid, e in zip(aids, err):
            by_anchor.setdefault(aid, []).append(float(e))
        # Range-only nonlinear least squares from anchor centroid; no truth used in fit.
        starts = [anchors[:, :2].mean(axis=0), np.array([0.0, 0.0])]
        fits = [
            _position_fit(anchors, measured, np.ones(len(aids)), start, sample["tag_z"])
            for start in starts
        ]
        fit = min(
            fits,
            key=lambda p: float(
                np.sum(
                    (
                        np.hypot(
                            np.linalg.norm(p[None, :] - anchors[:, :2], axis=1),
                            sample["tag_z"] - anchors[:, 2],
                        )
                        - measured
                    )
                    ** 2
                )
            ),
        )
        position_errors.append(float(np.linalg.norm(fit - truth)))
        dxy = truth[None, :] - anchors[:, :2]
        d3 = np.column_stack((dxy, np.full(len(aids), sample["tag_z"]) - anchors[:, 2]))
        dist = np.linalg.norm(d3, axis=1)
        jac = np.divide(
            dxy, dist[:, None], out=np.zeros_like(dxy), where=dist[:, None] > 0
        )
        if calibration is None:
            sigma = np.full(len(aids), 0.001)
        elif calibration["mode"] == "range":
            sigma = np.interp(geometric, calibration["x"], calibration["sigma"])
        else:
            rssi = np.array(
                [
                    np.nan if l["rssi_dbm"] is None else l["rssi_dbm"]
                    for l in sample["links"]
                ]
            )
            if not np.isfinite(rssi).all():
                raise ValueError(
                    "RSSI 보정 모드에서는 모든 링크에 rssi_dbm이 필요합니다."
                )
            bearing = np.array(
                [
                    0.0 if l["bearing_deg"] is None else l["bearing_deg"]
                    for l in sample["links"]
                ]
            )
            corrected = rssi - (
                _gain_at(bearing, gain_table) if gain_table is not None else 0.0
            )
            sigma = np.interp(corrected, calibration["x"], calibration["sigma"])
        info = jac.T @ ((1 / sigma**2)[:, None] * jac)
        try:
            condition = float(np.linalg.cond(info))
            if (dist == 0).any() or not math.isfinite(condition) or condition >= 1.0e10:
                raise np.linalg.LinAlgError("singular local information matrix")
            cov = np.linalg.inv(info)
            trace = float(np.trace(cov))
            pred_rmse = float(np.sqrt(trace))
            ref_sigma = float(np.sqrt(np.mean(sigma**2)))
            gdop = pred_rmse / ref_sigma
        except np.linalg.LinAlgError:
            pred_rmse, gdop = math.nan, math.nan
        predicted.append((gdop, pred_rmse, float(np.mean(sigma))))
    range_summary = _summary(residuals)
    anchor_summary = {aid: _summary(v) for aid, v in sorted(by_anchor.items())}
    pos = _summary(position_errors)
    pos = {
        "count": pos["count"],
        "mean_m": pos["bias_m"],
        "std_m": pos["std_m"],
        "rmse_m": pos["rmse_m"],
        "p95_m": pos["p95_abs_m"],
    }
    pg = np.array(predicted, dtype=float)
    pg_finite = np.isfinite(pg[:, 0]) & np.isfinite(pg[:, 1])

    def finite_mean(column):
        values = pg[pg_finite, column]
        return float(values.mean()) if len(values) else None

    def finite_p95(column):
        values = pg[pg_finite, column]
        return float(np.percentile(values, 95)) if len(values) else None

    return {
        "assumptions": [
            "입력은 알려진 truth 위치에서 얻은 절대 거리 측정이며 모든 단위는 m입니다.",
            "거리 편향/표준편차/RMSE는 측정 거리 − truth와 앵커로 계산한 기하학적 거리입니다.",
            "로그의 위치 추정은 truth를 초기값으로 쓰지 않는 2D 비가중 최소제곱이며 앵커 높이와 tag_z_m은 거리 계산에 반영합니다.",
            "예측 정보행렬은 truth 위치의 수평 단위 LOS Jacobian과 독립 링크 오차의 역분산 1/sigma²를 사용한 국소 선형 근사입니다.",
            "방향 이득 보정 RSSI는 effective_rssi_dbm = rssi_dbm − gain_dbi로 계산하고 표 범위 밖은 끝 값으로 고정합니다.",
            "보정표 미지정 시 예측 sigma는 0.001 m로 가정합니다. 이는 현장 보정값이 아닙니다."
            if uncalibrated
            else "예측 sigma는 제공된 보정표를 선형 보간하여 계산하며 표 범위 밖에서는 끝 값을 고정합니다.",
        ],
        "measurements": len(residuals),
        "samples": len(data["samples"]),
        "range_error": range_summary,
        "range_error_by_anchor": anchor_summary,
        "position_error": pos,
        "predicted": {
            "calibrated": not uncalibrated,
            "calibration_mode": "default_1mm" if uncalibrated else calibration["mode"],
            "weighted_gdop_mean": finite_mean(0),
            "weighted_gdop_p95": finite_p95(0),
            "position_rmse_mean_m": finite_mean(1),
            "position_rmse_p95_m": finite_p95(1),
            "mean_link_sigma_m": float(np.mean(pg[:, 2])),
            "valid_prediction_samples": int(pg_finite.sum()),
            "singular_prediction_samples": int((~pg_finite).sum()),
        },
    }


def export_summary(path: str | Path, summary: dict) -> None:
    Path(path).write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def demo_data() -> dict:
    return load_observations(io.StringIO(SYNTHETIC_DEMO_CSV))
