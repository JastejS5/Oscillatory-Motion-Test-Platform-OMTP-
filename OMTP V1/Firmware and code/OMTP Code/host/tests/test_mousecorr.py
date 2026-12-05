"""Mouse direction-bias correction (mousecorr.py)."""

import numpy as np
import pytest

from omtp.mousecorr import DirectionalCorrector, estimate_direction_bias, path_length


def biased_mouse(x_true, b):
    """What a mouse with direction bias b reports: +moves x(1-b), -moves x(1+b)."""
    d = np.diff(x_true, prepend=x_true[0])
    return x_true[0] + np.cumsum(d - b * np.abs(d))


def test_corrector_adds_beta_times_path():
    x = np.array([0.0, 1.0, 3.0, 2.0, 2.5])
    c = DirectionalCorrector(beta=0.1)
    out = c.apply(x)
    assert np.allclose(out, x + 0.1 * np.array([0.0, 1.0, 3.0, 4.0, 4.5]))
    assert c.path_mm == pytest.approx(4.5)


def test_corrector_streaming_equals_one_batch():
    rng = np.random.default_rng(1)
    x = np.cumsum(rng.normal(0, 0.05, 3000))
    whole = DirectionalCorrector(0.03).apply(x)
    c = DirectionalCorrector(0.03)
    parts = np.concatenate([c.apply(x[i : i + 137]) for i in range(0, len(x), 137)])
    assert np.allclose(parts, whole)


def test_corrector_reset_and_jump_restart_the_path():
    c = DirectionalCorrector(0.1)
    c.apply(np.array([0.0, 2.0, 4.0]))
    c.reset()  # e.g. the sensor was zeroed
    assert np.allclose(c.apply(np.array([0.0, 1.0])), [0.0, 1.1])
    # a jump of more than JUMP_MM (zero / sensor switch) is not motion
    p = path_length(np.array([0.0, 1.0, 50.0, 51.0]))
    assert np.allclose(p, [0.0, 1.0, 0.0, 1.0])


def test_corrector_undoes_a_biased_mouse():
    t = np.arange(0, 20, 0.001)
    x_true = 10 * np.sin(2 * np.pi * 3 * t)
    meas = biased_mouse(x_true, 0.04)
    assert meas[-1] - meas[0] < -40  # creeps ~ -0.04 x 2.4 m
    out = DirectionalCorrector(0.04).apply(meas)
    assert np.max(np.abs(out - x_true)) < 0.5  # second-order (b^2) residue only


def test_estimate_recovers_bias():
    t = np.arange(0, 20, 0.001)
    x_true = 8 * np.sin(2 * np.pi * 2.7 * t) + 0.02 * np.random.default_rng(2).normal(size=len(t))
    for b in (-0.06, 0.0, 0.025):
        est = estimate_direction_bias(t, biased_mouse(x_true, b))
        assert est.beta_delta == pytest.approx(b, abs=2e-3)
        assert est.travel_mm > 1500


def test_estimate_needs_travel():
    t = np.arange(0, 5, 0.001)
    with pytest.raises(ValueError, match="travelled only"):
        estimate_direction_bias(t, 1.0 * np.sin(2 * np.pi * t))
