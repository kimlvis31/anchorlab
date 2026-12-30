"""Paired finite-range Monte Carlo for four known-clock absolute ranges.

L=1, A=the first local DOP maximum on a ray, B=the circumcircle.
Noise is independent across anchors, common across A/B, and never clipped.
Intervals quantify pointwise Monte Carlo uncertainty, not physical uncertainty.
Only NumPy and the standard library are required.
"""

import numbers
from functools import lru_cache

import numpy as np

_ANCHORS = np.array([[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]])
_LINEAR = np.linalg.pinv(2 * (_ANCHORS[1:] - _ANCHORS[0])).T


def _dop(point):
    d = point - _ANCHORS
    u = d / np.linalg.norm(d, axis=1)[:, None]
    h = u.T @ u
    return float(np.sqrt(np.trace(np.linalg.inv(h))))


@lru_cache(maxsize=256)
def _geometry(angle):
    unit = np.array([np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))])
    radius_b = 1 / np.sqrt(2)
    # First maximum is interior to the circumcircle for every 0 <= theta < 45.
    grid = np.linspace(0, radius_b, 257)
    vals = np.array([_dop(r * unit) for r in grid])
    maxima = np.flatnonzero((vals[1:-1] > vals[:-2]) & (vals[1:-1] >= vals[2:])) + 1
    if not len(maxima):
        raise ValueError("first DOP maximum could not be resolved at this angle")
    k = maxima[0]
    lo, hi = grid[k - 1], grid[k + 1]
    ratio = (np.sqrt(5) - 1) / 2
    c, d = hi - ratio * (hi - lo), lo + ratio * (hi - lo)
    fc, fd = _dop(c * unit), _dop(d * unit)
    for _ in range(48):
        if fc > fd:
            hi, d, fd = d, c, fc
            c = hi - ratio * (hi - lo)
            fc = _dop(c * unit)
        else:
            lo, c, fc = c, d, fd
            d = lo + ratio * (hi - lo)
            fd = _dop(d * unit)
    radius_a = (lo + hi) / 2
    return radius_a * unit, radius_b * unit, radius_a, radius_b


def _state(x, observed):
    d = x[:, None, :] - _ANCHORS
    distance = np.maximum(np.hypot(d[..., 0], d[..., 1]), 1e-15)
    u = d / distance[..., None]
    residual = distance - observed
    g = np.sum(u * residual[..., None], axis=1)
    return residual, u, g


def _lm(observed, initial, iterations=64):
    """Batched 2x2 damped Gauss-Newton with objective-decrease acceptance."""
    x = initial.copy()
    damping = np.full(len(x), 1e-3)
    active = np.arange(len(x))
    for _ in range(iterations):
        if not len(active):
            break
        residual, u, g = _state(x[active], observed[active])
        done = np.max(np.abs(g), axis=1) <= 1e-9
        active = active[~done]
        if not len(active):
            break
        residual, u, g = residual[~done], u[~done], g[~done]
        xx = np.sum(u[..., 0] ** 2, axis=1) + damping[active]
        yy = np.sum(u[..., 1] ** 2, axis=1) + damping[active]
        xy = np.sum(u[..., 0] * u[..., 1], axis=1)
        det = np.maximum(xx * yy - xy * xy, np.finfo(float).tiny)
        step = np.column_stack(
            ((yy * g[:, 0] - xy * g[:, 1]) / det, (xx * g[:, 1] - xy * g[:, 0]) / det)
        )
        candidate = x[active] - step
        distance = np.linalg.norm(candidate[:, None, :] - _ANCHORS, axis=2)
        good = np.sum((distance - observed[active]) ** 2, axis=1) < np.sum(
            residual**2, axis=1
        )
        x[active[good]] = candidate[good]
        damping[active] = np.where(
            good,
            np.maximum(damping[active] / 3, 1e-12),
            np.minimum(damping[active] * 5, 1e12),
        )
        # Repeated machine-precision stalls are checked again in the final audit.
        active = active[damping[active] < 1e11]
    residual, _, g = _state(x, observed)
    return x, np.sum(residual**2, axis=1), np.max(np.abs(g), axis=1)


def _solve(observed):
    rhs = observed[:, 0, None] ** 2 - observed[:, 1:] ** 2
    linear = rhs @ _LINEAR
    x, cost, gradient = _lm(observed, linear)
    # A second independent start helps near-anchor nonconvex cases. It is only
    # needed when the initial estimate is near the square or fails the audit.
    ids = np.flatnonzero((np.linalg.norm(linear, axis=1) < 1.1) | (gradient > 1e-7))
    if len(ids):
        second, c2, g2 = _lm(observed[ids], np.zeros((len(ids), 2)))
        choose = c2 < cost[ids]
        selected = ids[choose]
        x[selected], cost[selected], gradient[selected] = (
            second[choose],
            c2[choose],
            g2[choose],
        )
    # Negative observed ranges can have a legitimate non-differentiable minimum
    # exactly at an anchor. Test its subgradient instead of a smooth gradient.
    cusp = np.zeros(len(x), dtype=bool)
    for k, anchor in enumerate(_ANCHORS):
        d = anchor - _ANCHORS
        distance = np.linalg.norm(d, axis=1)
        mask = np.arange(4) != k
        residual = distance[None, :] - observed
        g = residual[:, mask] @ (d[mask] / distance[mask, None])
        stationary = (observed[:, k] <= 0) & (
            np.linalg.norm(g, axis=1) <= -observed[:, k] + 1e-10
        )
        anchor_cost = np.sum(residual**2, axis=1)
        choose = stationary & (anchor_cost <= cost + 1e-12)
        x[choose], cost[choose], gradient[choose], cusp[choose] = (
            anchor,
            anchor_cost[choose],
            0,
            True,
        )
    ids = np.flatnonzero(gradient > 1e-7)
    if len(ids):
        refined, c2, g2 = _lm(observed[ids], x[ids], iterations=160)
        choose = c2 <= cost[ids]
        selected = ids[choose]
        x[selected], cost[selected], gradient[selected] = (
            refined[choose],
            c2[choose],
            g2[choose],
        )
    return x, int(np.sum(gradient > 1e-6)), int(cusp.sum())


def simulate(angle_deg, eta, samples, seed, distribution):
    """Return normalized RMSE A/B and paired 95% pointwise MC interval.

    eta=sigma/L; delta=RMSE(A)-RMSE(B). Negative observations and unresolved
    draws remain in the estimate. ``unresolved`` counts A/B fits, not draws.
    """
    for name, value in [("angle_deg", angle_deg), ("eta", eta)]:
        if (
            isinstance(value, (bool, np.bool_))
            or not isinstance(value, numbers.Real)
            or not np.isfinite(value)
        ):
            raise ValueError(f"{name} must be a finite real number")
    angle, eta = float(angle_deg), float(eta)
    if not 0 <= angle < 45 or eta <= 0:
        raise ValueError("require 0 <= angle_deg < 45 and eta > 0")
    if (
        isinstance(samples, (bool, np.bool_))
        or not isinstance(samples, numbers.Integral)
        or samples < 2
    ):
        raise ValueError("samples must be an integer >= 2")
    if (
        isinstance(seed, (bool, np.bool_))
        or not isinstance(seed, numbers.Integral)
        or seed < 0
    ):
        raise ValueError("seed must be a nonnegative integer")
    if distribution not in ("gaussian", "uniform"):
        raise ValueError("distribution must be gaussian or uniform")
    a, b, ra, rb = _geometry(angle)
    rng = np.random.default_rng(int(seed))
    noise = (
        rng.normal(size=(samples, 4))
        if distribution == "gaussian"
        else rng.uniform(-np.sqrt(3), np.sqrt(3), size=(samples, 4))
    ) * eta
    squares, rmses, negative, unresolved, cusps = [], [], [], 0, 0
    for truth in (a, b):
        observed = np.linalg.norm(truth - _ANCHORS, axis=1) + noise
        estimate, failed, cusp = _solve(observed)
        squared = np.sum((estimate - truth) ** 2, axis=1)
        squares.append(squared)
        rmses.append(float(np.sqrt(np.mean(squared))))
        negative.append(float(np.mean(np.any(observed < 0, axis=1))))
        unresolved += failed
        cusps += cusp
    ma, mb = rmses
    influence = (squares[0] - np.mean(squares[0])) / (2 * max(ma, 1e-300)) - (
        squares[1] - np.mean(squares[1])
    ) / (2 * max(mb, 1e-300))
    se = float(np.std(influence, ddof=1) / np.sqrt(samples))
    delta = ma - mb
    return {
        "angle_deg": angle,
        "eta": eta,
        "rmse_a": ma,
        "rmse_b": mb,
        "delta": delta,
        "lo": delta - 1.96 * se,
        "hi": delta + 1.96 * se,
        "neg_a": negative[0],
        "neg_b": negative[1],
        "unresolved": unresolved,
        "seed": int(seed),
        "samples": int(samples),
        "distribution": distribution,
        "mc_se": se,
        "radius_a": ra,
        "radius_b": rb,
        "predicted_delta": eta * (_dop(a) - _dop(b)),
        "cusp_optima": cusps,
    }
