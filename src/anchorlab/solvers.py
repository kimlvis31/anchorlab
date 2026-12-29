"""Batched fixed-height TDoA solvers with correlated receiver noise.

No true positions or physical search bounds enter these estimators. `ok` means
one finite WLS update, or local numerical convergence for GN/LM, not accuracy or
uniqueness. Far solutions are retained. Receiver variances remain fixed.
"""

from __future__ import annotations
import numpy as np

GTOL = 1e-9
XTOL = 1e-10
FTOL = 1e-10
CONDITION_LIMIT = 1e10
MAX_BACKTRACK = 16
INITIAL_DAMPING = 1e-3
# Numerical guard, not a physical operating region: avoid unrecoverable steps.
MAX_RELATIVE_STEP = 1e12


def _check_cancel(cancelled):
    if cancelled():
        raise InterruptedError("solver cancelled")


def _evaluate(a, z, x, observations, whitening, jacobian=True):
    delta = x[:, None, :] - a[None, :, :2]
    dz = z - a[:, 2]
    ranges = np.hypot(np.hypot(delta[..., 0], delta[..., 1]), dz[None, :])
    coincident = np.any(ranges == 0, axis=1)
    # Rationalize d_i-d_0: direct subtraction destroys the baseline-sized
    # observable when both ranges are huge. This also stabilizes its derivative.
    offset = a[0] - a[1:]
    delta0 = np.concatenate((delta[:, 0], np.full((len(x), 1), z - a[0, 2])), axis=1)
    denominator = ranges[:, 1:] + ranges[:, 0, None]
    safe_denominator = np.where(denominator > 0, denominator, 1.0)
    difference = (
        2 * np.einsum("bi,ji->bj", delta0, offset) + np.sum(offset * offset, axis=1)
    ) / safe_denominator
    residual = np.einsum("bij,bj->bi", whitening, difference - observations)
    if not jacobian:
        return residual, coincident
    safe = np.where(ranges > 0, ranges, 1.0)
    u0 = delta[:, 0] / safe[:, 0, None]
    derivative = (offset[None, :, :2] - difference[:, :, None] * u0[:, None, :]) / safe[:, 1:, None]
    j = np.einsum("bij,bjk->bik", whitening, derivative)
    return residual, j, coincident


def _factor(j):
    u, s, v = np.linalg.svd(j, full_matrices=False)
    tolerance = np.finfo(float).eps * max(j.shape[1], 2)
    rank = (s[:, 0] > 0) & (s[:, 1] > s[:, 0] * tolerance)
    condition = np.full(len(j), np.inf)
    np.divide(s[:, 0], s[:, 1], out=condition, where=s[:, 1] > 0)
    return u, s, v, rank, condition


def solve(xyz, tag_z, observations, sigmas, starts, method, max_iter=40, cancelled=lambda: False):
    """Return copied final XY, ASCII status, and linearization counts.

    Shapes: xyz (N,3), observations (B,N-1), sigmas (B,N), starts (B,2).
    Observations use receiver i minus receiver 0. Sigma is a receiver distance
    standard deviation in metres, NOT an already-differenced sigma.
    Structural errors raise ValueError; row input/geometry failures have statuses.
    GN uses backtracking; LM uses adaptive diagonal damping and reduction ratio.
    Iteration counts include unsuccessful outer linearizations. Cancels raise.
    """
    _check_cancel(cancelled)
    a = np.asarray(xyz, dtype=float)
    o = np.asarray(observations, dtype=float)
    sig = np.asarray(sigmas, dtype=float)
    x = np.array(starts, dtype=float, copy=True)
    if a.ndim != 2 or a.shape[1] != 3 or len(a) < 3 or not np.all(np.isfinite(a)):
        raise ValueError("xyz must be finite (N,3), N>=3")
    if not np.isscalar(tag_z) or not np.isfinite(tag_z):
        raise ValueError("tag_z must be finite scalar")
    if (
        o.ndim != 2
        or o.shape[1] != len(a) - 1
        or x.shape != (len(o), 2)
        or sig.shape != (len(o), len(a))
    ):
        raise ValueError("incompatible observations, sigmas or starts shape")
    if method not in ("wls", "gn", "lm"):
        raise ValueError("method must be wls, gn or lm")
    if (
        isinstance(max_iter, (bool, np.bool_))
        or not isinstance(max_iter, (int, np.integer))
        or max_iter < 1
    ):
        raise ValueError("max_iter must be positive integer")
    b = len(o)
    status = np.full(b, "max_iterations", dtype="<U32")
    iterations = np.zeros(b, dtype=np.int32)
    finite = np.all(np.isfinite(o), axis=1) & np.all(np.isfinite(x), axis=1)
    sigma_ok = np.all(np.isfinite(sig) & (sig > 0), axis=1)
    status[~finite] = "nonfinite_input"
    status[finite & ~sigma_ok] = "invalid_sigma"
    active = finite & sigma_ok
    whitening = np.zeros((b, len(a) - 1, len(a) - 1))
    ids = np.flatnonzero(active)
    if len(ids):
        scale = np.max(sig[ids], axis=1)
        normalized = sig[ids] / scale[:, None]
        r = np.zeros((len(ids), len(a) - 1, len(a) - 1))
        diagonal = np.arange(len(a) - 1)
        r[:, diagonal, diagonal] = normalized[:, 1:] ** 2
        r += normalized[:, 0, None, None] ** 2
        # Preserve healthy rows if one extreme sigma ratio loses definiteness.
        try:
            chol = np.linalg.cholesky(r)
            whitening[ids] = (
                np.linalg.solve(chol, np.broadcast_to(np.eye(len(a) - 1), chol.shape))
                / scale[:, None, None]
            )
        except np.linalg.LinAlgError:
            for row, cov in zip(ids, r):
                try:
                    chol = np.linalg.cholesky(cov)
                    whitening[row] = np.linalg.solve(chol, np.eye(len(a) - 1)) / np.max(sig[row])
                except np.linalg.LinAlgError:
                    active[row] = False
                    status[row] = "noise_ill_conditioned"
        bad = ids[~np.all(np.isfinite(whitening[ids]), axis=(1, 2))]
        active[bad] = False
        status[bad] = "nonfinite_weights"
    damping = np.full(b, INITIAL_DAMPING)
    numerical_scale = max(1.0, float(np.max(np.abs(a))))
    for _ in range(1 if method == "wls" else max_iter):
        _check_cancel(cancelled)
        ids = np.flatnonzero(active)
        if not len(ids):
            break
        iterations[ids] += 1
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            residual, j, coincident = _evaluate(a, tag_z, x[ids], o[ids], whitening[ids])
        good = np.all(np.isfinite(residual), axis=1) & np.all(np.isfinite(j), axis=(1, 2))
        status[ids[~good]] = "nonfinite_evaluation"
        active[ids[~good]] = False
        status[ids[coincident]] = "coincident_anchor"
        active[ids[coincident]] = False
        keep = good & ~coincident
        ids = ids[keep]
        residual = residual[keep]
        j = j[keep]
        if not len(ids):
            continue
        u, s, v, rank, condition = _factor(j)
        identifiable = rank & (condition < CONDITION_LIMIT)
        status[ids[~rank]] = "rank_deficient"
        status[ids[rank & ~identifiable]] = "ill_conditioned"
        active[ids[~identifiable]] = False
        ids = ids[identifiable]
        residual = residual[identifiable]
        j = j[identifiable]
        u = u[identifiable]
        s = s[identifiable]
        v = v[identifiable]
        if not len(ids):
            continue
        gradient = np.einsum("bmi,bm->bi", j, residual)
        cost = 0.5 * np.sum(residual * residual, axis=1)
        stationary = np.max(np.abs(gradient), axis=1) <= GTOL
        if method != "wls":
            status[ids[stationary]] = "ok"
            active[ids[stationary]] = False
            k = ~stationary
            ids = ids[k]
            residual = residual[k]
            j = j[k]
            u = u[k]
            s = s[k]
            v = v[k]
            gradient = gradient[k]
            cost = cost[k]
        if not len(ids):
            continue
        projected = np.einsum("bmi,bm->bi", u, residual)
        gn = -np.einsum("bji,bj->bi", v, projected / s)
        if method == "wls":
            step = gn
            bad = ~np.all(np.isfinite(step), axis=1)
            divergent = np.linalg.norm(step, axis=1) > MAX_RELATIVE_STEP * np.maximum(
                numerical_scale, np.linalg.norm(x[ids], axis=1)
            )
            status[ids[bad]] = "nonfinite_step"
            status[ids[~bad & divergent]] = "numerical_divergence"
            accepted = ~bad & ~divergent
            x[ids[accepted]] += step[accepted]
            status[ids[accepted]] = "ok"
            active[ids] = False
            continue
        pending = np.ones(len(ids), dtype=bool)
        alpha = np.ones(len(ids))
        hessian = np.einsum("bmi,bmj->bij", j, j)
        diag = np.maximum(np.diagonal(hessian, axis1=1, axis2=2), np.finfo(float).tiny)
        for _trial in range(MAX_BACKTRACK):
            _check_cancel(cancelled)
            q = np.flatnonzero(pending)
            if not len(q):
                break
            if method == "gn":
                step = gn[q] * alpha[q, None]
            else:
                damped = hessian[q].copy()
                damped[:, 0, 0] += damping[ids[q]] * diag[q, 0]
                damped[:, 1, 1] += damping[ids[q]] * diag[q, 1]
                try:
                    step = np.linalg.solve(damped, -gradient[q, :, None])[..., 0]
                except np.linalg.LinAlgError:
                    status[ids[q]] = "linear_solve_failed"
                    active[ids[q]] = False
                    pending[q] = False
                    continue
            bad = ~np.all(np.isfinite(step), axis=1)
            divergent = np.linalg.norm(step, axis=1) > MAX_RELATIVE_STEP * np.maximum(
                numerical_scale, np.linalg.norm(x[ids[q]], axis=1)
            )
            terminal = bad | divergent
            status[ids[q[bad]]] = "nonfinite_step"
            status[ids[q[~bad & divergent]]] = "numerical_divergence"
            active[ids[q[terminal]]] = False
            pending[q[terminal]] = False
            q = q[~terminal]
            step = step[~terminal]
            if not len(q):
                continue
            candidate = x[ids[q]] + step
            with np.errstate(over="ignore", invalid="ignore"):
                trial_res, coincident = _evaluate(
                    a, tag_z, candidate, o[ids[q]], whitening[ids[q]], False
                )
                trial_cost = 0.5 * np.sum(trial_res * trial_res, axis=1)
            predicted = -np.sum(gradient[q] * step, axis=1) - 0.5 * np.einsum(
                "bi,bij,bj->b", step, hessian[q], step
            )
            reduction = cost[q] - trial_cost
            accept = np.isfinite(trial_cost) & ~coincident & (reduction >= 0) & (predicted > 0)
            # At floating precision, a tiny step is a local xtol termination.
            tiny = np.linalg.norm(step, axis=1) <= XTOL * (XTOL + np.linalg.norm(x[ids[q]], axis=1))
            accept |= np.isfinite(trial_cost) & ~coincident & tiny
            hit = q[accept]
            if len(hit):
                x[ids[hit]] = candidate[accept]
                pending[hit] = False
                small = tiny[accept] | (
                    (reduction[accept] >= 0) & (reduction[accept] <= FTOL * cost[hit])
                )
                status[ids[hit[small]]] = "ok"
                active[ids[hit[small]]] = False
                if method == "lm":
                    ratio = np.divide(
                        reduction[accept],
                        predicted[accept],
                        out=np.zeros(len(hit)),
                        where=predicted[accept] > 0,
                    )
                    damping[ids[hit]] *= np.where(ratio > 0.75, 0.3, np.where(ratio < 0.25, 2.0, 1.0))
                    damping[ids[hit]] = np.clip(damping[ids[hit]], 1e-15, 1e15)
            miss = q[~accept]
            if method == "gn":
                alpha[miss] *= 0.5
            else:
                damping[ids[miss]] *= 10.0
        if np.any(pending):
            status[ids[pending]] = "no_descent"
            active[ids[pending]] = False
    # A finite update must not hide a terminal singularity or an anchor collision.
    ids = np.flatnonzero(status == "ok")
    if len(ids):
        _check_cancel(cancelled)
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            residual, j, collision = _evaluate(a, tag_z, x[ids], o[ids], whitening[ids])
        finite = np.all(np.isfinite(j), axis=(1, 2)) & np.all(np.isfinite(residual), axis=1)
        status[ids[~finite]] = "nonfinite_evaluation"
        status[ids[collision]] = "coincident_anchor"
        k = finite & ~collision
        if np.any(k):
            _, _, _, rank, condition = _factor(j[k])
            target = ids[k]
            status[target[~rank]] = "rank_deficient"
            status[target[rank & (condition >= CONDITION_LIMIT)]] = "ill_conditioned"
    return x, status, iterations
