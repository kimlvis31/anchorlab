"""V07 grid convergence and V08 fresh-process export replay verification.

Run: python -B -m tools.verification.replay convergence|replay --output DIR
"""

from __future__ import annotations
import argparse
import hashlib
import json
import os
import platform
from pathlib import Path
import subprocess
import sys
import numpy as np
from anchorlab import __version__
from anchorlab.model import example, calc_grid, stats
from anchorlab.storage import export_run, load_project


def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf-8")


def source_hashes():
    import anchorlab.engine as engine
    import anchorlab.model as model
    import anchorlab.storage as storage

    return {
        Path(m.__file__).name: hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()
        for m in (engine, model, storage)
    }


def convergence(output):
    p = example()
    steps = [0.1, 0.05, 0.025, 0.0125]
    rows = []
    for step in steps:
        p["step"] = step
        data = [calc_grid(p, i) for i in range(2)]
        if not np.array_equal(data[0]["mask"], data[1]["mask"]):
            raise AssertionError("comparison mask differs")
        for i, d in enumerate(data):
            row = stats(d, p["threshold"])
            row.update(
                step_requested_m=step,
                step_actual_m=float(d["x"][1] - d["x"][0]),
                layout_index=i,
                layout=p["layouts"][i]["name"],
                nx=len(d["x"]),
                ny=len(d["y"]),
            )
            rows.append(row)
    final = [r for r in rows if r["step_requested_m"] == steps[-1]]
    previous = [r for r in rows if r["step_requested_m"] == steps[-2]]
    deltas = [abs(a["percent"] - b["percent"]) for a, b in zip(final, previous)]

    def rank(items):
        delta = items[1]["percent"] - items[0]["percent"]
        return "tie" if abs(delta) < 1e-12 else ("B>A" if delta > 0 else "A>B")

    rankings = [rank([r for r in rows if r["step_requested_m"] == s]) for s in steps]
    stable = rankings[-1] == rankings[-2]
    passed = all(d <= 0.5 for d in deltas) and stable
    result = {
        "verification": "V07",
        "passed": passed,
        "source_sha256": source_hashes(),
        "settings": dict(example(), step=steps),
        "rows": rows,
        "last_two_change_percentage_points": deltas,
        "rankings": rankings,
        "final_rank_stable": stable,
        "criterion": "last two levels <= 0.5 percentage points and stable rank",
        "denominator": "all included mask cells; invalid cells retained as non-hits",
        "scope": "fixed A/B example, radius 3 m, RMSE threshold 0.1 m; no universal ranking claim",
    }
    save(output / "grid-convergence.json", result)
    print("V07 passed=", passed, "last_changes_pp=", deltas, "rankings=", rankings, flush=True)
    return passed


def check_manifest(manifest, settings):
    if manifest.get("format") != "AnchorLab run":
        raise ValueError("format mismatch")
    if manifest.get("settings_sha256") != hashlib.sha256(settings).hexdigest():
        raise ValueError("input hash mismatch")
    if manifest.get("package_version") != __version__ or manifest.get("app_version") != __version__:
        raise ValueError("app version mismatch")
    if manifest.get("schema_version") != 1:
        raise ValueError("schema version mismatch")
    if manifest.get("numpy_version") != np.__version__:
        raise ValueError("numpy version mismatch")
    if manifest.get("python_version") != platform.python_version():
        raise ValueError("python version mismatch")


def compare_arrays(saved, recomputed):
    reports = []
    for i, current in enumerate(recomputed):
        details = {}
        for key in ("x", "y", "rmse", "gdop", "valid", "reason", "mask", "cov"):
            old = saved[f"layout_{i}_{key}"]
            new = np.asarray(current[key])
            if old.shape != new.shape or old.dtype != new.dtype:
                raise AssertionError(f"layout {i} {key}: shape/dtype mismatch")
            if old.dtype.kind in "f":
                np.testing.assert_array_equal(
                    np.isnan(old), np.isnan(new), err_msg=f"{i} {key}: NaN mask"
                )
                np.testing.assert_array_equal(
                    np.isinf(old), np.isinf(new), err_msg=f"{i} {key}: inf mask"
                )
                tolerance = 1e-10 if key == "gdop" else (1e-15 if key == "cov" else 1e-12)
                np.testing.assert_allclose(
                    old, new, rtol=1e-9, atol=tolerance, equal_nan=True, err_msg=f"{i} {key}"
                )
                finite = np.isfinite(old) & np.isfinite(new)
                maximum = float(np.max(np.abs(old[finite] - new[finite]))) if np.any(finite) else 0.0
                details[key] = {
                    "shape": list(old.shape),
                    "nan_count": int(np.isnan(old).sum()),
                    "max_absolute_difference": maximum,
                }
            else:
                np.testing.assert_array_equal(old, new, err_msg=f"{i} {key}")
                details[key] = {"shape": list(old.shape), "exact_match": True}
        reports.append(
            {
                "layout_index": i,
                "arrays": details,
                "invalid_count": int((~current["valid"]).sum()),
                "excluded_count": int((~current["mask"]).sum()),
            }
        )
    return reports


def child(run, output):
    settings = (run / "settings.alproj").read_bytes()
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    check_manifest(manifest, settings)
    p = load_project(run / "settings.alproj")
    with np.load(run / "results.npz", allow_pickle=False) as f:
        expected = {key: f[key] for key in f.files}
    recomputed = [calc_grid(p, i) for i in range(2)]
    arrays = compare_arrays(expected, recomputed)
    negative = {}
    for label, key, val in [
        ("input_hash", "settings_sha256", "0" * 64),
        ("package_version", "package_version", "incompatible"),
        ("schema_version", "schema_version", 999),
    ]:
        bad = dict(manifest)
        bad[key] = val
        try:
            check_manifest(bad, settings)
        except ValueError:
            negative[label] = True
        else:
            raise AssertionError("negative metadata accepted: " + label)
    altered = {k: v.copy() for k, v in expected.items()}
    altered["layout_0_mask"].flat[0] = not altered["layout_0_mask"].flat[0]
    try:
        compare_arrays(altered, recomputed)
    except AssertionError:
        negative["mask_mismatch"] = True
    else:
        raise AssertionError("altered mask accepted")
    altered = {k: v.copy() for k, v in expected.items()}
    altered["layout_0_rmse"].flat[0] = np.nan if np.isfinite(altered["layout_0_rmse"].flat[0]) else 0.0
    try:
        compare_arrays(altered, recomputed)
    except AssertionError:
        negative["nan_mask_mismatch"] = True
    else:
        raise AssertionError("altered NaN mask accepted")
    altered = {k: v.copy() for k, v in expected.items()}
    finite = np.flatnonzero(np.isfinite(altered["layout_0_gdop"]))
    altered["layout_0_gdop"].flat[finite[0]] += 1
    try:
        compare_arrays(altered, recomputed)
    except AssertionError:
        negative["numeric_mismatch"] = True
    else:
        raise AssertionError("altered numeric value accepted")
    result = {
        "passed": True,
        "pid": os.getpid(),
        "settings_sha256": hashlib.sha256(settings).hexdigest(),
        "input_hash_verified": True,
        "versions_verified": True,
        "allow_pickle": False,
        "arrays": arrays,
        "negative_rejection_checks": negative,
        "source_sha256": source_hashes(),
    }
    save(output, result)
    print("V08 child passed:", run.name, flush=True)


def replay(output):
    output.mkdir(parents=True, exist_ok=True)
    cases = []
    for name in ("default", "nan_and_exclusion"):
        p = example()
        if name == "nan_and_exclusion":
            # B anchors lie exactly on these cell centres, exercising real NaNs.
            p["step"] = 0.5
            p["exclude"] = [0.75, 0.75]
        run = export_run(output / "replay-exports", p, [calc_grid(p, i) for i in range(2)], "rmse")
        report = run / "replay-check.json"
        cmd = [
            sys.executable,
            "-B",
            str(Path(__file__).resolve()),
            "child",
            "--run",
            str(run.resolve()),
            "--output",
            str(report.resolve()),
        ]
        subprocess.run(cmd, check=True)
        child_result = json.loads(report.read_text())
        if child_result["pid"] == os.getpid():
            raise AssertionError("replay did not use fresh process")
        cases.append(
            {"case": name, "run": str(run.resolve()), "report": str(report.resolve()), **child_result}
        )
    nan_case = cases[-1]
    if not any(
        r["invalid_count"] > 0 and r["arrays"]["rmse"]["nan_count"] > 0 for r in nan_case["arrays"]
    ):
        raise AssertionError("fixture did not exercise invalid NaN cells")
    if not all(r["excluded_count"] > 0 for r in nan_case["arrays"]):
        raise AssertionError("fixture did not exercise excluded cells")
    result = {
        "verification": "V08",
        "passed": True,
        "parent_pid": os.getpid(),
        "fresh_process_verified": True,
        "cases": cases,
        "scope": "same installed Python/NumPy/app versions; incompatible versions rejected; field validation not asserted",
    }
    save(output / "replay-verification.json", result)
    print("V08 passed: default and genuine NaN/exclusion fixtures, fresh child processes", flush=True)
    return True


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["convergence", "replay", "child"])
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--run", type=Path)
    args = p.parse_args()
    if args.mode == "convergence":
        return 0 if convergence(args.output) else 1
    if args.mode == "replay":
        return 0 if replay(args.output) else 1
    if args.run is None:
        p.error("child requires --run")
    child(args.run, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
