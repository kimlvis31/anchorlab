import json
import numpy as np
import pytest
from anchorlab.reversal import simulate, _geometry, _dop, _solve, _ANCHORS


@pytest.mark.parametrize(
    "angle,expected", [(0, 0.45508986), (30, 0.51753617), (40, 0.59477989), (44, None)]
)
def test_geometry(angle, expected):
    a, b, ra, rb = _geometry(angle)
    assert 0 < ra < rb
    assert rb == pytest.approx(1 / np.sqrt(2))
    assert _dop(b) == pytest.approx(1)
    assert _dop(a) > _dop(b)
    if expected is not None:
        assert ra == pytest.approx(expected, abs=1e-7)


@pytest.mark.parametrize("distribution", ["gaussian", "uniform"])
def test_seed_pairing_and_schema(distribution):
    a = simulate(30, 0.05, 128, 123, distribution)
    assert a == simulate(30, 0.05, 128, 123, distribution)
    assert a["delta"] == pytest.approx(a["rmse_a"] - a["rmse_b"])
    assert a["lo"] <= a["delta"] <= a["hi"]
    assert 0 <= a["neg_a"] <= 1 and 0 <= a["neg_b"] <= 1
    assert a["unresolved"] == 0
    json.dumps(a, allow_nan=False)


def test_noiseless_solver_and_no_input_mutation():
    truth = np.array([[0.4, 0.2], [0.7, 0.1], [0, 0]])
    observed = np.linalg.norm(truth[:, None, :] - _ANCHORS, axis=2)
    original = observed.copy()
    estimate, unresolved, _ = _solve(observed)
    np.testing.assert_allclose(estimate, truth, atol=1e-8)
    np.testing.assert_array_equal(observed, original)
    assert unresolved == 0


def test_linear_limit_and_nonlinear_reversal():
    small = simulate(30, 0.001, 4096, 20261230, "gaussian")
    assert small["rmse_a"] == pytest.approx(0.001 * _dop(_geometry(30.0)[0]), rel=0.04)
    assert small["rmse_b"] == pytest.approx(0.001, rel=0.04)
    nonlinear = simulate(30, 0.1, 2048, 20261230, "uniform")
    assert nonlinear["delta"] < 0
    assert nonlinear["neg_a"] == nonlinear["neg_b"] == 0
    assert nonlinear["unresolved"] == 0


def test_negative_observations_retained_and_cusp_certified():
    result = simulate(40, 0.16, 256, 44, "gaussian")
    assert result["neg_b"] > 0
    assert result["cusp_optima"] > 0
    assert np.isfinite(result["rmse_b"])


@pytest.mark.parametrize(
    "args",
    [
        (True, 0.1, 10, 1, "gaussian"),
        (45, 0.1, 10, 1, "gaussian"),
        (30, 0, 10, 1, "gaussian"),
        (30, np.nan, 10, 1, "gaussian"),
        (30, 0.1, 1, 1, "gaussian"),
        (30, 0.1, 10, -1, "gaussian"),
        (30, 0.1, 10, 1, "bad"),
    ],
)
def test_validation(args):
    with pytest.raises(ValueError):
        simulate(*args)
