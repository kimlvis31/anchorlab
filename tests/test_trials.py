from copy import deepcopy
import numpy as np
import pytest
from anchorlab.model import example, parameters
from anchorlab.trials import default_options, simulate, summarize, prepare, aggregate


@pytest.mark.parametrize("noise", ["fixed", "per_anchor", "rate"])
def test_paired_draws(noise):
    p = example()
    p["noise"] = noise
    p["tag_z"] = 0.27
    p["layouts"][0]["anchors"][1]["sigma"] = 0.003
    opts = dict(default_options(p), n=3, trials=8)
    saved = deepcopy((p, opts))
    pct = []
    sim = simulate(p, opts, progress=pct.append)
    assert saved == (p, opts)
    assert pct == sorted(pct) and pct[-1] == 100
    assert sim["config"]["attempts"] == 432
    xyz, kw = parameters(p, 0)
    d = np.linalg.norm(xyz - [2, 0, 0.27], axis=-1)
    s = d * 0.001 if noise == "rate" else kw["sigma"]
    rng = np.random.default_rng([opts["seed"], 1, 2])
    z = d + s * rng.standard_normal((8, 4))
    obs = sim["raw"]["observations"]
    np.testing.assert_allclose(obs[1, 2], z[:, 1:] - z[:, :1], atol=1e-14)
    alt = simulate(p, dict(opts, starts=opts["starts"][::-1]))
    np.testing.assert_array_equal(alt["raw"]["observations"], obs)
    for key in ("status", "xy", "iterations"):
        np.testing.assert_array_equal(sim["raw"][key], alt["raw"][key][:, ::-1])
    other = simulate(p, dict(opts, seed=0))
    assert not np.array_equal(other["raw"]["observations"], obs)


def test_skip_mask_limits_and_cancel():
    p = example()
    p["exclude"] = [0.4, 0.4]
    o = dict(default_options(p), n=3, trials=3)
    r = simulate(p, o)
    assert r["config"]["excluded"] == 1
    assert np.all(r["raw"]["status"][:, :, 1, 1] == "skipped")
    assert all(np.isnan(v[:, :, 1, 1]).all() for v in r["metrics"].values())
    assert r["config"]["observations"] == 24
    for bad in (
        dict(n=81, trials=20),
        dict(starts=[[0, 0]] * 2),
        dict(starts=[[0, 0], [0.25, 0.225]]),
        dict(seed=-1),
    ):
        with pytest.raises(ValueError):
            prepare(p, dict(o, **bad))
    pct = []
    with pytest.raises(InterruptedError):
        simulate(p, o, cancelled=lambda: bool(pct), progress=pct.append)
    assert pct == [4]


def test_denominators_no_valid_pairs_and_pooling():
    shape = (3, 2, 1, 1, 3)
    status = np.full(shape, "ok", dtype="U24")
    status[:, 0, ..., -1] = "max_iter"
    status[2] = "singular"
    xy = np.zeros((*shape, 2))
    xy[:, 0, ..., 0] = [0.1, -0.2, 1e6]
    xy[:, 1, ..., 0] = [0.1, 0.2, 0.0]
    mask = np.array([[True]])
    m = summarize(
        dict(xy=xy, status=status, iterations=np.ones(shape)),
        np.zeros((1, 1, 2)),
        mask,
        np.ones((1, 1)),
        0.1,
        0.01,
    )
    assert m["bias"][0, 0, 0, 0] == pytest.approx(0.05)
    assert m["success"][0, 0, 0, 0] == pytest.approx(100 / 3)
    assert m["failure"][0, 0, 0, 0] == pytest.approx(100 / 3)
    assert m["separation"][0, 0, 0, 0] == 50
    totals = aggregate(dict(metrics=m, methods=["wls", "gn", "lm"], mask=mask))
    assert totals[0]["rmse"] == pytest.approx(np.sqrt(0.025))
    assert totals[-1]["rmse"] is None and totals[-1]["failure"] == 100
    assert totals[-1]["separation"] is None and totals[-1]["success"] == 0


def test_square_center_small_noise_linear_prediction():
    p = example()
    p.update(radius=0.12, step=0.02, sigma=0.0001)
    r = simulate(p, dict(default_options(p), index=1, n=3, trials=1000))
    assert r["theory"][1, 1] == pytest.approx(p["sigma"])
    np.testing.assert_allclose(r["metrics"]["rmse"][:, 0, 1, 1], p["sigma"], rtol=0.08)
