import numpy as np
import pytest
from scipy.optimize import least_squares
from anchorlab.solvers import solve

A = np.array([[-0.25, -0.225, 0], [0.25, -0.225, 0], [0.25, 0.225, 0], [-0.25, 0.225, 0]])


def observations(a, p, z=0.0):
    d = np.linalg.norm(np.concatenate((p, np.full((len(p), 1), z)), axis=1)[:, None, :] - a, axis=2)
    return d[:, 1:] - d[:, 0, None]


@pytest.mark.parametrize("method", ["wls", "gn", "lm"])
def test_exact_same_point_and_immutability(method):
    truth = np.array([[0, 0], [0.1, 0.1], [0.4, 0.2], [1.0, 0.3]])
    obs = observations(A, truth)
    sig = np.full((len(truth), 4), 0.001)
    inputs = [a.copy() for a in (A, obs, sig, truth)]
    for a in (A, obs, sig, truth):
        a.setflags(write=False)
    xy, status, it = solve(A, 0, obs, sig, truth, method)
    np.testing.assert_allclose(xy, truth, atol=1e-12)
    assert np.all(status == "ok")
    assert np.all(it == 1)
    for before, after in zip(inputs, (A, obs, sig, truth)):
        np.testing.assert_array_equal(before, after)
    A.setflags(write=True)


@pytest.mark.parametrize("method", ["gn", "lm"])
def test_noiseless_convergence_from_fixed_start(method):
    truth = np.array([[0.1, 0.1], [0.3, 0.15], [0.5, 0.3], [1.0, 0.3], [3.0, 0.0]])
    xy, status, it = solve(
        A,
        0,
        observations(A, truth),
        np.full((len(truth), 4), 0.001),
        np.zeros_like(truth),
        method,
        max_iter=80,
    )
    assert np.all(status == "ok"), status
    np.testing.assert_allclose(xy, truth, rtol=1e-7, atol=1e-7)


@pytest.mark.parametrize("method", ["gn", "lm"])
def test_independent_scipy_heteroscedastic_3d(method):
    rng = np.random.default_rng(8320)
    a = np.r_[A, [[0.1, -0.1, 0.4]]]
    z = 0.13
    truth = rng.uniform(-0.15, 0.15, (24, 2))
    sig = np.tile([0.001, 0.002, 0.0008, 0.0015, 0.0012], (len(truth), 1))
    noise = rng.normal(size=sig.shape) * sig
    obs = observations(a, truth, z) + noise[:, 1:] - noise[:, 0, None]
    starts = np.zeros_like(truth)
    xy, status, _ = solve(a, z, obs, sig, starts, method, max_iter=80)
    assert np.all(status == "ok"), status
    expected = []
    for observation, s in zip(obs, sig):
        R = np.diag(s[1:] ** 2) + s[0] ** 2 * np.ones((len(a) - 1, len(a) - 1))
        L = np.linalg.cholesky(R)

        def f(x):
            d = np.linalg.norm(np.r_[x, z] - a, axis=1)
            return np.linalg.solve(L, d[1:] - d[0] - observation)

        fit = least_squares(f, [0, 0], method="trf", ftol=1e-12, xtol=1e-12, gtol=1e-10)
        assert fit.success
        expected.append(fit.x)
    np.testing.assert_allclose(xy, expected, atol=3e-8, rtol=1e-7)


def test_wls_matches_independent_one_step():
    truth = np.array([[0.1, 0.1], [0.5, 0.3]])
    start = np.array([[0.0, 0.0], [0.3, 0.2]])
    sig = np.tile([0.001, 0.003, 0.002, 0.0007], (2, 1))
    obs = observations(A, truth)
    xy, status, it = solve(A, 0, obs, sig, start, "wls")
    expected = []
    for p, o, s in zip(start, obs, sig):
        d = p - A[:, :2]
        r = np.linalg.norm(d, axis=1)
        u = d / r[:, None]
        H = u[1:] - u[0]
        L = np.linalg.cholesky(np.diag(s[1:] ** 2) + s[0] ** 2 * np.ones((3, 3)))
        residual = r[1:] - r[0] - o
        step = np.linalg.lstsq(np.linalg.solve(L, H), -np.linalg.solve(L, residual), rcond=None)[0]
        expected.append(p + step)
    np.testing.assert_allclose(xy, expected, atol=1e-13)
    assert np.all(status == "ok") and np.all(it == 1)


@pytest.mark.parametrize("method", ["wls", "gn", "lm"])
def test_degenerate_collision_invalid_rows_and_cancellation(method):
    line = np.array([[-1.0, 0, 0], [0, 0, 0], [1, 0, 0]])
    _, status, _ = solve(line, 0, [[0, 0]], [[0.001] * 3], [[2, 0]], method)
    assert status[0] == "rank_deficient"
    starts = np.array([A[0, :2], [np.nan, 0], [0, 0], [0, 0]])
    sig = np.full((4, 4), 0.001)
    sig[2, 0] = 0
    obs = np.zeros((4, 3))
    obs[3, 0] = np.inf
    _, status, _ = solve(A, 0, obs, sig, starts, method)
    assert list(status) == ["coincident_anchor", "nonfinite_input", "invalid_sigma", "nonfinite_input"]
    with pytest.raises(InterruptedError):
        solve(A, 0, [[0, 0, 0]], [[0.001] * 4], [[0, 0]], method, cancelled=lambda: True)
    calls = [0]

    def cancel():
        calls[0] += 1
        return calls[0] >= 3

    with pytest.raises(InterruptedError):
        solve(
            A,
            0,
            observations(A, np.array([[0.5, 0.2]])),
            [[0.001] * 4],
            [[0, 0]],
            method,
            cancelled=cancel,
        )


def test_iteration_limit_shapes_and_validation():
    _, status, it = solve(
        A, 0, observations(A, np.array([[1.0, 0.3]])), [[0.001] * 4], [[0, 0]], "gn", max_iter=1
    )
    assert status[0] == "max_iterations" and it[0] == 1
    x, s, i = solve(A, 0, np.empty((0, 3)), np.empty((0, 4)), np.empty((0, 2)), "lm")
    assert x.shape == (0, 2) and s.shape == (0,) and i.shape == (0,)
    with pytest.raises(ValueError):
        solve(A, 0, [[0, 0, 0]], [[0.001] * 4], [[0, 0]], "bad")
    with pytest.raises(ValueError):
        solve(A, 0, [[0, 0]], [[0.001] * 4], [[0, 0]], "gn")


@pytest.mark.parametrize("point", [[0.8, 0.6], [1e12, 7e11]])
def test_stable_range_difference_and_jacobian_against_decimal(point):
    from decimal import Decimal, localcontext
    from anchorlab.solvers import _evaluate

    with localcontext() as ctx:
        ctx.prec = 70
        aa = [[Decimal(str(v)) for v in row] for row in A]
        p = [Decimal(str(v)) for v in point]
        distances = [sum((p[k] - row[k]) ** 2 for k in (0, 1)).sqrt() for row in aa]
        expected = [distances[i] - distances[0] for i in range(1, 4)]
        derivatives = [
            [(p[k] - aa[i][k]) / distances[i] - (p[k] - aa[0][k]) / distances[0] for k in (0, 1)]
            for i in range(1, 4)
        ]
    residual, j, collision = _evaluate(A, 0, np.array([point]), np.zeros((1, 3)), np.eye(3)[None])
    assert not collision[0]
    np.testing.assert_allclose(residual[0], np.array(expected, float), rtol=2e-15, atol=1e-16)
    np.testing.assert_allclose(j[0], np.array(derivatives, float), rtol=3e-14, atol=1e-28)


@pytest.mark.parametrize("method", ["wls", "gn", "lm"])
def test_far_initial_point_is_locally_ill_conditioned_and_preserved(method):
    from anchorlab.solvers import _evaluate

    start = np.array([[1e15, 7e14]])
    difference, _, _ = _evaluate(A, 0, start, np.zeros((1, 3)), np.eye(3)[None])
    x, status, it = solve(A, 0, difference, np.full((1, 4), 0.001), start, method)
    assert status[0] in ("rank_deficient", "ill_conditioned")
    np.testing.assert_array_equal(x, start)
    assert it[0] == 1
