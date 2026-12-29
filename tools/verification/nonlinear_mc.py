"""V10: nonlinear range-equation simulation, fixed starts, all attempts retained."""

from __future__ import annotations
import csv
from concurrent.futures import ProcessPoolExecutor, as_completed
import numpy as np
from scipy.optimize import least_squares
from anchorlab.engine import predict
from .common import parser, load_plan, manifest, save_json


def solve_observation(anchors, observation, tag_z, sigma, reference, start, settings):
    """No true position is accepted by this solver. Status is numeric and auditable."""
    a = np.asarray(anchors, float)
    n = len(a)
    others = np.delete(np.arange(n), reference)
    L = np.linalg.cholesky(np.eye(n - 1) + np.ones((n - 1, n - 1)))
    # Tiny (N-1) inverse used only in independent nonlinear verifier, not engine.
    whiten = np.linalg.solve(L, np.eye(n - 1)) / sigma

    def residual(x):
        d = np.sqrt(np.sum((a[:, :2] - x) ** 2, axis=1) + (a[:, 2] - tag_z) ** 2)
        return whiten @ (d[others] - d[reference] - observation)

    def jac(x):
        delta = x - a[:, :2]
        d = np.sqrt(np.sum(delta * delta, axis=1) + (a[:, 2] - tag_z) ** 2)
        if np.any(d == 0):
            # Norm is nondifferentiable at an anchor; this start cannot be certified.
            raise FloatingPointError("coincident_anchor")
        u = delta / d[:, None]
        return whiten @ (u[others] - u[reference])

    try:
        fit = least_squares(
            residual,
            np.asarray(start, float),
            jac=jac,
            method="trf",
            max_nfev=settings["max_nfev"],
            ftol=settings["ftol"],
            xtol=settings["xtol"],
            gtol=settings["gtol"],
        )
        if not np.all(np.isfinite(fit.x)) or not np.all(np.isfinite(fit.fun)):
            status = "nonfinite"
        elif not fit.success:
            status = "max_evaluations" if fit.status == 0 else "not_converged"
        else:
            singular = np.linalg.svd(fit.jac, compute_uv=False)
            status = (
                "ok"
                if singular[-1] > 0 and singular[0] / singular[-1] < settings["jac_condition_limit"]
                else "unidentifiable"
            )
        return fit.x, status, int(fit.status), int(fit.nfev), float(fit.cost)
    except (ValueError, FloatingPointError, np.linalg.LinAlgError):
        return np.full(2, np.nan), "solver_error", -99, 0, np.nan


def scenario(job):
    plan, j, k = job
    c = plan["nonlinear"]
    trials = c["trials"]
    starts = c["starts"]
    a = np.asarray(plan["anchors"], float)
    truth = np.asarray(plan["points"][j], float)
    ref = plan["reference"]
    other = np.delete(np.arange(len(a)), ref)
    z = plan["tag_z"]
    s = c["sigmas"][k]
    distance = np.sqrt(np.sum((a[:, :2] - truth) ** 2, axis=1) + (a[:, 2] - z) ** 2)
    mean = distance[other] - distance[ref]
    estimates = np.full((trials, len(starts), 2), np.nan)
    status = np.empty((trials, len(starts)), dtype="<U24")
    solver_status = np.zeros((trials, len(starts)), dtype=int)
    nfev = np.zeros_like(solver_status)
    cost = np.full_like(nfev, np.nan, dtype=float)
    # Observation seed depends on scenario and trial, not execution order or start.
    for i in range(trials):
        rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence([c["seed"], j, k, i])))
        noise = rng.normal(0, s, len(a))
        obs = mean + noise[other] - noise[ref]
        for b, start in enumerate(starts):
            x, st, code, nf, co = solve_observation(a, obs, z, s, ref, start, c)
            estimates[i, b] = x
            status[i, b] = st
            solver_status[i, b] = code
            nfev[i, b] = nf
            cost[i, b] = co
    return j, k, estimates, status, solver_status, nfev, cost


def summarize(plan, j, k, x, status):
    c = plan["nonlinear"]
    truth = np.asarray(plan["points"][j])
    s = c["sigmas"][k]
    theory = float(
        predict(plan["anchors"], truth, tag_z=plan["tag_z"], sigma=s, reference=plan["reference"])[
            "rmse"
        ]
    )
    jointly = np.all(status == "ok", axis=1)
    separation = np.linalg.norm(x[:, 0] - x[:, 1], axis=1) if len(c["starts"]) == 2 else np.zeros(len(x))
    distinct = int(np.count_nonzero(jointly & (separation > c["solution_separation_m"])))
    rows = []
    for b, start in enumerate(c["starts"]):
        good = status[:, b] == "ok"
        e = x[good, b] - truth
        count = int(np.sum(good))
        sq = np.sum(e * e, axis=1)
        rmse = float(np.sqrt(np.mean(sq))) if count else None
        se = float(np.std(sq, ddof=1) / np.sqrt(count) / (2 * rmse)) if count > 1 and rmse > 0 else None
        values, counts = np.unique(status[:, b], return_counts=True)
        rows.append(
            {
                "point_index": j,
                "sigma_m": s,
                "start_index": b,
                "start_x_m": start[0],
                "start_y_m": start[1],
                "attempts": len(x),
                "successes": count,
                "failures": int(len(x) - count),
                "failure_fraction": float(1 - count / len(x)),
                "status_counts": dict(zip(values.tolist(), counts.tolist())),
                "conditional_rmse_m": rmse,
                "rmse_se_m": se,
                "bias_x_m": float(np.mean(e[:, 0])) if count else None,
                "bias_y_m": float(np.mean(e[:, 1])) if count else None,
                "theory_rmse_m": theory,
                "relative_rmse_difference": rmse / theory - 1 if rmse is not None else None,
                "distinct_start_solutions": distinct,
                "joint_successes": int(np.sum(jointly)),
                "solution_separation_threshold_m": c["solution_separation_m"],
                "warning": bool(count / len(x) < 0.99 or rmse is None or abs(rmse / theory - 1) > 0.1),
            }
        )
    return rows


def main():
    p = parser(__doc__)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    plan = load_plan(args.plan)
    manifest(args.output, plan, "nonlinear")
    if args.workers < 1:
        p.error("workers must be positive")
    jobs = []
    rows = []
    for j in range(len(plan["points"])):
        for k in range(len(plan["nonlinear"]["sigmas"])):
            file = args.output / f"nonlinear-p{j}-s{k}.npz"
            if file.exists() and args.resume:
                with np.load(file, allow_pickle=False) as saved:
                    rows.extend(summarize(plan, j, k, saved["estimates"], saved["status"]))
            elif file.exists():
                raise ValueError("existing scenario; specify --resume or new output")
            else:
                jobs.append((plan, j, k))
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        pending = [pool.submit(scenario, job) for job in jobs]
        for future in as_completed(pending):
            j, k, x, st, code, nf, cost = future.result()
            file = args.output / f"nonlinear-p{j}-s{k}.npz"
            temp = file.with_suffix(".tmp")
            with temp.open("wb") as f:
                np.savez_compressed(f, estimates=x, status=st, solver_status=code, nfev=nf, cost=cost)
            temp.replace(file)
            rows.extend(summarize(plan, j, k, x, st))
            print(f"V10 checkpoint p={j} sigma_index={k}; attempts={len(x) * x.shape[1]}", flush=True)
    rows.sort(key=lambda r: (r["point_index"], r["sigma_m"], r["start_index"]))
    with (args.output / "nonlinear.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    save_json(
        args.output / "nonlinear-summary.json",
        {
            "attempts": sum(r["attempts"] for r in rows),
            "successes": sum(r["successes"] for r in rows),
            "failures": sum(r["failures"] for r in rows),
            "warning_rows": sum(r["warning"] for r in rows),
            "rows": rows,
            "limits": "Success is numerical termination with locally identifiable Jacobian; distinct-start solutions are sensitivity, not proof of distinct global minima. RMSE excludes failures and is explicitly conditional.",
        },
    )
    print(
        "V10 complete; attempts=",
        sum(r["attempts"] for r in rows),
        "failures=",
        sum(r["failures"] for r in rows),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
