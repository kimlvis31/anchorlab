from copy import deepcopy
import numpy as np
import pytest
from anchorlab.quality import screen, trial_quality
from anchorlab.model import example
from anchorlab.trials import default_options, simulate
from anchorlab.design import default_config
from anchorlab.audit import study


def test_far_pair_priority_boundaries_and_no_clipping():
    xy = np.zeros((2, 6, 2))
    xy[:, 0] = [-6191404.100929992, -19010.5200878934]
    xy[0, 1] = [4, 5]
    xy[0, 2] = [0.01, 0]
    xy[0, 3] = [0.010001, 0]
    xy[:, 4] = [3, -3]
    xy[0, 5] = [np.nan, 0]
    s = np.full((2, 6), "ok", dtype="U24")
    s[1, 1] = "max_iterations"
    original = xy.copy()
    np.testing.assert_array_equal(screen(xy, s, 3, 0.01), [2, 1, 0, 3, 0, 1])
    np.testing.assert_array_equal(original, xy)


def test_paired_metrics_no_survivor_bias():
    p = example()
    r = simulate(p, dict(default_options(p), n=3, trials=4))
    xy = r["raw"]["xy"]
    xy[:] = 0
    xy[:, :, :, :, 1, :] = 9
    xy[:, 1, :, :, 2, :] = 0.2
    r["raw"]["status"][:] = "ok"
    r["raw"]["status"][:, :, :, :, 3] = "no_descent"
    code, m = trial_quality(r, p["radius"])
    np.testing.assert_array_equal(code[1, 1, 1], [0, 2, 3, 1])
    assert m["screened_success"][1, 0, 1, 1] == 25
    assert m["screened_rmse"][1, 0, 1, 1] == 0
    assert m["screened_success"][1, 0, 0, 0] == 0
    np.testing.assert_array_equal(m["retained"], 25)
    r["raw"]["status"][:] = "no_descent"
    _, m = trial_quality(r, 3.0)
    assert np.isnan(m["screened_rmse"]).all()
    assert not m["screened_success"].any()


def test_audit_shared_normal_draws_and_fixed_geometry():
    p = example()
    saved = deepcopy(p)
    cfg = dict(default_config(p), n=7, budget=5, fixed=["A1", "A2", "A3", "A4"])
    r = study(p, cfg)
    for key in ["audit_hit", "audit_code"]:
        np.testing.assert_array_equal(r["before"][key], r["after"][key])
    summary = r["after"]["audit"]
    assert summary["attempts"] == 49 * 8
    assert sum(
        summary[key] for key in ["failure", "accepted", "outside", "disagreement"]
    ) == pytest.approx(100)
    assert summary["success"] <= summary["accepted"]
    assert p == saved
    with pytest.raises(InterruptedError):
        study(p, cfg, cancelled=lambda: True)


def test_audit_worse_candidate_blocks_apply(monkeypatch):
    import anchorlab.audit as module

    p = example()
    calls = []

    def stub(xyz, tag_z, y, sig, starts, method, **kwargs):
        calls.append(y)
        points = np.repeat(
            np.stack(np.meshgrid([-2.0, 0.0, 2.0], [-2.0, 0.0, 2.0]), axis=-1).reshape(-1, 2), 8, axis=0
        )
        return (points if len(calls) <= 2 else points + 1e6, np.full(len(y), "ok"), None)

    monkeypatch.setattr(module, "solve", stub)
    r = study(p, dict(default_config(p), n=3, budget=3))
    assert r["before"]["audit"]["success"] == 100.0
    assert r["after"]["audit"]["outside"] == 100.0
    assert not r["recommended"]
