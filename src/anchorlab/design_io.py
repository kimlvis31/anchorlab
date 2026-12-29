from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from .storage import save_project, validate_project


def _json(value: Any, label: str) -> None:
    try:
        json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label}은(는) 유한한 JSON 값이어야 합니다.") from exc


def load_config(path: str | os.PathLike[str]) -> dict:
    """UTF-8 design study configuration JSON을 읽는다."""
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"설정 파일을 읽을 수 없습니다: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError("설정은 JSON 객체여야 합니다.")
    _json(value, "config")
    return value


def _safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(v) for v in value]
    if isinstance(value, np.generic):
        return _safe(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _write_json(path: Path, value: dict) -> None:
    path.write_text(
        json.dumps(_safe(value), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _num(value: Any) -> str:
    if value is None:
        return ""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    return "" if not math.isfinite(f) else format(f, ".17g")


def _project_variant(project: dict, layout: dict) -> dict:
    clone = json.loads(json.dumps(project, ensure_ascii=False))
    clone["layouts"][clone["active"]] = json.loads(json.dumps(layout, ensure_ascii=False))
    validate_project(clone)
    return clone


def _display(v):
    return format(v, ".6g") if v is not None and math.isfinite(v) else "—"


def _stats_table(before: dict, after: dict) -> str:
    keys = ("cells", "valid", "mean", "p95", "max", "coverage")
    labels = {
        "cells": "셀 수",
        "valid": "유효 셀",
        "mean": "평균 RMSE (m)",
        "p95": "RMSE p95 (m)",
        "max": "최대 RMSE (m)",
        "coverage": "커버리지 (%)",
    }
    rows = ["| 지표 | 기존 | 제안 |", "|---|---:|---:|"]
    for key in keys:
        rows.append(f"| {labels[key]} | {_display(before.get(key))} | {_display(after.get(key))} |")
    return "\n".join(rows)


def export_design(
    folder: str | os.PathLike[str], project: dict, config: dict, result: dict, png: bytes
) -> Path:
    """재현 가능한 설계 비교 보고서와 원본 파일을 고유 폴더에 내보낸다."""
    validate_project(project)
    if not isinstance(config, dict):
        raise ValueError("config는 객체여야 합니다.")
    _json(config, "config")
    if not isinstance(png, bytes) or not png:
        raise ValueError("png는 비어 있지 않은 bytes여야 합니다.")
    if not isinstance(result, dict) or not {"axis", "mask", "before", "after", "evaluated"}.issubset(
        result
    ):
        raise ValueError("result 항목이 올바르지 않습니다.")
    axis = np.asarray(result["axis"])
    mask = np.asarray(result["mask"])
    if axis.ndim != 1 or mask.shape != (axis.size, axis.size) or mask.dtype.kind != "b":
        raise ValueError("axis와 mask shape이 일치하지 않습니다.")
    if not np.isfinite(axis).all():
        raise ValueError("axis에는 유한한 좌표만 허용됩니다.")
    states = {}
    for name in ("before", "after"):
        state = result[name]
        if not isinstance(state, dict) or not {
            "layout",
            "rmse",
            "stats",
            "installation",
            "install_rmse",
            "audit",
            "failures",
        }.issubset(state):
            raise ValueError(f"result.{name} 항목이 누락됐습니다.")
        rmse = np.asarray(state["rmse"])
        install = np.asarray(state["install_rmse"])
        if (
            rmse.shape != mask.shape
            or install.shape != mask.shape
            or rmse.dtype.kind not in "fiu"
            or install.dtype.kind not in "fiu"
        ):
            raise ValueError(f"result.{name} RMSE shape이 올바르지 않습니다.")
        if np.isinf(rmse).any() or np.isinf(install).any():
            raise ValueError(f"result.{name} RMSE에 inf가 있습니다.")
        if (
            not isinstance(state["stats"], dict)
            or not isinstance(state["installation"], dict)
            or not isinstance(state["audit"], dict)
            or not isinstance(state["failures"], list)
        ):
            raise ValueError(f"result.{name} 통계 항목이 올바르지 않습니다.")
        _json(state["audit"], f"{name}.audit")
        if "audit_hit" in state or "audit_code" in state:
            hit = np.asarray(state.get("audit_hit"))
            code = np.asarray(state.get("audit_code"))
            expected = (int(mask.sum()), 8)
            if hit.shape != expected or hit.dtype.kind != "b":
                raise ValueError(f"result.{name}.audit_hit shape 또는 자료형이 올바르지 않습니다.")
            if code.shape != expected or code.dtype.kind != "u" or code.dtype.itemsize != 1:
                raise ValueError(f"result.{name}.audit_code shape 또는 자료형이 올바르지 않습니다.")
            if not np.isin(code, [0, 1, 2, 3]).all():
                raise ValueError(f"result.{name}.audit_code 값이 올바르지 않습니다.")
        states[name] = state
    original_variant = _project_variant(project, project["layouts"][project["active"]])
    proposed_variant = _project_variant(project, states["after"]["layout"])
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("design_%Y%m%dT%H%M%S_%fZ")
    out = root / stamp
    suffix = 1
    while out.exists():
        out = root / f"{stamp}_{suffix}"
        suffix += 1
    out.mkdir()
    try:
        save_project(out / "original.alproj", original_variant)
        save_project(out / "proposed.alproj", proposed_variant)
        _write_json(out / "config.json", config)
        (out / "workspace.png").write_bytes(png)
        npz_arrays = {
            "axis": axis,
            "mask": mask,
            "before_predicted_rmse": np.asarray(states["before"]["rmse"]),
            "after_predicted_rmse": np.asarray(states["after"]["rmse"]),
            "before_installation_rmse": np.asarray(states["before"]["install_rmse"]),
            "after_installation_rmse": np.asarray(states["after"]["install_rmse"]),
        }
        for side in states:
            if "failure_rmse" in states[side]:
                npz_arrays[f"{side}_failure_rmse"] = states[side]["failure_rmse"]
            if "audit_hit" in states[side] and "audit_code" in states[side]:
                npz_arrays[f"{side}_audit_hit"] = np.asarray(states[side]["audit_hit"])
                npz_arrays[f"{side}_audit_code"] = np.asarray(states[side]["audit_code"])
        np.savez_compressed(out / "design.npz", **npz_arrays)
        with (out / "cells.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            fields = [
                "ix",
                "iy",
                "x_m",
                "y_m",
                "mask",
                "before_predicted_rmse_m",
                "after_predicted_rmse_m",
                "before_installation_rmse_m",
                "after_installation_rmse_m",
            ]
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for iy in range(axis.size):
                for ix in range(axis.size):
                    if not mask[iy, ix]:
                        continue
                    writer.writerow(
                        {
                            "ix": ix,
                            "iy": iy,
                            "x_m": _num(axis[ix]),
                            "y_m": _num(axis[iy]),
                            "mask": True,
                            "before_predicted_rmse_m": _num(states["before"]["rmse"][iy, ix]),
                            "after_predicted_rmse_m": _num(states["after"]["rmse"][iy, ix]),
                            "before_installation_rmse_m": _num(states["before"]["install_rmse"][iy, ix]),
                            "after_installation_rmse_m": _num(states["after"]["install_rmse"][iy, ix]),
                        }
                    )
        with (out / "failures.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            fields = ["design", "id", "cells", "valid", "mean", "p95", "max", "coverage"]
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for label, state in states.items():
                for failure in state["failures"]:
                    if not isinstance(failure, dict):
                        raise ValueError("failures 항목은 객체여야 합니다.")
                    writer.writerow(
                        {"design": label, **{key: failure.get(key, "") for key in fields[1:]}}
                    )
        audits = {name: states[name]["audit"] for name in states}
        lines = [
            "# AnchorLab 배치 설계 비교 보고서",
            "",
            f"- 생성 시각 (UTC)   {datetime.now(timezone.utc).isoformat()}",
            f"- 제약을 충족한 후보 {result['evaluated']}회 · 탐색 목표 {config.get('objective', '—')} · 목표 오차 {project['threshold']} m",
            "",
            "기존 배치와 제안 배치를 같은 평가 영역에서 비교했습니다. 모의시험 결과이며 실측 검증은 남아 있습니다.",
            "",
            "## 예측 결과",
            "",
            _stats_table(states["before"]["stats"], states["after"]["stats"]),
            "",
            "## 설치 조건 결과",
            "",
            _stats_table(states["before"]["installation"], states["after"]["installation"]),
            "",
            "## 비선형 검증 결과",
            "",
            "GN을 두 초기점에서 실행합니다. 두 해 모두 계산에 성공하고 평가 사각형 안에서 0.01 m 이내로 일치하면 채택합니다. 채택한 첫 해가 목표 이내이면 성공입니다. 모든 비율의 분모는 전체 시도 쌍입니다.",
            "",
            "| 설계 | 시도 | 성공률 (%) | 영역 밖 (%) | 실패 (%) | 불일치 (%) | 채택 (%) |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for name, audit in audits.items():
            lines.append(
                "| "
                + name
                + " | "
                + " | ".join(
                    _display(audit.get(k))
                    for k in ("attempts", "success", "outside", "failure", "disagreement", "accepted")
                )
                + " |"
            )
        for key, title in (("inside", "앵커 내부"), ("outside", "앵커 외부")):
            if all(key in s for s in states.values()):
                lines.extend(
                    ["", "## " + title, "", _stats_table(states["before"][key], states["after"][key])]
                )
        lines.extend(
            [
                "",
                "## 단일 앵커 고장",
                "",
                "| 배치 | 고장 앵커 | 유효 셀 | 평균 (m) | P95 (m) | 목표 면적 (%) |",
                "|---|---|---:|---:|---:|---:|",
            ]
        )
        for name, state in states.items():
            for f in state["failures"]:
                lines.append(
                    "| "
                    + name
                    + " | "
                    + str(f["id"])
                    + " | "
                    + " | ".join(_display(f.get(k)) for k in ["valid", "mean", "p95", "coverage"])
                    + " |"
                )
        if "audit_config" in result:
            _json(result["audit_config"], "audit_config")
            lines.extend(
                [
                    "",
                    "## GN 검증 조건",
                    "",
                    "```json",
                    json.dumps(result["audit_config"], ensure_ascii=False, indent=2, allow_nan=False),
                    "```",
                    "",
                    "채택률과 성공률이 모두 유지되거나 개선되어 적용할 수 있습니다."
                    if result.get("recommended")
                    else "채택률 또는 성공률이 하락했거나 달성이 없어 적용을 보류합니다.",
                ]
            )
        for name, state in states.items():
            if "audit_hit" in state:
                counts = np.bincount(np.asarray(state["audit_code"], dtype=int).ravel(), minlength=4)
                lines.extend(
                    [
                        "",
                        f"### {name} 판정 건수",
                        "",
                        f"채택 {counts[0]}건, 실패 {counts[1]}건, 영역 밖 {counts[2]}건, 시작점 불일치 {counts[3]}건",
                    ]
                )
        lines.extend(
            [
                "",
                "## 파일 안내",
                "",
                "`cells.csv`는 mask가 참인 격자 셀의 좌표와 기존/제안 예측 및 설치 RMSE를 담습니다. `failures.csv`는 설계별 실패 앵커와 통계를 담습니다. `design.npz`에는 격자 배열과 검증 표본의 판정 코드와 목표 달성 여부를 저장합니다.",
                "",
            ]
        )
        (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
        files = [
            "original.alproj",
            "proposed.alproj",
            "config.json",
            "workspace.png",
            "design.npz",
            "cells.csv",
            "failures.csv",
            "report.md",
        ]
        from . import __version__

        manifest = {
            "format": "AnchorLab design study",
            "schema_version": 1,
            "app_version": __version__,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "files_sha256": {name: _sha(out / name) for name in files},
            "active_layout": project["active"],
            "evaluated": result["evaluated"],
            "failure_axis": [f["id"] for f in states["before"]["failures"]],
            "audit_codes": ["accepted", "failure", "outside", "disagreement"],
            "zone_stats": {k: {s: states[s].get(k) for s in states} for k in ("inside", "outside")},
            "audit_config": result.get("audit_config"),
            "recommended": result.get("recommended"),
            "audit": audits,
            "stats": {"before": states["before"]["stats"], "after": states["after"]["stats"]},
            "installation": {
                "before": states["before"]["installation"],
                "after": states["after"]["installation"],
            },
            "cell_semantics": "axis is cell-center coordinates; mask=True cells are exported",
            "projects": {"original": "original.alproj", "proposed": "proposed.alproj"},
        }
        _write_json(out / "manifest.json", manifest)
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise
    return out
