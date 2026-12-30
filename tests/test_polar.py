import copy
import json
import numpy as np
import pytest
from anchorlab import model, engine
from anchorlab.polar import polar_profile, angular_stats


def project():
    p = model.example()
    for layout in p["layouts"]:
        for anchor, xy in zip(layout["anchors"], [(-0.5, -0.5), (0.5, -0.5), (0, 0.5), (0, -0.255)]):
            anchor.update(x=xy[0], y=xy[1])
    return p


@pytest.mark.parametrize("radius", [1.0, 30.0])
@pytest.mark.parametrize("noise", ["fixed", "per_anchor", "rate"])
def test_direct_engine_and_display_independence(radius, noise):
    p = project()
    p["noise"] = noise
    p["layouts"][0]["anchors"][0]["sigma"] = 0.002
    result = polar_profile(p, radius)
    assert result["radius_m"] == radius
    assert result["degrees"].shape == (3600,)
    assert result["degrees"][-1] == 359.9
    assert result["xy"].shape == (3600, 2)
    assert result["errors"] == ["", ""]
    np.testing.assert_array_equal(
        result["xy"][[0, 900, 1800, 2700]], [(radius, 0), (0, radius), (-radius, 0), (0, -radius)]
    )
    for i, layout in enumerate(result["layouts"]):
        a, kw = model.parameters(p, i)
        direct = engine.predict(a, result["xy"], **kw)
        for key in ("rmse", "gdop", "valid", "reason"):
            np.testing.assert_array_equal(layout[key], direct[key])
    altered = copy.deepcopy(p)
    altered.update(radius=0.001, step=100, exclude=[1000, 1000], log=True)
    repeated = polar_profile(altered, radius)
    np.testing.assert_array_equal(result["layouts"][0]["rmse"], repeated["layouts"][0]["rmse"])
    if radius == 30 and noise == "fixed":
        assert result["layouts"][0]["rmse"].max() == pytest.approx(11.2892265, rel=2e-6)


@pytest.mark.parametrize("radius", [True, np.bool_(False), 0, 0.0009, 100.1, np.nan, np.inf, "1", None])
def test_bad_radius(radius):
    with pytest.raises(ValueError):
        polar_profile(project(), radius)


def test_bad_layout_is_isolated():
    p = project()
    p["layouts"][0]["anchors"] = []
    result = polar_profile(p, 1)
    assert result["errors"][0]
    assert not result["layouts"][0]["valid"].any()
    assert np.isnan(result["layouts"][0]["rmse"]).all()
    assert result["errors"][1] == ""
    assert result["layouts"][1]["valid"].all()
    p["layouts"][0]["anchors"] = [{"enabled": True}] * 4
    assert polar_profile(p, 1)["errors"][0]


@pytest.mark.parametrize("degree", [0.0, 90.0, 37.3])
def test_coincidence(degree):
    p = project()
    t = np.deg2rad(degree)
    p["layouts"][0]["anchors"][0].update(x=float(np.cos(t)), y=float(np.sin(t)))
    # Small representational differences must not produce a valid near-zero LOS.
    p["layouts"][0]["anchors"][0]["x"] = np.nextafter(p["layouts"][0]["anchors"][0]["x"], np.inf)
    result = polar_profile(p, 1)["layouts"][0]
    index = round(degree * 10)
    assert not result["valid"][index]
    assert result["reason"][index] == "coincident_anchor"
    assert np.isnan(result["rmse"][index])


def test_collinear_singular():
    p = project()
    for anchor, x in zip(p["layouts"][0]["anchors"], [-0.4, -0.2, 0.2, 0.4]):
        anchor.update(x=x, y=0)
    result = polar_profile(p, 1)["layouts"][0]
    assert not result["valid"][0]
    assert not result["valid"][1800]
    assert result["reason"][0] == "rank_deficient"


def test_stats_invalid_gaps_and_stable_ties():
    values = np.array([np.nan, 2, 1, np.inf, 2 + 1e-12, 1 - 1e-12])
    s = angular_stats(values)
    assert s["valid"] == 4
    assert s["min_deg"] == 0.2
    assert s["max_deg"] == 0.1
    assert s["mean"] == pytest.approx(1.5)
    assert s["p95"] == pytest.approx(2)
    json.dumps(s, allow_nan=False)
    empty = angular_stats([np.nan, np.inf])
    assert empty == dict(valid=0, min=None, max=None, mean=None, p95=None, min_deg=None, max_deg=None)
    json.dumps(empty, allow_nan=False)
    with pytest.raises(ValueError):
        angular_stats([[1, 2]])
