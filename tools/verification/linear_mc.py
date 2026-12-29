"""V09: independently generated anchor errors, linear projection, fixed seeds."""

from __future__ import annotations
import csv
import numpy as np
from anchorlab.engine import predict
from .common import parser, load_plan, manifest, save_json


def run(plan):
    a = np.asarray(plan["anchors"], float)
    ref = plan["reference"]
    z = plan["tag_z"]
    c = plan["linear"]
    s = c["sigma"]
    n = c["trials_per_seed"]
    rows = []
    others = np.delete(np.arange(len(a)), ref)
    R = s * s * (np.eye(len(a) - 1) + np.ones((len(a) - 1, len(a) - 1)))
    L = np.linalg.cholesky(R)
    for j, p in enumerate(plan["points"]):
        p = np.asarray(p)
        d = np.r_[p, z] - a
        u = d[:, :2] / np.linalg.norm(d, axis=1)[:, None]
        H = u[others] - u[ref]
        A = np.linalg.solve(L, H)
        projection = np.linalg.pinv(A)
        errors = []
        for seed in c["seeds"]:
            rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed, j])))
            noise = rng.normal(0, s, (n, len(a)))
            delta = noise[:, others] - noise[:, ref, None]
            errors.append(np.linalg.solve(L, delta.T).T @ projection.T)
        e = np.concatenate(errors)
        squared = np.sum(e * e, axis=1)
        observed = float(np.sqrt(np.mean(squared)))
        se = float(np.std(squared, ddof=1) / np.sqrt(len(e)) / (2 * observed))
        theoretical = float(predict(a, p, tag_z=z, sigma=s, reference=ref)["rmse"])
        rows.append(
            {
                "point_index": j,
                "x_m": float(p[0]),
                "y_m": float(p[1]),
                "trials": len(e),
                "theory_rmse_m": theoretical,
                "sample_rmse_m": observed,
                "rmse_se_m": se,
                "difference_m": observed - theoretical,
                "within_4se": bool(abs(observed - theoretical) <= 4 * se),
                "bias_x_m": float(np.mean(e[:, 0])),
                "bias_y_m": float(np.mean(e[:, 1])),
            }
        )
    return rows


def main():
    args = parser(__doc__).parse_args()
    plan = load_plan(args.plan)
    manifest(args.output, plan, "linear")
    rows = run(plan)
    with (args.output / "linear.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    save_json(
        args.output / "linear-summary.json", {"passed": all(r["within_4se"] for r in rows), "rows": rows}
    )
    print(
        "V09:",
        sum(r["within_4se"] for r in rows),
        "/",
        len(rows),
        "points within 4SE; trials=",
        sum(r["trials"] for r in rows),
        flush=True,
    )
    return 0 if all(r["within_4se"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
