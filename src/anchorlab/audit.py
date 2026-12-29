"""Independent, common-random-number audit of nonlinear fixes on the design grid."""

from copy import deepcopy
import numpy as np
from .model import parameters
from .solvers import solve
from .quality import screen, REASONS
from .design import optimize

REPEATS = 8
SEPARATION = 0.01


def audit(project, result, seed, *, cancelled=lambda: False, progress=lambda x: None):
    """Compare both layouts using the same two guesses, points and normal draws."""
    mask = result["mask"]
    axis = result["axis"]
    pts = np.stack(np.meshgrid(axis, axis), axis=-1)[mask]
    if not len(pts):
        raise ValueError("평가 영역에 셀이 없습니다.")
    active = project["active"]
    layouts = []
    for name in ("before", "after"):
        q = deepcopy(project)
        q["layouts"][active] = result[name]["layout"]
        layouts.append(parameters(q, active))
    # Avoid exact anchor collisions, using only geometry, never the simulated tag XY.
    radius = project["radius"]
    starts = []
    for j in range(22):
        v = np.array([0.0, 0.0]) if j == 0 else np.array([0.27 + 0.017 * j, -0.31 + 0.019 * j]) * radius
        if not any(np.any(np.all(xyz == np.r_[v, project["tag_z"]], axis=1)) for xyz, _ in layouts):
            starts.append(v)
        if len(starts) == 2:
            break
    result["audit_config"] = dict(
        starts=np.array(starts).tolist(),
        repeats=REPEATS,
        separation_m=SEPARATION,
        seed=seed,
        method="gn",
        max_iter=40,
    )
    rng = np.random.default_rng([seed, 303])
    xy = np.repeat(pts, REPEATS, axis=0)
    draws = rng.standard_normal((len(xy), len(layouts[0][0])))
    for side, (xyz, kw) in enumerate(layouts):
        if cancelled():
            raise InterruptedError
        d = np.hypot(np.linalg.norm(xy[:, None] - xyz[None, :, :2], axis=2), kw["tag_z"] - xyz[:, 2])
        sig = kw["rate"] * d if kw["rate"] is not None else np.broadcast_to(kw["sigma"], d.shape)
        obs = d + draws * sig
        obs = obs[:, 1:] - obs[:, 0, None]
        codes = np.empty(len(xy), np.uint8)
        hits = np.zeros(len(xy), bool)
        for i in range(0, len(xy), 2048):
            if cancelled():
                raise InterruptedError
            sl = slice(i, i + 2048)
            pair = [
                solve(
                    xyz,
                    kw["tag_z"],
                    obs[sl],
                    sig[sl],
                    np.broadcast_to(v, xy[sl].shape),
                    "gn",
                    cancelled=cancelled,
                )
                for v in starts
            ]
            loc = np.array([t[0] for t in pair])
            codes[sl] = screen(loc, np.array([t[1] for t in pair]), radius, SEPARATION)
            hits[sl] = (codes[sl] == 0) & (
                np.linalg.norm(loc[0] - xy[sl], axis=1) <= project["threshold"]
            )
            progress(int((side + min(i + 2048, len(xy)) / len(xy)) * 50))
        part = result[("before", "after")[side]]
        part["audit"] = dict(
            attempts=len(xy),
            success=float(hits.mean() * 100),
            **{k: float((codes == i).mean() * 100) for i, k in enumerate(REASONS)},
        )
        part["audit_code"] = codes.reshape(-1, REPEATS)
        part["audit_hit"] = hits.reshape(-1, REPEATS)
    a, b = (result[k]["audit"] for k in ("before", "after"))
    result["recommended"] = bool(
        b["accepted"] > 0
        and b["success"] > 0
        and b["success"] >= a["success"]
        and b["accepted"] >= a["accepted"]
    )
    return result


def study(project, cfg, *, cancelled=lambda: False, progress=lambda x: None):
    r = optimize(project, cfg, cancelled=cancelled, progress=lambda x: progress(int(0.65 * x)))
    return audit(
        project, r, cfg["seed"], cancelled=cancelled, progress=lambda x: progress(65 + int(0.35 * x))
    )
