from __future__ import annotations

import csv
import json
import math
import os
from pathlib import Path
from typing import Any

import numpy as np

from .polar import angular_stats


def _finite_number(value: Any, label: str) -> float:
    if isinstance(value, (bool, np.bool_)) or not isinstance(
        value, (int, float, np.integer, np.floating)
    ):
        raise ValueError(f"{label}은(는) 숫자여야 합니다.")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{label}은(는) 유한한 값이어야 합니다.")
    return result


def _safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(v) for v in value]
    if isinstance(value, np.ndarray):
        return _safe(value.tolist())
    if isinstance(value, np.generic):
        return _safe(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _jsonable(value: Any, label: str) -> Any:
    try:
        return json.loads(json.dumps(_safe(value), ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label}에는 JSON으로 표현할 수 있는 값만 허용됩니다.") from exc


def _float_text(value: Any) -> str:
    number = float(value)
    return format(number, ".17g") if math.isfinite(number) else ""


def write_polar(
    folder: str | os.PathLike[str],
    profile: dict,
    visible: list[str],
    metric: str,
    log: bool,
    selected_deg: float | None,
) -> tuple[Path, Path]:
    """Write azimuth samples and JSON metadata into an existing export_run folder."""
    out = Path(folder)
    if not out.is_dir():
        raise ValueError("내보내기 폴더가 존재해야 합니다.")
    if not isinstance(profile, dict) or not {"radius_m", "degrees", "xy", "layouts", "errors"}.issubset(
        profile
    ):
        raise ValueError("profile 항목이 올바르지 않습니다.")
    radius = _finite_number(profile["radius_m"], "radius_m")
    if radius <= 0:
        raise ValueError("radius_m은 0보다 커야 합니다.")
    if metric not in ("rmse", "gdop"):
        raise ValueError("metric은 rmse 또는 gdop이어야 합니다.")
    if type(log) is not bool:
        raise ValueError("log는 참/거짓이어야 합니다.")
    if (
        not isinstance(visible, list)
        or not visible
        or len(set(visible)) != len(visible)
        or any(v not in ("A", "B") for v in visible)
    ):
        raise ValueError("visible은 A 및 B의 중복 없는 목록이어야 합니다.")
    selected = None if selected_deg is None else _finite_number(selected_deg, "selected_deg")
    degrees = np.asarray(profile["degrees"])
    xy = np.asarray(profile["xy"])
    if (
        degrees.ndim != 1
        or degrees.size < 1
        or degrees.dtype.kind not in "fiu"
        or not np.isfinite(degrees).all()
    ):
        raise ValueError("degrees는 유한한 1차원 각도 배열이어야 합니다.")
    if xy.shape != (degrees.size, 2) or xy.dtype.kind not in "fiu" or not np.isfinite(xy).all():
        raise ValueError("xy shape 또는 좌표 자료형이 올바르지 않습니다.")
    if np.any(np.diff(degrees) <= 0):
        raise ValueError("degrees는 오름차순이어야 합니다.")
    layouts = profile["layouts"]
    if not isinstance(layouts, list) or len(layouts) != 2:
        raise ValueError("layouts에는 A와 B 두 결과가 필요합니다.")
    prepared = []
    for label, item in zip(("A", "B"), layouts):
        required = {"rmse", "gdop", "valid", "reason"}
        if not isinstance(item, dict) or not required.issubset(item):
            raise ValueError(f"{label} 결과 항목이 누락됐습니다.")
        arrays = {key: np.asarray(item[key]) for key in required}
        if any(arr.ndim != 1 or arr.size != degrees.size for arr in arrays.values()):
            raise ValueError(f"{label} 결과 배열 길이가 degrees와 다릅니다.")
        if arrays["rmse"].dtype.kind not in "fiu" or arrays["gdop"].dtype.kind not in "fiu":
            raise ValueError(f"{label} 지표에는 숫자 배열이 필요합니다.")
        if arrays["valid"].dtype.kind != "b" or arrays["reason"].dtype.kind not in "US":
            raise ValueError(f"{label} valid/reason 자료형이 올바르지 않습니다.")
        if np.isinf(arrays["rmse"]).any() or np.isinf(arrays["gdop"]).any():
            raise ValueError(f"{label} 지표에 inf 값이 있습니다.")
        if (
            not np.isfinite(arrays["rmse"][arrays["valid"]]).all()
            or not np.isfinite(arrays["gdop"][arrays["valid"]]).all()
        ):
            raise ValueError(f"{label} 유효 지표에 유한한 값이 필요합니다.")
        prepared.append(arrays)
    errors = profile["errors"]
    if not isinstance(errors, list) or len(errors) != 2 or any(not isinstance(e, str) for e in errors):
        raise ValueError("errors에는 A와 B의 문자열이 필요합니다.")
    summaries = {}
    for label, item in zip(("A", "B"), prepared):
        summaries[label] = {
            name: _jsonable(angular_stats(item[name][item["valid"]]), f"{label}.{name} summary")
            for name in ("rmse", "gdop")
        }
    csv_path = out / "azimuth.csv"
    json_path = out / "polar.json"
    fields = [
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
    with csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for i, angle in enumerate(degrees):
            row = {
                "angle_deg": _float_text(angle),
                "radius_m": _float_text(radius),
                "x_m": _float_text(xy[i, 0]),
                "y_m": _float_text(xy[i, 1]),
            }
            for label, item in zip(("A", "B"), prepared):
                is_valid = bool(item["valid"][i])
                row[f"{label}_rmse_m"] = _float_text(item["rmse"][i]) if is_valid else ""
                row[f"{label}_gdop"] = _float_text(item["gdop"][i]) if is_valid else ""
                row[f"{label}_valid"] = is_valid
                row[f"{label}_reason"] = str(item["reason"][i])
            writer.writerow(row)
    metadata = {
        "radius_m": radius,
        "visible": visible,
        "metric": metric,
        "log": log,
        "selected_deg": selected,
        "bearing_convention": "+X counterclockwise",
        "origin": [0.0, 0.0],
        "resolution_deg": (
            0.1
            if degrees.size == 3600 and np.allclose(np.diff(degrees), 0.1, rtol=0, atol=1e-12)
            else (float(np.median(np.diff(degrees))) if degrees.size > 1 else None)
        ),
        "excluded_zones_ignored": True,
        "errors": errors,
        "summary_stats": summaries,
    }
    json_path.write_text(
        json.dumps(_safe(metadata), ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return csv_path, json_path
