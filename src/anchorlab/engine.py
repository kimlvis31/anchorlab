"""Local XY TDoA uncertainty, in metres; geometry GDOP uses unit anchor noise.

Rank and conditioning describe local identifiability, not global uniqueness.
Distance-proportional noise is frozen at each evaluation point.
"""

from __future__ import annotations
import numpy as np

CONDITION_LIMIT = 1.0e10


def predict(anchors, points, tag_z=0.0, sigma=0.001, rate=None, reference=0):
    """Return gdop, rmse, cov, valid, reason and condition arrays.

    Malformed inputs raise ValueError. Invalid evaluation points retain NaN
    covariance/RMSE/GDOP and an ASCII reason. Inputs are never modified.
    """
    a = np.asarray(anchors, dtype=float)
    p = np.asarray(points, dtype=float)
    if a.ndim != 2 or a.shape[1] != 3 or not np.all(np.isfinite(a)):
        raise ValueError("anchors must be finite (N,3)")
    if p.ndim < 1 or p.shape[-1] != 2 or not np.all(np.isfinite(p)):
        raise ValueError("points must be finite (...,2)")
    if not np.isscalar(tag_z) or not np.isfinite(tag_z):
        raise ValueError("tag_z must be finite scalar")
    n = len(a)
    if (
        isinstance(reference, (bool, np.bool_))
        or not isinstance(reference, (int, np.integer))
        or not 0 <= reference < n
    ):
        raise ValueError("invalid reference")
    if rate is not None:
        if not np.isscalar(rate) or not np.isfinite(rate) or rate <= 0:
            raise ValueError("rate must be finite positive fraction")
        sig = None
    else:
        sig = np.asarray(sigma, dtype=float)
        if sig.ndim == 0:
            sig = np.full(n, float(sig))
        if sig.shape != (n,) or not np.all(np.isfinite(sig)) or np.any(sig <= 0):
            raise ValueError("sigma must be positive scalar or (N,)")
    shape = p.shape[:-1]
    q = p.reshape(-1, 2)
    count = len(q)
    cov = np.full((count, 2, 2), np.nan)
    gdop = np.full(count, np.nan)
    rmse = np.full(count, np.nan)
    condition = np.full(count, np.inf)
    valid = np.zeros(count, dtype=bool)
    reason = np.full(count, "rank_deficient", dtype="<U24")
    if n >= 3 and count:
        d = np.concatenate(
            (
                q[:, None, :] - a[None, :, :2],
                np.broadcast_to(
                    float(tag_z) - a[None, :, 2:3].transpose(0, 2, 1), (count, 1, n)
                ).transpose(0, 2, 1),
            ),
            axis=2,
        )
        # hypot avoids overflow for ordinary large coordinate magnitudes.
        ranges = np.hypot(np.hypot(d[..., 0], d[..., 1]), d[..., 2])
        coincident = np.any(ranges == 0, axis=1)
        reason[coincident] = "coincident_anchor"
        ids = np.flatnonzero(~coincident)
        if len(ids):
            u = d[ids, :, :2] / ranges[ids, :, None]
            others = np.delete(np.arange(n), reference)
            h = u[:, others] - u[:, reference, None]
            unit_r = np.eye(n - 1) + np.ones((n - 1, n - 1))
            geometry = np.linalg.solve(np.linalg.cholesky(unit_r), h)
            # Scaling standard deviations first prevents squaring tiny/large units.
            local_sig = np.broadcast_to(sig, (len(ids), n)) if rate is None else rate * ranges[ids]
            scale = np.max(local_sig, axis=1)
            normalized = local_sig / scale[:, None]
            r = np.zeros((len(ids), n - 1, n - 1))
            diag = np.arange(n - 1)
            r[:, diag, diag] = normalized[:, others] ** 2
            r += normalized[:, reference, None, None] ** 2
            try:
                white = np.linalg.solve(np.linalg.cholesky(r), h)
                _, sw, vw = np.linalg.svd(white, full_matrices=False)
                sg = np.linalg.svd(geometry, compute_uv=False)
            except np.linalg.LinAlgError:
                reason[ids] = "ill_conditioned"
            else:
                tol = np.finfo(float).eps * max(n - 1, 2)
                rank_ok = (
                    (sw[:, 1] > tol * sw[:, 0])
                    & (sg[:, 1] > tol * sg[:, 0])
                    & (sw[:, 0] > 0)
                    & (sg[:, 0] > 0)
                )
                ratios = np.full(len(ids), np.inf)
                np.divide(sw[:, 0], sw[:, 1], out=ratios, where=sw[:, 1] > 0)
                condition[ids] = ratios
                good = rank_ok & (ratios < CONDITION_LIMIT)
                reason[ids[rank_ok & ~good]] = "ill_conditioned"
                g = ids[good]
                if len(g):
                    # V diag((scale/s)^2) V^T; rows of vw are right singular vectors.
                    v = vw[good].transpose(0, 2, 1)
                    variances = (scale[good, None] / sw[good]) ** 2
                    c = (v * variances[:, None, :]) @ v.transpose(0, 2, 1)
                    cov[g] = c
                    rmse[g] = np.sqrt(np.trace(c, axis1=1, axis2=2))
                    gdop[g] = np.sqrt(np.sum(1 / sg[good] ** 2, axis=1))
                    valid[g] = True
                    reason[g] = "ok"
    return {
        "gdop": gdop.reshape(shape),
        "rmse": rmse.reshape(shape),
        "cov": cov.reshape(shape + (2, 2)),
        "valid": valid.reshape(shape),
        "reason": reason.reshape(shape),
        "condition": condition.reshape(shape),
    }
