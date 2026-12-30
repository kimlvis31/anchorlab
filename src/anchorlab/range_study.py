"""Dimensionless square profiles and fixed-point absolute-range comparisons."""

import csv
import math
from pathlib import Path

import numpy as np

CORNERS = np.array([[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]])
DISTRIBUTIONS = ("gaussian", "uniform")


def _check(angle):
    if not 0 <= angle <= 45:
        raise ValueError("0° ≤ θ ≤ 45°")


def extrema(angle):
    """First stationary maximum, then minimum, as fractions of the side."""
    _check(angle)
    if angle == 45:
        return None, None
    low, high = 0.0, 1.0
    z = 4 * math.cos(math.radians(2 * angle)) ** 2
    for _ in range(60):
        v = (low + high) / 2
        if (v - 1) ** 3 * (v + 1) + z * v**3 < 0:
            low = v
        else:
            high = v
    return math.sqrt((low + high) / 4), math.sqrt(0.5)


def evaluate(u, angle):
    _check(angle)
    u = np.asarray(u, dtype=float)
    if np.any(u < 0) or not np.isfinite(u).all():
        raise ValueError("r/L")
    v = 2 * u**2
    if angle == 45:
        valid = np.abs(v - 1) > 1e-14
        return np.where(valid, (v + 1) / np.sqrt(2 * v + 1), np.nan), np.where(
            valid, 4 * u * v / (2 * v + 1) ** 1.5, np.nan
        )
    z = 4 * np.cos(np.deg2rad(2 * angle)) ** 2
    a = (v * v - 1) ** 2 + z * v * v
    b = (v - 1) ** 2 * (2 * v + 1) + z * v * v
    f = (v - 1) ** 3 * (v + 1) + z * v**3
    return np.sqrt(a / b), 4 * u * v * (v - 1) * f / (np.sqrt(a) * b**1.5)


def transition(eps):
    """Worst direction for all larger u. Valid only for u >= 2."""
    if not 0 < eps <= 1 - (1 + 1 / 16) ** -1.5:
        raise ValueError("ε out of proven range")
    return 0.5 / math.sqrt(math.expm1(-2 * math.log1p(-eps) / 3))


def profile(angle, extent):
    a, b = extrema(angle)
    knots = [math.sqrt(0.5)] if a is None else [a, b]
    u = np.unique(
        np.r_[
            np.linspace(0, extent, 1201),
            np.linspace(0, min(extent, 1), 501),
            [v for v in knots if v <= extent],
        ]
    )
    d, s = evaluate(u, angle)
    return u, d, s, a, b


def range_field(anchors, x, y, sigma, tag_z=0.0):
    """Known tag height, known clock. Equal independent range variances."""
    xyz = np.asarray(anchors, float)
    if (
        xyz.ndim != 2
        or xyz.shape[1] != 3
        or len(xyz) < 2
        or not np.isfinite(xyz).all()
        or not (np.isfinite(sigma) and sigma > 0)
    ):
        raise ValueError("invalid geometry or sigma")
    xx, yy = np.meshgrid(x, y)
    xx2, xy, yy2 = np.zeros((3, *xx.shape))
    valid = np.ones(xx.shape, bool)
    for ax, ay, az in xyz:
        dx, dy = xx - ax, yy - ay
        d2 = dx**2 + dy**2 + (tag_z - az) ** 2
        valid &= d2 > 0
        inv = 1 / np.where(d2 > 0, d2, 1.0)
        xx2 += dx**2 * inv
        yy2 += dy**2 * inv
        xy += dx * dy * inv
    det = xx2 * yy2 - xy**2
    tr = xx2 + yy2
    good = valid & (det > 1.0e-14 * tr**2)
    return sigma * np.sqrt(np.divide(tr, det, out=np.full_like(tr, np.nan), where=good))


def reference(distribution):
    if distribution not in DISTRIBUTIONS:
        raise ValueError(distribution)
    path = Path(__file__).parent / "data" / f"{distribution}.csv"
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return [
            {
                k: float(r[k])
                for k in (
                    "angle_deg",
                    "eta",
                    "rmse_a",
                    "rmse_b",
                    "delta",
                    "lo",
                    "hi",
                    "neg_a",
                    "neg_b",
                    "samples",
                    "seed",
                    "unresolved",
                )
            }
            for r in csv.DictReader(stream)
        ]


def crossings(rows):
    """Piecewise linear zeroes. Preserve multiple branches and grid brackets."""
    groups = {}
    for r in rows:
        groups.setdefault(r["angle_deg"], []).append(r)
    for angle, group in sorted(groups.items()):
        g = sorted(group, key=lambda r: r["eta"])
        h = math.sqrt(2) * math.sin(math.radians(45 - angle) / 2)
        for i, r in enumerate(g):
            q = g[min(i + 1, len(g) - 1)]
            a, b = r["delta"], q["delta"]
            if a == 0 or a * b < 0:
                e = (
                    r["eta"]
                    if a == 0
                    else r["eta"] - a * (q["eta"] - r["eta"]) / (b - a)
                )
                yield {
                    "angle_deg": angle,
                    "eta_zero": e,
                    "eta_left": r["eta"],
                    "eta_right": q["eta"],
                    "branch": "exact_grid"
                    if a == 0
                    else ("enter" if a > 0 else "exit"),
                    "eta_over_nearest": e / h if h else None,
                    "both_significant": bool(
                        r["lo"] * r["hi"] > 0 and q["lo"] * q["hi"] > 0
                    ),
                    "unresolved_max": max(r["unresolved"], q["unresolved"]),
                }
