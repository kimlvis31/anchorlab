from copy import deepcopy
import numpy as np
import pytest
from anchorlab.model import example
from anchorlab.design import default_config, optimize, polygon, contains


def config(p):
    c = default_config(p)
    c.update(n=5, budget=8, draws=2)
    return c


def test_polygon_concave_boundaries_crossings():
    p = polygon([[0, 0], [2, 0], [2, 1], [1, 1], [1, 2], [0, 2]])
    assert contains(p, [[0, 0], [1, 1], [0.5, 1.5], [1.5, 1.5]]).tolist() == [True, True, True, False]
    with pytest.raises(ValueError):
        polygon([[0, 0], [2, 2], [0, 2], [2, 0]])


def test_deterministic_fixed_preserve_and_shared_mask():
    p = example()
    p["exclude"] = [2, 2]
    p["layouts"][0]["anchors"].append(dict(id="inactive", enabled=False, x=99, y=99, z=4, sigma=0.1))
    saved = deepcopy(p)
    c = config(p)
    c["fixed"] = ["A1"]
    c["xy_sigma"] = c["z_sigma"] = 0
    x = optimize(p, c)
    y = optimize(p, c)
    assert p == saved
    assert x["after"]["layout"]["anchors"][0] == p["layouts"][0]["anchors"][0]
    assert x["after"]["layout"]["anchors"][-1] == p["layouts"][0]["anchors"][-1]
    np.testing.assert_equal(x["after"]["rmse"], y["after"]["rmse"])
    np.testing.assert_allclose(x["after"]["install_rmse"], x["after"]["rmse"], equal_nan=True)
    assert x["before"]["stats"]["cells"] == x["after"]["stats"]["cells"] == int(x["mask"].sum())
    assert not x["mask"][2, 2]
    assert x["after"]["score"] <= x["before"]["score"]
    assert len(x["after"]["failures"]) == 4


def test_constraints_no_feasible_and_cancel():
    p = example()
    c = config(p)
    c["forbidden"] = [c["installation"]]
    with pytest.raises(ValueError, match="no feasible"):
        optimize(p, c)
    with pytest.raises(InterruptedError):
        optimize(p, config(p), cancelled=lambda: True)
    c = config(p)
    c["fixed"] = ["missing"]
    with pytest.raises(ValueError, match="fixed"):
        optimize(p, c)


@pytest.mark.parametrize("objective", ["mean", "p95", "max", "coverage", "robust"])
def test_objectives_any_active_count(objective):
    p = example()
    a = p["layouts"][0]["anchors"]
    a.append(dict(id="A5", x=0, y=0.7, z=0.3, enabled=True, sigma=0.002))
    c = config(p)
    c["objective"] = objective
    out = optimize(p, c)
    assert out["after"]["feasible"]
    assert len(out["after"]["failures"]) == 5
    assert out["after"]["stats"]["cells"] == 25
    assert 0 <= out["after"]["stats"]["coverage"] <= 100
    assert np.isfinite(out["after"]["score"])
    assert np.nanmean(out["after"]["install_rmse"]) >= np.nanmean(out["after"]["rmse"])


def test_three_anchor_robust_rejected_and_all_fixed_outside():
    p = example()
    p["layouts"][0]["anchors"].pop()
    c = config(p)
    c["objective"] = "robust"
    with pytest.raises(ValueError, match="4개"):
        optimize(p, c)
    c["objective"] = "mean"
    c["fixed"] = ["A1", "A2", "A3"]
    c["installation"] = [[1, 1], [2, 1], [2, 2], [1, 2]]
    with pytest.raises(ValueError, match="no feasible"):
        optimize(p, c)


def test_masked_exports_and_installation_full_covariance():
    from anchorlab.engine import predict

    p = example()
    p["exclude"] = [2, 2]
    p["noise"] = "per_anchor"
    for i, a in enumerate(p["layouts"][0]["anchors"]):
        a["sigma"] = 0.001 * (i + 1)
    c = config(p)
    c["fixed"] = [a["id"] for a in p["layouts"][0]["anchors"]]
    o = optimize(p, c)
    for name in ("before", "after"):
        for key in ("rmse", "install_rmse"):
            assert np.isnan(o[name][key][~o["mask"]]).all()
    x = np.array([[a[k] for k in ("x", "y", "z")] for a in p["layouts"][0]["anchors"]])
    q = np.array([o["axis"][0], o["axis"][0], 0.0])
    d = q - x
    r = np.linalg.norm(d, axis=1)
    u = d[:, :2] / r[:, None]
    H = u[1:] - u[0]
    sig = np.array([a["sigma"] for a in p["layouts"][0]["anchors"]])
    R = np.diag(sig[1:] ** 2) + sig[0] ** 2 * np.ones((3, 3))
    G = np.linalg.solve(H.T @ np.linalg.solve(R, H), H.T @ np.linalg.inv(R))
    errors = np.random.default_rng(c["seed"] + 193).normal(size=(c["draws"], 4, 3)) * [
        c["xy_sigma"],
        c["xy_sigma"],
        c["z_sigma"],
    ]
    delta = np.linalg.norm(d[None, :, :] - errors, axis=2) - r
    biases = (delta[:, 1:] - delta[:, 0, None]) @ G.T
    nominal = predict(x, q[:2], sigma=sig)["rmse"]
    expected = np.sqrt(nominal**2 + np.mean(np.sum(biases**2, axis=1)))
    assert o["before"]["install_rmse"][0, 0] == pytest.approx(expected)
