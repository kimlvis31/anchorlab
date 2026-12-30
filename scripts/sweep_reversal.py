"""Reproduce the pointwise paired MC reversal map (NumPy only).
Example: python -B scripts/sweep_reversal.py --output ../agents/output/AnchorLab/1.0.0/study
Each distribution reuses its seed across all cells. CI coverage is pointwise.
"""

import argparse
import csv
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from anchorlab.reversal import simulate


def one(args):
    return simulate(*args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--samples", type=int, default=1024)
    parser.add_argument("--seed", type=int, default=20261230)
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--angle-step", type=int, default=1)
    parser.add_argument("--eta-step", type=float, default=0.005)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    angles = range(0, 45, args.angle_step)
    etas = [
        round((i + 1) * args.eta_step, 12) for i in range(round(0.16 / args.eta_step))
    ]
    start = time.time()
    with ProcessPoolExecutor(args.workers) as pool:
        for k, distribution in enumerate(("gaussian", "uniform")):
            tasks = [
                (angle, eta, args.samples, args.seed + k, distribution)
                for angle in angles
                for eta in etas
            ]
            with (args.output / f"{distribution}.csv").open(
                "w", encoding="utf-8-sig", newline=""
            ) as f:
                writer = None
                for i, row in enumerate(pool.map(one, tasks, chunksize=4), 1):
                    if writer is None:
                        writer = csv.DictWriter(f, fieldnames=list(row))
                        writer.writeheader()
                    writer.writerow(row)
                    if i % 160 == 0 or i == len(tasks):
                        f.flush()
                        print(
                            distribution,
                            i,
                            "/",
                            len(tasks),
                            "elapsed_s",
                            round(time.time() - start, 1),
                            flush=True,
                        )
