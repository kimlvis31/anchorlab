"""Shared fixed, reproducible simulation protocol and evidence helpers."""

from __future__ import annotations
import argparse
import hashlib
import json
import platform
from pathlib import Path
import numpy as np
import scipy

DEFAULT = {
    "schema_version": 1,
    "anchors": [[-0.25, -0.225, 0], [0.25, -0.225, 0], [0.25, 0.225, 0], [-0.25, 0.225, 0]],
    "points": [[0, 0], [0.25, 0], [0.5, 0], [0.8, 0.6], [1, 0], [3, 0]],
    "tag_z": 0.0,
    "reference": 0,
    "linear": {"sigma": 0.001, "seeds": list(range(20261229, 20261234)), "trials_per_seed": 10000},
    "nonlinear": {
        "sigmas": [0.0001, 0.001, 0.005],
        "seed": 20261229,
        "trials": 2000,
        "starts": [[0, 0], [0.8, 0.8]],
        "max_nfev": 200,
        "ftol": 1e-10,
        "xtol": 1e-10,
        "gtol": 1e-10,
        "solution_separation_m": 0.01,
        "jac_condition_limit": 1e10,
    },
    "rng": "PCG64; SeedSequence([base_seed,point_index,sigma_index,trial_index]); anchor order as listed",
}


def parser(description):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--plan", type=Path)
    p.add_argument("--output", type=Path, required=True)
    return p


def load_plan(path):
    plan = json.loads(path.read_text(encoding="utf-8-sig")) if path else json.loads(json.dumps(DEFAULT))
    a = np.asarray(plan["anchors"], float)
    pts = np.asarray(plan["points"], float)
    if a.ndim != 2 or a.shape[1] != 3 or len(a) < 3 or not np.all(np.isfinite(a)):
        raise ValueError("invalid plan anchors")
    if pts.ndim != 2 or pts.shape[1] != 2 or not len(pts) or not np.all(np.isfinite(pts)):
        raise ValueError("invalid plan points")
    c = plan["nonlinear"]
    if c["trials"] < 1 or plan["linear"]["trials_per_seed"] < 2 or not len(c["starts"]):
        raise ValueError("invalid trial/start count")
    if any(s <= 0 for s in c["sigmas"]) or plan["linear"]["sigma"] <= 0:
        raise ValueError("positive sigma required")
    return plan


def digest(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def save_json(path, data):
    path = Path(path)
    text = json.dumps(data, indent=2, allow_nan=False)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def manifest(output, plan, kind):
    output.mkdir(parents=True, exist_ok=True)
    files = [Path(__file__), Path(__file__).with_name(kind + "_mc.py")]
    from anchorlab import engine

    files.append(Path(engine.__file__))
    m = {
        "plan": plan,
        "plan_sha256": digest(plan),
        "kind": kind,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "source_sha256": {str(p.name): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        "scope": "simulation only; local linear prediction is not field validation",
    }
    existing = output / (kind + "-manifest.json")
    if existing.exists() and json.loads(existing.read_text()) != m:
        raise ValueError("output manifest differs; use a new output directory")
    save_json(existing, m)
    return m
