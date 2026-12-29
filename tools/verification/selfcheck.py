"""Small deterministic verifier self-tests, independent of the long V10 run."""

import argparse
import copy
import numpy as np
from .common import DEFAULT, save_json
from .nonlinear_mc import solve_observation, scenario, summarize


def run():
    plan = copy.deepcopy(DEFAULT)
    a = np.asarray(plan["anchors"])
    c = plan["nonlinear"]
    truth = np.array([0.4, 0.3])
    d = np.linalg.norm(np.c_[np.broadcast_to(truth, (len(a), 2)), np.zeros(len(a))] - a, axis=1)
    observation = d[1:] - d[0]
    x, status, _, _, _ = solve_observation(a, observation, 0, 0.001, 0, [0, 0], c)
    assert status == "ok"
    np.testing.assert_allclose(x, truth, atol=1e-8)
    limited = dict(c, max_nfev=1)
    _, status, _, _, _ = solve_observation(a, observation, 0, 0.001, 0, [0, 0], limited)
    assert status == "max_evaluations"
    plan["nonlinear"]["trials"] = 4
    one = scenario((plan, 3, 1))
    two = scenario((plan, 3, 1))
    for l, r in zip(one[2:], two[2:]):
        np.testing.assert_array_equal(l, r)
    rows = summarize(plan, 3, 1, one[2], one[3])
    assert sum(r["attempts"] for r in rows) == 8
    assert sum(r["successes"] + r["failures"] for r in rows) == 8
    assert len(rows) == 2 and rows[0]["start_index"] != rows[1]["start_index"]
    return {
        "zero_noise_recovery": True,
        "max_evaluations_counted": True,
        "fixed_seed_reproducibility": True,
        "starts_reported_separately": True,
        "attempt_accounting": True,
        "smoke_attempts": 8,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    args = p.parse_args()
    result = run()
    save_json(args.output, result)
    print(result)
