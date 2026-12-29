from __future__ import annotations
import csv
import hashlib
import json
import math
import os
import platform
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import numpy as np
from . import __version__

_PROJECT_KEYS = {
    "schema_version",
    "layouts",
    "active",
    "tag_z",
    "radius",
    "step",
    "sigma",
    "noise",
    "rate",
    "threshold",
    "exclude",
    "selected",
}
_ANCHOR_KEYS = {"id", "x", "y", "z", "enabled", "sigma"}
_LAYOUT_KEYS = {"name", "anchors"}


def _fail(message: str) -> None:
    raise ValueError(message)


def _number(value: Any, name: str, low: float, high: float, low_open: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail(f"{name}은(는) 숫자여야 합니다.")
    number = float(value)
    if not math.isfinite(number) or number > high or (number <= low if low_open else number < low):
        _fail(f"{name}은(는) {low}~{high} 범위의 유한한 값이어야 합니다.")
    return number


def validate_project(project: dict) -> None:
    """프로젝트 구조와 수치 범위를 검사하고, 잘못되면 한국어 ValueError를 발생시킨다."""
    if not isinstance(project, dict):
        _fail("프로젝트는 객체여야 합니다.")
    if set(project) != _PROJECT_KEYS:
        _fail(
            f"프로젝트 항목이 올바르지 않습니다. 누락: {sorted(_PROJECT_KEYS - set(project))}, 추가: {sorted(set(project) - _PROJECT_KEYS)}"
        )
    if type(project["schema_version"]) is not int or project["schema_version"] != 1:
        _fail("지원하는 schema_version은 1입니다.")
    layouts = project["layouts"]
    if not isinstance(layouts, list) or len(layouts) != 2:
        _fail("레이아웃은 정확히 2개여야 합니다.")
    for li, layout in enumerate(layouts):
        if not isinstance(layout, dict) or set(layout) != _LAYOUT_KEYS:
            _fail(f"레이아웃 {li}의 항목이 올바르지 않습니다.")
        if not isinstance(layout["name"], str) or not layout["name"].strip():
            _fail(f"레이아웃 {li} 이름은 비어 있을 수 없습니다.")
        anchors = layout["anchors"]
        if not isinstance(anchors, list) or not 3 <= len(anchors) <= 8:
            _fail(f"레이아웃 {li}에는 앵커가 3~8개 있어야 합니다.")
        ids: set[str] = set()
        for ai, anchor in enumerate(anchors):
            label = f"레이아웃 {li} 앵커 {ai}"
            if not isinstance(anchor, dict) or set(anchor) != _ANCHOR_KEYS:
                _fail(f"{label} 항목이 올바르지 않습니다.")
            aid = anchor["id"]
            if not isinstance(aid, str) or not aid.strip() or aid in ids:
                _fail(f"{label} ID는 비어 있지 않고 레이아웃 안에서 고유해야 합니다.")
            ids.add(aid)
            for axis in ("x", "y", "z"):
                _number(anchor[axis], f"{label} {axis}", -100, 100)
            _number(anchor["sigma"], f"{label} sigma", 0.000001, 1000)
            if type(anchor["enabled"]) is not bool:
                _fail(f"{label} enabled는 참/거짓이어야 합니다.")
    if type(project["active"]) is not int or project["active"] not in (0, 1):
        _fail("active는 0 또는 1이어야 합니다.")
    _number(project["tag_z"], "tag_z", -100, 100)
    _number(project["radius"], "radius", 0.1, 100, False)
    _number(project["step"], "step", 0.0001, 100, False)
    _number(project["sigma"], "sigma", 0.000001, 1000)
    if project["noise"] not in ("fixed", "per_anchor", "rate"):
        _fail("noise는 fixed, per_anchor, rate 중 하나여야 합니다.")
    _number(project["rate"], "rate", 0.000001, 100)
    _number(project["threshold"], "threshold", 0, 10000)
    for key in ("exclude", "selected"):
        point = project[key]
        if not isinstance(point, list) or len(point) != 2:
            _fail(f"{key}는 [x, y] 형식이어야 합니다.")
        for axis, val in zip(("x", "y"), point):
            if key == "exclude":
                _number(val, f"{key}.{axis}", 0, 1000)
            else:
                _number(val, f"{key}.{axis}", -1000, 1000)


def load_project(path: str | os.PathLike[str]) -> dict:
    """UTF-8 JSON 프로젝트를 읽고 검증한다."""
    try:
        with Path(path).open("r", encoding="utf-8") as stream:
            project = json.load(stream)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"프로젝트 파일을 읽을 수 없습니다: {exc}") from exc
    validate_project(project)
    return project


def save_project(path: str | os.PathLike[str], project: dict) -> None:
    """검증된 프로젝트를 UTF-8 JSON으로 저장한다."""
    validate_project(project)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(project, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=target.parent, prefix=f".{target.name}.", suffix=".tmp", delete=False
        ) as stream:
            temp_path = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, target)
    except Exception:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass
        raise


def export_run(folder: str | os.PathLike[str], project: dict, results: list[dict], metric: str) -> Path:
    """고유 실행 폴더에 설정, 무피클 NPZ, 셀 요약 CSV 및 재현 메타데이터를 기록한다."""
    validate_project(project)
    if metric not in ("rmse", "gdop"):
        raise ValueError("metric은 rmse 또는 gdop이어야 합니다.")
    if not isinstance(results, list) or len(results) != 2:
        raise ValueError("results는 두 레이아웃 결과를 포함해야 합니다.")
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("run_%Y%m%dT%H%M%S_%fZ")
    run_dir, suffix = root / stamp, 1
    while run_dir.exists():
        run_dir, suffix = root / f"{stamp}_{suffix}", suffix + 1
    run_dir.mkdir()
    try:
        settings_path = run_dir / "settings.alproj"
        save_project(settings_path, project)
        settings_sha256 = hashlib.sha256(settings_path.read_bytes()).hexdigest()
        arrays: dict[str, np.ndarray] = {}
        prepared = []
        required = {"x", "y", "rmse", "gdop", "valid", "reason", "mask", "cov"}
        for i, result in enumerate(results):
            if not isinstance(result, dict) or not required.issubset(result):
                raise ValueError(f"레이아웃 {i} 결과 항목이 누락됐습니다.")
            item = {key: np.asarray(result[key]) for key in required}
            x, y, mask = item["x"], item["y"], item["mask"]
            if x.ndim != 1 or y.ndim != 1 or mask.shape != (len(y), len(x)) or mask.dtype.kind != "b":
                raise ValueError(f"레이아웃 {i} x, y, mask shape이 올바르지 않습니다.")
            shape = mask.shape
            if any(item[key].shape != shape for key in ("rmse", "gdop", "valid", "reason")) or item[
                "cov"
            ].shape != shape + (2, 2):
                raise ValueError(f"레이아웃 {i} 결과 배열 shape이 올바르지 않습니다.")
            if item["valid"].dtype.kind != "b" or item["reason"].dtype.kind not in "US":
                raise ValueError(f"레이아웃 {i} valid/reason 자료형이 올바르지 않습니다.")
            for key in ("x", "y", "rmse", "gdop", "cov"):
                arr = item[key]
                if arr.dtype.kind not in "fiu":
                    raise ValueError(f"레이아웃 {i} {key}에는 숫자 배열이 필요합니다.")
                if np.isinf(arr).any():
                    raise ValueError(f"레이아웃 {i} {key}에 inf 값이 있습니다.")
                if key in ("x", "y"):
                    if not np.isfinite(arr).all():
                        raise ValueError(f"레이아웃 {i} {key}에는 유한한 좌표가 필요합니다.")
                elif key in ("rmse", "gdop"):
                    if not np.isfinite(arr[item["valid"]]).all():
                        raise ValueError(f"레이아웃 {i} 유효 셀 {key}에는 유한한 값이 필요합니다.")
                elif not np.isfinite(arr[item["valid"]]).all():
                    raise ValueError(f"레이아웃 {i} 유효 셀 cov에는 유한한 값이 필요합니다.")
            prepared.append(item)
            arrays.update({f"layout_{i}_{key}": arr for key, arr in item.items()})
        np.savez_compressed(run_dir / "results.npz", **arrays)
        fields = [
            "layout_index",
            "layout_name",
            "ix",
            "iy",
            "x",
            "y",
            "rmse",
            "gdop",
            "valid",
            "reason",
            "mask",
            "cov_00",
            "cov_01",
            "cov_10",
            "cov_11",
        ]
        with (run_dir / "summary.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for i, item in enumerate(prepared):
                for iy, ix in np.argwhere(item["mask"]):
                    writer.writerow(
                        {
                            "layout_index": i,
                            "layout_name": project["layouts"][i]["name"],
                            "ix": int(ix),
                            "iy": int(iy),
                            "x": format(float(item["x"][ix]), ".17g"),
                            "y": format(float(item["y"][iy]), ".17g"),
                            "rmse": ""
                            if np.isnan(item["rmse"][iy, ix])
                            else format(float(item["rmse"][iy, ix]), ".17g"),
                            "gdop": ""
                            if np.isnan(item["gdop"][iy, ix])
                            else format(float(item["gdop"][iy, ix]), ".17g"),
                            "valid": bool(item["valid"][iy, ix]),
                            "reason": str(item["reason"][iy, ix]),
                            "mask": True,
                            **{
                                f"cov_{a}{b}": ""
                                if np.isnan(item["cov"][iy, ix, a, b])
                                else format(float(item["cov"][iy, ix, a, b]), ".17g")
                                for a in range(2)
                                for b in range(2)
                            },
                        }
                    )
        manifest = {
            "format": "AnchorLab run",
            "schema_version": project["schema_version"],
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "metric": metric,
            "metric_units": {"rmse": "m", "gdop": "1"},
            "grid_coordinates": "x and y arrays contain cell-center coordinates",
            "mask": "mask=True marks cells included in evaluation; summary.csv contains only these cells",
            "python_version": platform.python_version(),
            "numpy_version": np.__version__,
            "package_version": __version__,
            "app_version": __version__,
            "platform": platform.platform(),
            "settings_sha256": settings_sha256,
            "receiver_error_assumptions": [
                {
                    "layout_index": i,
                    "layout_name": layout["name"],
                    "active_receivers": sum(1 for anchor in layout["anchors"] if anchor["enabled"]),
                    "noise_model": project["noise"],
                    "global_sigma_m": project["sigma"],
                    "per_anchor_sigma_m": [
                        anchor["sigma"] for anchor in layout["anchors"] if anchor["enabled"]
                    ],
                    "rate_percent": project["rate"],
                }
                for i, layout in enumerate(project["layouts"])
            ],
            "verification_status": {
                "theoretical_validation": "not verified",
                "field_validation": "not verified",
            },
            "layouts": [layout["name"] for layout in project["layouts"]],
        }
        (run_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except Exception:
        shutil.rmtree(run_dir, ignore_errors=True)
        raise
    return run_dir
