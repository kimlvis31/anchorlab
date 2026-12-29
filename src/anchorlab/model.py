"""Application-side numerical contract. Values are in metres and indexed [y, x]."""

from __future__ import annotations

import math
import numpy as np
from .engine import predict


def example():
    def layout(name, b):
        return dict(
            name=name,
            anchors=[
                dict(id=f"{name}{i}", x=x, y=y, z=0.0, enabled=True, sigma=0.001)
                for i, (x, y) in enumerate([(-0.25, -b), (0.25, -b), (0.25, b), (-0.25, b)], 1)
            ],
        )

    return dict(
        schema_version=1,
        layouts=[layout("A", 0.225), layout("B", 0.25)],
        active=0,
        tag_z=0.0,
        radius=3.0,
        step=0.05,
        sigma=0.001,
        noise="fixed",
        rate=0.1,
        threshold=0.1,
        exclude=[0.0, 0.0],
        selected=[1.0, 0.0],
    )


def parameters(project, index):
    active = [a for a in project["layouts"][index]["anchors"] if a["enabled"]]
    if len(active) < 3:
        raise ValueError("활성 앵커가 3개 이상 필요합니다.")
    xyz = np.array([[a["x"], a["y"], a["z"]] for a in active], dtype=float)
    sigma = [a["sigma"] for a in active] if project["noise"] == "per_anchor" else project["sigma"]
    rate = project["rate"] / 100 if project["noise"] == "rate" else None
    return xyz, dict(tag_z=project["tag_z"], sigma=sigma, rate=rate)


def direct(project, index):
    xyz, kw = parameters(project, index)
    return predict(xyz, np.asarray(project["selected"], float), **kw)


def calc_grid(project, index, cancelled=lambda: False):
    r = project["radius"]
    n = math.ceil(2 * r / project["step"] - 1e-9)
    if n < 2 or n > 800:
        raise ValueError("한 축에 2~800개 셀이 필요합니다. 범위 또는 격자 간격을 조정하세요.")
    axis = (np.arange(n) + 0.5) * (2 * r / n) - r
    xyz, kw = parameters(project, index)
    result = {"x": axis, "y": axis.copy()}
    rows = {}
    chunk = max(1, 8192 // n)
    for j in range(0, n, chunk):
        if cancelled():
            return None
        pts = np.stack(np.meshgrid(axis, axis[j : j + chunk]), axis=-1)
        data = predict(xyz, pts, **kw)
        for k in ("gdop", "rmse", "cov", "valid", "reason", "condition"):
            rows.setdefault(k, []).append(data[k])
    result.update({k: np.concatenate(a, axis=0) for k, a in rows.items()})
    w, h = project["exclude"]
    result["mask"] = ~((abs(axis[None, :]) < w / 2) & (abs(axis[:, None]) < h / 2))
    for a in result.values():
        a.setflags(write=False)
    return result


def stats(data, threshold, common=None):
    mask = data["mask"]
    valid = mask & data["valid"]
    values = data["rmse"][valid if common is None else valid & common]
    n = int(mask.sum())
    hits = int((valid & (data["rmse"] <= threshold)).sum())
    return dict(
        total=n,
        valid=int(valid.sum()),
        excluded=int((~mask).sum()),
        invalid=int((mask & ~valid).sum()),
        hits=hits,
        percent=100 * hits / n if n else None,
        mean=float(values.mean()) if values.size else None,
        p95=float(np.percentile(values, 95)) if values.size else None,
        maximum=float(values.max()) if values.size else None,
        warnings=int(((data["condition"] >= 1e6) & valid).sum()),
    )


def ellipse(cov, xy):
    eig, vec = np.linalg.eigh(cov)
    radii = np.sqrt(np.maximum(eig, 0.0) * 5.991464547)
    angle = math.atan2(vec[1, 1], vec[0, 1])
    distance = math.hypot(*xy)
    radial = tangent = None
    if distance > 0:
        u = np.asarray(xy) / distance
        v = np.array([-u[1], u[0]])
        radial = math.sqrt(max(0.0, u @ cov @ u))
        tangent = math.sqrt(max(0.0, v @ cov @ v))
    return float(radii[1]), float(radii[0]), angle, radial, tangent


def scale_bounds(arrays, log):
    lo, hi = np.inf, -np.inf
    for a in arrays:
        ok = np.isfinite(a) & ((a > 0) if log else True)
        if ok.any():
            lo = min(lo, float(a[ok].min()))
            hi = max(hi, float(a[ok].max()))
    if not np.isfinite(lo):
        return 0.001, 1.0
    if hi <= lo:
        hi = lo + max(1e-9, abs(lo) * 0.001)
    return lo, hi


def hull(anchors):
    """Convex polygon in XY. Collinear layouts have no area."""
    pts = sorted({(a["x"], a["y"]) for a in anchors if a["enabled"]})

    def chain(points):
        out = []
        for x, y in points:
            while len(out) > 1:
                u, v = out[-2]
                w, z = out[-1]
                if (w - u) * (y - v) - (z - v) * (x - u) > 0:
                    break
                out.pop()
            out.append((x, y))
        return out[:-1]

    return chain(pts) + chain(reversed(pts))


def inside(poly, x, y):
    if len(poly) < 3:
        return None
    result = True
    for (a, b), (u, v) in zip(poly, poly[1:] + poly[:1]):
        result = result & ((u - a) * (y - b) - (v - b) * (x - a) >= -1e-12)
    return result


def zone_stats(data, anchors):
    inner = inside(hull(anchors), data["x"][None, :], data["y"][:, None])
    if inner is None:
        return {}
    out = {}
    for name, mask in [("inside", inner), ("outside", ~inner)]:
        valid = mask & data["mask"] & data["valid"]
        out[name] = dict(
            n=int(valid.sum()), mean_m=float(data["rmse"][valid].mean()) if valid.any() else None
        )
    return out


def warning(project, index):
    """Only match the exact geometry, noise and points in the beta 1 nonlinear run."""
    reference = example()
    active = [(a["x"], a["y"], a["z"]) for a in project["layouts"][index]["anchors"] if a["enabled"]]
    if (
        project["noise"] != "fixed"
        or project["tag_z"] != 0
        or active != [(a["x"], a["y"], a["z"]) for a in reference["layouts"][0]["anchors"]]
    ):
        return False
    tested = {0.001: [(0.0, 0.0), (3.0, 0.0)], 0.005: [(0.0, 0.0), (0.25, 0.0), (1.0, 0.0), (3.0, 0.0)]}
    return tuple(project["selected"]) in tested.get(project["sigma"], [])
