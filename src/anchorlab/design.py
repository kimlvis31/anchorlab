"""Deterministic constrained XY design and local WLS robustness diagnostics.

Installation errors are independent XYZ Gaussian draws per installation, shared
across all grid points. True ranges use perturbed anchors, while the estimator
uses nominal anchors. Bias is projected with (H' R^-1 H)^-1 H' R^-1 and the
full shared-reference TDoA covariance. This is a local linear diagnostic, not a
nonlinear/global uniqueness guarantee. Layout search changes XY only.
"""

from copy import deepcopy
import numpy as np
from .engine import predict
from .model import parameters, hull


def default_config(project):
    r = float(project["radius"])
    square = [[-r, -r], [r, -r], [r, r], [-r, r]]
    return dict(
        n=25,
        seed=0,
        budget=60,
        objective="mean",
        evaluation=deepcopy(square),
        installation=deepcopy(square),
        forbidden=[],
        spacing=0.05,
        fixed=[],
        xy_sigma=0.005,
        z_sigma=0.005,
        draws=12,
    )


def _cross(a, b, c):
    u, v = b - a, c - a
    return float(u[0] * v[1] - u[1] * v[0])


def _on(a, b, p):
    return (
        abs(_cross(a, b, p)) <= 1e-10
        and np.all(p >= np.minimum(a, b) - 1e-10)
        and np.all(p <= np.maximum(a, b) + 1e-10)
    )


def _intersects(a, b, c, d):
    u, v, w, z = _cross(a, b, c), _cross(a, b, d), _cross(c, d, a), _cross(c, d, b)
    return (u * v < 0 and w * z < 0) or any((_on(a, b, c), _on(a, b, d), _on(c, d, a), _on(c, d, b)))


def polygon(value):
    """Validate a finite simple polygon; repeated closing vertex is accepted."""
    p = np.asarray(value, float)
    if p.ndim != 2 or p.shape[1] != 2 or not np.isfinite(p).all():
        raise ValueError("polygon must contain finite XY vertices")
    if len(p) > 1 and np.array_equal(p[0], p[-1]):
        p = p[:-1]
    if len(p) < 3 or len(np.unique(p, axis=0)) != len(p):
        raise ValueError("polygon needs distinct vertices")
    n = len(p)
    for i in range(n):
        a, b, c = p[i - 1], p[i], p[(i + 1) % n]
        if abs(_cross(a, b, c)) <= 1e-10 and np.dot(a - b, c - b) > 0:
            raise ValueError("polygon edges overlap")
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            if _intersects(p[i], p[(i + 1) % n], p[j], p[(j + 1) % n]):
                raise ValueError("polygon crosses itself")
    if abs(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - p[:, 1] * np.roll(p[:, 0], -1))) < 1e-12:
        raise ValueError("polygon has zero area")
    return p


def contains(poly, points):
    """Even/odd containment for concave polygons, including their boundary."""
    q = np.asarray(points, float)
    shape = q.shape[:-1]
    q = q.reshape(-1, 2)
    x, y = q.T
    hit = np.zeros(len(q), bool)
    boundary = hit.copy()
    for a, b in zip(poly, np.roll(poly, -1, axis=0)):
        cross = (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0])
        boundary |= (
            (abs(cross) <= 1e-10)
            & (x >= min(a[0], b[0]) - 1e-10)
            & (x <= max(a[0], b[0]) + 1e-10)
            & (y >= min(a[1], b[1]) - 1e-10)
            & (y <= max(a[1], b[1]) + 1e-10)
        )
        if b[1] != a[1]:
            hit ^= ((a[1] > y) != (b[1] > y)) & (x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0])
    return (hit | boundary).reshape(shape)


def _stats(values, mask, threshold):
    good = mask & np.isfinite(values)
    v = values[good]
    count = int(mask.sum())
    return dict(
        cells=count,
        valid=int(good.sum()),
        mean=float(v.mean()) if len(v) else float("nan"),
        p95=float(np.percentile(v, 95)) if len(v) else float("nan"),
        max=float(v.max()) if len(v) else float("nan"),
        coverage=100 * int((good & (values <= threshold)).sum()) / count if count else float("nan"),
    )


def optimize(project, cfg, *, cancelled=lambda: False, progress=lambda pct: None):
    """Search one active layout; raise ValueError if no feasible candidate exists.

    Every candidate uses the identical cell-centre evaluation mask. Invalid
    prediction cells receive a large objective penalty. Robust objective is the
    worst mean after any single active-anchor failure. Coverage is percent of
    ALL evaluation cells meeting the project's RMSE threshold. Cancellation
    raises InterruptedError and never modifies the supplied project.
    """
    cfg = {**default_config(project), **cfg}
    base = deepcopy(project["layouts"][project["active"]])
    ev = polygon(cfg["evaluation"])
    ins = polygon(cfg["installation"])
    forbidden = [polygon(p) for p in cfg["forbidden"]]
    n = int(cfg["n"])
    budget = int(cfg["budget"])
    draws = int(cfg["draws"])
    spacing = float(cfg["spacing"])
    if n < 2 or n > 200 or budget < 1 or draws < 1 or spacing < 0 or not np.isfinite(spacing):
        raise ValueError("invalid design limits")
    if any(not np.isfinite(float(cfg[k])) or float(cfg[k]) < 0 for k in ("xy_sigma", "z_sigma")):
        raise ValueError("invalid installation sigma")
    objective = cfg["objective"]
    if objective not in ("mean", "max", "p95", "coverage", "robust"):
        raise ValueError("unknown objective")
    active = [i for i, a in enumerate(base["anchors"]) if a["enabled"]]
    ids = [base["anchors"][i]["id"] for i in active]
    if len(active) < 3 or len(set(ids)) != len(ids):
        raise ValueError("need at least three uniquely identified active anchors")
    if not set(cfg["fixed"]).issubset(ids):
        raise ValueError("fixed ID is not active")
    if objective == "robust" and len(active) < 4:
        raise ValueError("단일 앵커 고장 강건성 평가에는 활성 앵커가 4개 이상 필요합니다.")
    movable = [j for j, i in enumerate(active) if base["anchors"][i]["id"] not in cfg["fixed"]]
    a, kw = parameters(project, project["active"])
    axis = (np.arange(n) + 0.5) * 2 * project["radius"] / n - project["radius"]
    pts = np.stack(np.meshgrid(axis, axis), axis=-1)
    mask = contains(ev, pts)
    w, h = project["exclude"]
    mask &= ~((abs(pts[..., 0]) < w / 2) & (abs(pts[..., 1]) < h / 2))
    if not mask.any():
        raise ValueError("evaluation mask has no cells")
    threshold = float(project["threshold"])
    rng = np.random.default_rng(int(cfg["seed"]))
    errors = np.random.default_rng(int(cfg["seed"]) + 193).normal(size=(draws, len(a), 3)) * [
        cfg["xy_sigma"],
        cfg["xy_sigma"],
        cfg["z_sigma"],
    ]

    def feasible(x):
        if np.any(np.abs(x) > 100):
            return False
        if not contains(ins, x[:, :2]).all() or any(contains(p, x[:, :2]).any() for p in forbidden):
            return False
        d = np.linalg.norm(x[:, None, :2] - x[None, :, :2], axis=-1)
        np.fill_diagonal(d, np.inf)
        return bool(np.all(d >= spacing - 1e-10))

    def field(x):
        return predict(x, pts, **kw)["rmse"]

    def metric(v):
        s = _stats(v, mask, threshold)
        invalid = s["cells"] - s["valid"]
        raw = (
            -s["coverage"] / 100
            if objective == "coverage"
            else s["mean" if objective == "robust" else objective]
        )
        return (float(raw) if np.isfinite(raw) else 1e12) + invalid / max(1, s["cells"]) * 1e9

    def failures(x):
        out = []
        for j in range(len(x)):
            k = dict(kw)
            if np.ndim(k["sigma"]):
                k["sigma"] = np.delete(k["sigma"], j)
            v = predict(np.delete(x, j, axis=0), pts, **k)["rmse"]
            out.append((ids[j], v))
        return out

    def score(x, v):
        if objective != "robust":
            return metric(v)
        return max(metric(f) for _, f in failures(x))

    evaluated = 0
    best = None
    bestscore = np.inf
    lo, hi = ins.min(axis=0), ins.max(axis=0)
    span = hi - lo
    edges = np.roll(ins, -1, axis=0) - ins
    lengths = np.linalg.norm(edges, axis=1)
    cumulative = np.r_[0, np.cumsum(lengths)]
    pool = []
    for j in range(max(32, len(a) * 8)):
        t = j * cumulative[-1] / max(32, len(a) * 8)
        e = min(np.searchsorted(cumulative, t, side="right") - 1, len(ins) - 1)
        pool.append(ins[e] + edges[e] * (t - cumulative[e]) / lengths[e])
    pool = np.asarray(pool)
    baseline = field(a)
    for iteration in range(budget):
        if cancelled():
            raise InterruptedError("design cancelled")
        x = a.copy()
        if iteration == 0:
            pass
        elif iteration == 1:
            for k, j in enumerate(movable):
                x[j, :2] = pool[int(k * len(pool) / max(1, len(movable)))]
        elif best is not None and iteration % 3:
            x = best.copy()
            scale = 0.25 * (1 - iteration / budget) + 0.015
            for j in movable:
                x[j, :2] += rng.normal(size=2) * span * scale
        else:
            for j in movable:
                x[j, :2] = pool[rng.integers(len(pool))] if iteration % 2 else rng.uniform(lo, hi)
        if feasible(x):
            v = baseline if iteration == 0 else field(x)
            s = score(x, v)
            evaluated += 1
            if best is None or s < bestscore:
                best, bestscore = x.copy(), s
        progress(int((iteration + 1) * 100 / budget))
    if best is None:
        raise ValueError("no feasible layout found within search budget")

    def installation(x, nominal):
        q = pts.reshape(-1, 2)
        d = np.concatenate(
            (
                q[:, None, :] - x[None, :, :2],
                np.broadcast_to(project["tag_z"] - x[:, 2], (len(q), len(x)))[..., None],
            ),
            axis=2,
        )
        ranges = np.linalg.norm(d, axis=2)
        sums = np.zeros(len(q))
        valid = np.isfinite(nominal.reshape(-1))
        covariance = predict(x, q, **kw)["cov"]
        for k in np.flatnonzero(valid):
            if cancelled():
                raise InterruptedError("design cancelled")
            u = d[k, :, :2] / ranges[k, :, None]
            H = u[1:] - u[0]
            sig = np.asarray(kw["sigma"]) if kw["rate"] is None else kw["rate"] * ranges[k]
            sig = np.broadcast_to(sig, (len(x),))
            R = np.diag(sig[1:] ** 2) + sig[0] ** 2 * np.ones((len(x) - 1, len(x) - 1))
            C = covariance[k]
            G = C @ H.T @ np.linalg.inv(R)
            true = np.linalg.norm(d[k][None, :, :] - errors, axis=2)
            delta = true - ranges[k]
            bias = (delta[:, 1:] - delta[:, 0, None]) @ G.T
            sums[k] = np.mean(np.sum(bias * bias, axis=1))
        out = np.sqrt(nominal.reshape(-1) ** 2 + sums).reshape(n, n)
        return out

    def report(x, v):
        if cancelled():
            raise InterruptedError("design cancelled")
        v = np.where(mask, v, np.nan)
        layout = deepcopy(base)
        for j, i in enumerate(active):
            layout["anchors"][i].update(x=float(x[j, 0]), y=float(x[j, 1]))
        hp = hull(layout["anchors"])
        inner = contains(np.asarray(hp), pts) if len(hp) >= 3 else np.zeros(mask.shape, bool)
        cases = failures(x)
        fs = [dict(id=id, **_stats(f, mask, threshold)) for id, f in cases]
        iv = np.where(mask, installation(x, v), np.nan)
        return dict(
            layout=layout,
            rmse=v,
            stats=_stats(v, mask, threshold),
            inside=_stats(v, mask & inner, threshold),
            outside=_stats(v, mask & ~inner, threshold),
            failures=fs,
            failure_rmse=np.stack([np.where(mask, f, np.nan) for _, f in cases]),
            installation=_stats(iv, mask, threshold),
            install_rmse=iv,
            feasible=feasible(x),
            score=score(x, v),
        )

    return dict(
        axis=axis,
        mask=mask,
        before=report(a, baseline),
        after=report(best, field(best)),
        evaluated=evaluated,
    )
