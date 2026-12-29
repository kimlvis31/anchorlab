from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from .quality import trial_quality
from .storage import load_project, save_project, validate_project

_METRIC_KEYS = (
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
_RESULT_KEYS = {"config", "methods", "starts", "axis", "mask", "theory", "metrics", "raw"}
_METHODS = ("wls", "gn", "lm")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _jsonable(value: Any, label: str) -> None:
    try:
        json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label}은(는) 유한한 JSON 값이어야 합니다.") from exc


def _array(value: Any, name: str, kinds: str = "biuf") -> np.ndarray:
    try:
        arr = np.asarray(value)
    except Exception as exc:
        raise ValueError(f"{name} 배열을 읽을 수 없습니다.") from exc
    if arr.dtype.kind not in kinds:
        raise ValueError(f"{name} 배열 자료형이 지원되지 않습니다.")
    if arr.dtype.kind in "fiu" and np.isinf(arr).any():
        raise ValueError(f"{name} 배열에 inf가 있습니다.")
    return arr


def _version() -> str:
    from . import __version__

    return str(__version__)


def _validate_result(result: dict) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    if not isinstance(result, dict) or set(result) != _RESULT_KEYS:
        raise ValueError("result 항목이 올바르지 않습니다.")
    config = result["config"]
    if not isinstance(config, dict):
        raise ValueError("config는 객체여야 합니다.")
    _jsonable(config, "config")
    if result["methods"] != list(_METHODS):
        raise ValueError("methods는 wls, gn, lm 순서여야 합니다.")
    starts = result["starts"]
    if not isinstance(starts, list) or len(starts) != 2:
        raise ValueError("starts는 두 시작 좌표를 포함해야 합니다.")
    for i, point in enumerate(starts):
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError(f"starts[{i}]는 [x, y]여야 합니다.")
        if any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in point
        ):
            raise ValueError(f"starts[{i}] 좌표는 유한한 숫자여야 합니다.")
    axis = _array(result["axis"], "axis")
    mask = _array(result["mask"], "mask", "b")
    if axis.ndim != 1 or axis.size < 1 or mask.shape != (axis.size, axis.size):
        raise ValueError("axis/mask shape이 일치하지 않습니다.")
    if not np.isfinite(axis).all():
        raise ValueError("axis에는 유한한 좌표만 허용됩니다.")
    theory = _array(result["theory"], "theory")
    if theory.shape != mask.shape:
        raise ValueError("theory shape이 mask와 다릅니다.")
    metrics_in = result["metrics"]
    if not isinstance(metrics_in, dict) or set(metrics_in) != set(_METRIC_KEYS):
        raise ValueError("metrics 지표 항목이 올바르지 않습니다.")
    metric_arrays: dict[str, np.ndarray] = {}
    expected = (3, 2, axis.size, axis.size)
    for name in _METRIC_KEYS:
        arr = _array(metrics_in[name], f"metrics.{name}")
        if arr.shape != expected:
            raise ValueError(f"metrics.{name} shape이 {expected}와 다릅니다.")
        metric_arrays[name] = arr
    raw_in = result["raw"]
    if not isinstance(raw_in, dict):
        raise ValueError("raw는 배열 객체여야 합니다.")
    raw_arrays: dict[str, np.ndarray] = {}
    for name, value in raw_in.items():
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_]+", name):
            raise ValueError("raw 키는 영문자, 숫자, 밑줄만 사용할 수 있습니다.")
        raw_arrays[name] = _array(value, f"raw.{name}", "biufUS")
    return {
        "axis": axis,
        "mask": mask,
        "theory": theory,
        **{f"metric_{k}": v for k, v in metric_arrays.items()},
        **{f"raw_{k}": v for k, v in raw_arrays.items()},
    }, metric_arrays


def _allocate(folder: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("trials_%Y%m%dT%H%M%S_%fZ")
    candidate = folder / stamp
    suffix = 1
    while candidate.exists():
        candidate = folder / f"{stamp}_{suffix}"
        suffix += 1
    candidate.mkdir()
    return candidate


def export_trials(folder: str | os.PathLike[str], project: dict, result: dict, png: bytes) -> Path:
    """Export a complete, hash-verified trial bundle and return its unique folder."""
    validate_project(project)
    if not isinstance(png, bytes) or not png:
        raise ValueError("png는 비어 있지 않은 bytes여야 합니다.")
    arrays, metric_arrays = _validate_result(result)
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    out = _allocate(root)
    try:
        settings_path = out / "settings.alproj"
        save_project(settings_path, project)
        npz_path = out / "trials.npz"
        np.savez_compressed(npz_path, **arrays)
        png_path = out / "workspace.png"
        png_path.write_bytes(png)
        csv_path = out / "metrics.csv"
        valid = arrays["raw_status"] == "ok"
        beyond = (np.abs(arrays["raw_xy"]) > project["radius"]).any(-1)
        with np.errstate(invalid="ignore", divide="ignore"):
            outside = (valid & beyond).sum(-1) * 100.0 / valid.sum(-1)
        csv_metrics = dict(metric_arrays, miss=100.0 - metric_arrays["success"], outside=outside)
        _, screened = trial_quality(result, project["radius"])
        csv_metrics.update(screened)
        fields = [
            "method_index",
            "method",
            "start_index",
            "ix",
            "iy",
            "x_m",
            "y_m",
            "mask",
            "theory_m",
            *csv_metrics,
        ]
        with csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            axis = arrays["axis"]
            mask = arrays["mask"]
            theory = arrays["theory"]
            for method_index, method in enumerate(_METHODS):
                for start_index in range(2):
                    for iy in range(len(axis)):
                        for ix in range(len(axis)):
                            row = {
                                "method_index": method_index,
                                "method": method,
                                "start_index": start_index,
                                "ix": ix,
                                "iy": iy,
                                "x_m": format(float(axis[ix]), ".17g"),
                                "y_m": format(float(axis[iy]), ".17g"),
                                "mask": bool(mask[iy, ix]),
                                "theory_m": ""
                                if np.isnan(theory[iy, ix])
                                else format(float(theory[iy, ix]), ".17g"),
                            }
                            for name, arr in csv_metrics.items():
                                value = arr[method_index, start_index, iy, ix]
                                row[name] = (
                                    ""
                                    if isinstance(value, (float, np.floating)) and np.isnan(value)
                                    else format(float(value), ".17g")
                                )
                            writer.writerow(row)
        arrays_manifest = {
            key: {"shape": list(value.shape), "dtype": str(value.dtype)} for key, value in arrays.items()
        }
        manifest = {
            "format": "AnchorLab trials",
            "schema_version": 1,
            "app_version": _version(),
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "files_sha256": {
                name: _sha256(out / name)
                for name in ("settings.alproj", "trials.npz", "metrics.csv", "workspace.png")
            },
            "settings": {
                "filename": "settings.alproj",
                "schema_version": project["schema_version"],
                "active_layout": project["active"],
                "noise_model": project["noise"],
                "sigma_m": project["sigma"],
                "rate_percent": project["rate"],
                "threshold_m": project["threshold"],
            },
            "result_metadata": {
                "config": result["config"],
                "methods": result["methods"],
                "starts": result["starts"],
            },
            "arrays": arrays_manifest,
            "array_semantics": {
                "pair_screen": "retained (%) requires both ok, within radius square and separation <= configured threshold. screened_rmse (m) conditional. screened_success (%) uses all attempts.",
                "axis": "cell-center coordinates in metres; shared x/y axis",
                "mask": "True marks cells actually tested; central exclusion and theoretical invalid cells are False",
                "theory": "theoretical RMSE in metres; NaN is preserved where undefined",
                "metrics": {
                    "rmse": "m, conditional on ok trials",
                    "bias": "m magnitude, conditional on ok trials",
                    "p95": "m, conditional on ok trials",
                    "failure": "%",
                    "success": "%, target met and ok among all trials",
                    "separation": "% of jointly ok pairs differing by more than separation_m",
                    "ratio": "RMSE divided by theoretical RMSE",
                    "iterations": "mean count",
                    "ok_count": "count",
                    "joint_count": "count",
                },
                "csv_derived": {
                    "miss": "% of attempts that did not meet target",
                    "outside": "% of ok results outside evaluation square",
                },
                "raw": "solver-level arrays; shapes and dtypes are listed in arrays",
            },
            "assumptions": {
                "sigma_model": "provided by project and config",
                "theoretical_and_field_validation": "not verified",
            },
        }
        (out / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise
    return out


def load_trials(folder: str | os.PathLike[str]) -> tuple[dict, dict]:
    """Verify hashes and return (project, result) from a trial bundle."""
    root = Path(folder)
    try:
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"실행 manifest를 읽을 수 없습니다: {exc}") from exc
    required_manifest = {
        "format",
        "schema_version",
        "app_version",
        "created_utc",
        "files_sha256",
        "settings",
        "result_metadata",
        "arrays",
        "array_semantics",
        "assumptions",
    }
    if (
        not isinstance(manifest, dict)
        or set(manifest) != required_manifest
        or manifest["format"] != "AnchorLab trials"
        or manifest["schema_version"] != 1
    ):
        raise ValueError("지원하지 않는 trial manifest입니다.")
    filenames = ("settings.alproj", "trials.npz", "metrics.csv", "workspace.png")
    hashes = manifest["files_sha256"]
    if not isinstance(hashes, dict) or set(hashes) != set(filenames):
        raise ValueError("manifest 파일 해시 목록이 올바르지 않습니다.")
    for name in filenames:
        try:
            actual = _sha256(root / name)
        except OSError as exc:
            raise ValueError(f"필수 파일을 읽을 수 없습니다: {name}") from exc
        if actual != hashes[name]:
            raise ValueError(f"파일 해시가 일치하지 않습니다: {name}")
    project = load_project(root / "settings.alproj")
    meta = manifest["result_metadata"]
    if not isinstance(meta, dict) or set(meta) != {"config", "methods", "starts"}:
        raise ValueError("manifest 결과 메타데이터가 올바르지 않습니다.")
    result = {"config": meta["config"], "methods": meta["methods"], "starts": meta["starts"]}
    arrays_meta = manifest["arrays"]
    expected_names = {"axis", "mask", "theory", *(f"metric_{k}" for k in _METRIC_KEYS)}
    raw_names = set()
    if not isinstance(arrays_meta, dict):
        raise ValueError("manifest 배열 정보가 올바르지 않습니다.")
    for key, info in arrays_meta.items():
        if key.startswith("raw_") and re.fullmatch(r"raw_[A-Za-z0-9_]+", key):
            raw_names.add(key)
        elif key not in expected_names:
            raise ValueError(f"지원하지 않는 NPZ 배열 키입니다: {key}")
        if (
            not isinstance(info, dict)
            or set(info) != {"shape", "dtype"}
            or not isinstance(info["shape"], list)
            or not isinstance(info["dtype"], str)
        ):
            raise ValueError(f"manifest 배열 정보가 잘못됐습니다: {key}")
    if set(arrays_meta) != expected_names | raw_names:
        raise ValueError("필수 NPZ 배열 정보가 누락됐습니다.")
    try:
        with np.load(root / "trials.npz", allow_pickle=False) as archive:
            if set(archive.files) != set(arrays_meta):
                raise ValueError("NPZ 키가 manifest와 일치하지 않습니다.")
            arrays = {}
            for key, info in arrays_meta.items():
                value = archive[key].copy()
                if (
                    list(value.shape) != info["shape"]
                    or str(value.dtype) != info["dtype"]
                    or value.dtype.kind not in "biufUS"
                ):
                    raise ValueError(f"NPZ 배열 형식이 manifest와 다릅니다: {key}")
                arrays[key] = value
    except (OSError, ValueError) as exc:
        raise ValueError(f"trial 배열을 읽을 수 없습니다: {exc}") from exc
    result["axis"] = arrays.pop("axis")
    result["mask"] = arrays.pop("mask")
    result["theory"] = arrays.pop("theory")
    result["metrics"] = {name: arrays.pop(f"metric_{name}") for name in _METRIC_KEYS}
    result["raw"] = {key[4:]: arrays[key] for key in sorted(raw_names)}
    # Reapply shape/type checks so a self-consistent but unsupported manifest cannot load.
    _validate_result(result)
    return project, result
