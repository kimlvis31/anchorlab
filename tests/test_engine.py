import numpy as np
import pytest
from anchorlab.engine import predict

A = np.array([[-0.25, -0.225, 0], [0.25, -0.225, 0], [0.25, 0.225, 0], [-0.25, 0.225, 0]])
POINTS = np.array([[0, 0], [0.25, 0], [0.5, 0], [0.8, 0.6], [1, 0], [3, 0]])
EXPECTED = [181 / 180, 1.27688525055, 4.76140999429, 20.2839271545, 37.998310136762, 1060.99883355]


def independent_cov(a, p, z, s):
    d = np.r_[p, z] - a
    u = d[:, :2] / np.linalg.norm(d, axis=1)[:, None]
    w = 1 / np.broadcast_to(s, len(a)) ** 2
    # Independent weighted nuisance-offset elimination, no differences/Cholesky.
    centered = u - np.sum(w[:, None] * u, axis=0) / np.sum(w)
    return np.linalg.inv(centered.T @ (w[:, None] * centered))


def test_V01_square_and_V02_rectangle_reference():
    square = A.copy()
    square[:, 1] = np.sign(square[:, 1]) * 0.25
    r = predict(square, [0, 0])
    assert r["gdop"] == pytest.approx(1, abs=1e-12)
    np.testing.assert_allclose(r["cov"], np.eye(2) * 0.001**2 / 2, atol=1e-20)
    r = predict(A, POINTS)
    np.testing.assert_allclose(r["gdop"], EXPECTED, rtol=1e-9, atol=1e-10)
    np.testing.assert_allclose(r["rmse"], r["gdop"] * 0.001, rtol=1e-12)


def test_V03_independent_information_reference_invariance_and_weights():
    s = np.array([0.001, 0.002, 0.0007, 0.003])
    expected = np.array([independent_cov(A, p, 0, s) for p in POINTS])
    for ref in range(4):
        r = predict(A, POINTS, sigma=s, reference=ref)
        np.testing.assert_allclose(r["cov"], expected, rtol=1e-9, atol=1e-18)
        np.testing.assert_allclose(r["gdop"], EXPECTED, rtol=1e-9)
    np.testing.assert_allclose(predict(A, POINTS, sigma=0.002)["rmse"], predict(A, POINTS)["rmse"] * 2)


def test_V04_rate_and_jacobian_finite_difference():
    p = np.array([0.8, 0.6])
    z = 0.13
    dist = np.linalg.norm(np.r_[p, z] - A, axis=1)
    r = predict(A, p, tag_z=z, rate=0.01, sigma=-1)
    np.testing.assert_allclose(r["cov"], independent_cov(A, p, z, 0.01 * dist), rtol=1e-10)
    d = np.r_[p, z] - A
    u = d[:, :2] / dist[:, None]
    h = u[1:] - u[0]

    def f(x):
        ds = np.linalg.norm(np.r_[x, z] - A, axis=1)
        return ds[1:] - ds[0]

    errors = []
    for step in [1e-3, 1e-4, 1e-5]:
        fd = np.column_stack(
            [(f(p + np.eye(2)[j] * step) - f(p - np.eye(2)[j] * step)) / (2 * step) for j in range(2)]
        )
        errors.append(np.max(np.abs(fd - h)))
    assert errors[1] < errors[0] / 50
    assert errors[2] < errors[1] / 30


def test_shapes_immutability_invalid_and_singular():
    before = A.copy()
    pts = POINTS.reshape(2, 3, 2)
    r = predict(A, pts)
    assert r["cov"].shape == (2, 3, 2, 2)
    assert predict(A, [0, 0])["rmse"].shape == ()
    assert predict(A, np.empty((0, 2)))["valid"].shape == (0,)
    np.testing.assert_array_equal(A, before)
    r = predict(A, A[0, :2])
    assert not r["valid"]
    assert r["reason"] == "coincident_anchor"
    assert np.isnan(r["rmse"])
    line = np.array([[-1, 0, 0], [0, 0, 0], [1, 0, 0]])
    r = predict(line, [2, 0])
    assert not r["valid"]
    assert r["reason"] == "rank_deficient"
    for kw in [{"sigma": 0}, {"sigma": [1, 2]}, {"rate": 0}, {"reference": 4}, {"tag_z": np.nan}]:
        with pytest.raises(ValueError):
            predict(A, [0, 0], **kw)
    with pytest.raises(ValueError):
        predict(A, [np.nan, 0])
