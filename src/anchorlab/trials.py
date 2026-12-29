"""Paired TDoA Monte Carlo. No true positions are passed to the solvers."""

from __future__ import annotations

import warnings
from copy import deepcopy

import numpy as np

from .engine import predict
from .model import parameters
from .solvers import solve
from .storage import validate_project

METHODS = ("wls", "gn", "lm")
METRICS = (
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
LIMIT = 120000


def default_options(project):
    r = project["radius"]
    offset = round(min(0.8, r * 0.8), 5)
    return dict(
        n=21,
        trials=32,
        seed=20261229,
        max_iter=40,
        index=project["active"],
        starts=[[0.0, 0.0], [offset, offset]],
        separation_m=0.01,
    )


def prepare(project, options):
    validate_project(project)
    for key, low, high in (
        ("index", 0, 1),
        ("n", 3, 81),
        ("trials", 2, 2000),
        ("seed", 0, 2147483647),
        ("max_iter", 2, 200),
    ):
        val = options[key]
        if type(val) is not int or not low <= val <= high:
            raise ValueError(f"{key} 허용 범위는 {low}~{high}입니다.")
    n = options["n"]
    if n * n * options["trials"] > LIMIT:
        raise ValueError(f"격자 수 × 반복 수를 {LIMIT:,} 이하로 줄여 주세요.")
    if not 0 < options["separation_m"] <= 1e3:
        raise ValueError("두 해의 분리 기준은 0~1000 m 사이여야 합니다.")
    starts = np.asarray(options["starts"], float)
    if starts.shape != (2, 2) or not np.isfinite(starts).all() or np.any(abs(starts) > 1e3):
        raise ValueError("초기 위치 두 개를 ±1000 m 이내로 지정하세요.")
    if np.array_equal(starts[0], starts[1]):
        raise ValueError("초기 위치 1과 2를 서로 다르게 지정하세요.")
    xyz, kw = parameters(project, options["index"])
    for j, start in enumerate(starts):
        if np.any(np.all(xyz == np.r_[start, kw["tag_z"]], axis=1)):
            raise ValueError(f"초기 위치 {j + 1}이 앵커와 일치합니다. 좌표를 변경하세요.")
    # Center-sampled regular grid. Explicit symmetry keeps the origin exact for odd n.
    axis = (2 * np.arange(n) + 1 - n) * (project["radius"] / n)
    pts = np.stack(np.meshgrid(axis, axis), axis=-1)
    theory = predict(xyz, pts, **kw)
    w, h = project["exclude"]
    area = ~((np.abs(pts[..., 0]) < w / 2) & (np.abs(pts[..., 1]) < h / 2))
    mask = area & theory["valid"]
    if not mask.any():
        raise ValueError("시험할 유효 셀이 없습니다. 제외 영역과 앵커 배치를 확인하세요.")
    return xyz, kw, starts, axis, pts, theory, area, mask


def summarize(raw, points, mask, theory, threshold, separation_m):
    """All rates are percentages. Accuracy is conditional on solver status ok."""
    xy = raw["xy"]
    ok = raw["status"] == "ok"
    if not np.isfinite(xy[ok]).all():
        raise ValueError("유효 추정 좌표에 비유한 값이 있습니다.")
    err = np.where(ok[..., None], xy - points[None, None, :, :, None, :], np.nan)
    dist = np.hypot(err[..., 0], err[..., 1])
    joint = ok[:, 0] & ok[:, 1]
    delta = err[:, 0] - err[:, 1]
    different = joint & (np.hypot(delta[..., 0], delta[..., 1]) > separation_m)
    count = ok.sum(-1)
    paired = joint.sum(-1)
    with np.errstate(invalid="ignore", divide="ignore"), warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All-NaN slice encountered", category=RuntimeWarning)
        sq = np.nansum(dist * dist, axis=-1)
        rmse = np.sqrt(sq / count)
        mu = np.nansum(err, axis=-2) / count[..., None]
        bias = np.hypot(mu[..., 0], mu[..., 1])
        p95 = np.nanpercentile(dist, 95, axis=-1)
        split = different.sum(-1) * 100.0 / paired
        metrics = dict(
            rmse=rmse,
            bias=bias,
            p95=p95,
            ratio=rmse / theory[None, None],
            failure=(~ok).mean(-1) * 100.0,
            success=(ok & (dist <= threshold)).mean(-1) * 100.0,
            iterations=raw["iterations"].mean(-1),
            ok_count=count,
            joint_count=np.broadcast_to(paired[:, None], count.shape),
            separation=np.broadcast_to(split[:, None], count.shape),
        )
    return {key: np.where(mask[None, None], value, np.nan) for key, value in metrics.items()}


def simulate(project, options=None, *, cancelled=lambda: False, progress=lambda percent: None):
    """Generate one observation bank, then solve it from both fixed starts for all methods."""
    opts = deepcopy(default_options(project) if options is None else options)
    if cancelled():
        raise InterruptedError()
    xyz, kw, starts, axis, points, pred, area, mask = prepare(project, opts)
    n, trials = opts["n"], opts["trials"]
    rows, cols = np.nonzero(mask)
    total = len(rows)
    distances = np.linalg.norm(
        np.concatenate((points[mask], np.full((total, 1), kw["tag_z"])), axis=1)[:, None] - xyz[None],
        axis=-1,
    )
    sig = (
        kw["rate"] * distances
        if kw["rate"] is not None
        else np.broadcast_to(kw["sigma"], distances.shape)
    )
    obs = np.full((n, n, trials, len(xyz) - 1), np.nan)
    shape = (len(METHODS), 2, n, n, trials)
    raw = dict(
        observations=obs,
        xy=np.full((*shape, 2), np.nan),
        status=np.full(shape, "skipped", dtype="<U24"),
        iterations=np.zeros(shape, dtype=np.int16),
    )
    for k, (j, i) in enumerate(zip(rows, cols)):
        if cancelled():
            raise InterruptedError()
        rng = np.random.Generator(
            np.random.PCG64(np.random.SeedSequence([opts["seed"], int(j), int(i)]))
        )
        d = distances[k] + rng.standard_normal((trials, len(xyz))) * sig[k]
        obs[j, i] = d[:, 1:] - d[:, 0:1]
    progress(4)
    # Vectorize by a complete block of cells. A trial is never re-seeded on a method change.
    cells = max(1, 4096 // trials)
    for k in range(0, total, cells):
        end = min(k + cells, total)
        j, i = rows[k:end], cols[k:end]
        block = obs[j, i].reshape(-1, len(xyz) - 1)
        scales = np.repeat(sig[k:end], trials, axis=0)
        for a, method in enumerate(METHODS):
            for b, initial in enumerate(starts):
                if cancelled():
                    raise InterruptedError()
                x, status, it = solve(
                    xyz,
                    kw["tag_z"],
                    block,
                    scales,
                    np.broadcast_to(initial, (len(block), 2)),
                    method,
                    max_iter=opts["max_iter"],
                    cancelled=cancelled,
                )
                raw["xy"][a, b, j, i] = x.reshape(-1, trials, 2)
                raw["status"][a, b, j, i] = status.reshape(-1, trials)
                raw["iterations"][a, b, j, i] = it.reshape(-1, trials)
                progress(int(4 + 90 * (k + (end - k) * (2 * a + b + 1) / 6) / total))
    if cancelled():
        raise InterruptedError()
    theory = np.where(mask, pred["rmse"], np.nan)
    metrics = summarize(raw, points, mask, theory, project["threshold"], opts["separation_m"])
    config = {
        **opts,
        "radius_m": project["radius"],
        "threshold_m": project["threshold"],
        "tag_z_m": project["tag_z"],
        "noise": project["noise"],
        "reference": 0,
        "rng": "PCG64 SeedSequence([seed, iy, ix]); normal anchor errors shared across methods and starts",
        "weighting": "full covariance of differences, sigma frozen at simulation point",
        "eligible": total,
        "excluded": int((~area).sum()),
        "invalid": int((area & ~pred["valid"]).sum()),
        "observations": total * trials,
        "attempts": total * trials * 6,
    }
    if cancelled():
        raise InterruptedError()
    progress(100)
    return dict(
        config=config,
        methods=list(METHODS),
        starts=starts.tolist(),
        axis=axis,
        mask=mask,
        theory=theory,
        metrics=metrics,
        raw=raw,
    )


def aggregate(result):
    """Pooled empirical RMSE (ok cases), not a mean of cell RMSEs."""
    metrics = result["metrics"]
    rows = []
    for a, method in enumerate(result["methods"]):
        for b in (0, 1):

            def values(key):
                return metrics[key][a, b][result["mask"]]

            n = int(values("ok_count").sum())
            pairs = int(values("joint_count").sum())
            rows.append(
                dict(
                    method=method,
                    start=b,
                    ok=n,
                    rmse=float(np.sqrt(np.nansum(values("rmse") ** 2 * values("ok_count")) / n))
                    if n
                    else None,
                    failure=float(values("failure").mean()),
                    success=float(values("success").mean()),
                    separation=float(np.nansum(values("separation") * values("joint_count")) / pairs)
                    if pairs
                    else None,
                )
            )
    return rows
