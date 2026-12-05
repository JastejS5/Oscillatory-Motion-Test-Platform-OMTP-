"""Section 6 analysis methods against synthetic data with known answers."""

import math

import numpy as np
import pytest

from omtp.analysis import (
    OscillatorModel,
    SteadyStateDetector,
    analyze_free_response,
    analyze_sine,
    analyze_step_response,
    detect_release,
    fit_sinusoid,
    max_sine_amplitude,
    savgol_derivatives,
)
from omtp.analysis.sine_response import phase_delay_from_resonance, wrap_phase

Q = 44.64 / 4096  # AS5600 count [mm]
MODEL = OscillatorModel(m=0.5, k1=100.0, k2=100.0, c=1.0)  # wn = 20 rad/s, zeta = 0.05


def damped_release(t, x0, tr, model, offset=0.0):
    wn, z = model.wn, model.zeta
    wd = wn * math.sqrt(1 - z * z)
    x = np.full_like(t, x0)
    tt = t[t >= tr] - tr
    x[t >= tr] = x0 * np.exp(-z * wn * tt) * (np.cos(wd * tt) + z / math.sqrt(1 - z * z) * np.sin(wd * tt))
    return x + offset


def test_model_basics():
    assert MODEL.wn == pytest.approx(20.0)
    assert MODEL.zeta == pytest.approx(0.05)
    assert MODEL.static_gain == pytest.approx(0.5)
    mag, ph = MODEL.frequency_response(MODEL.fn)
    assert ph == pytest.approx(-90.0)  # Req 6.4: exactly -90 deg at wn


def test_free_response_exact():
    t = np.arange(0, 12, 1e-3)
    x = damped_release(t, 10.0, 0.5, MODEL, offset=3.0)
    r = analyze_free_response(t, x, mass_kg=0.5)
    assert r.zeta == pytest.approx(0.05, rel=2e-3)
    assert r.wn == pytest.approx(20.0, rel=2e-3)
    assert r.k_eff == pytest.approx(200.0, rel=5e-3)
    assert r.c == pytest.approx(1.0, rel=1e-2)
    assert r.t_release == pytest.approx(0.5, abs=0.02)


def test_free_response_quantized_sensor():
    t = np.arange(0, 12, 1e-3)
    x = np.round(damped_release(t, 10.0, 0.5, MODEL, offset=3.0) / Q) * Q
    r = analyze_free_response(t, x, mass_kg=0.5)  # default threshold 0.2 mm
    assert r.zeta == pytest.approx(0.05, rel=0.01)
    assert r.wn == pytest.approx(20.0, rel=0.005)
    assert r.r2_exponential > r.r2_linear  # viscous decay is exponential


def test_free_response_coulomb_estimate():
    model = OscillatorModel(m=0.5, k1=100.0, k2=100.0, c=0.0, fc=0.05)
    t = np.arange(0, 6, 1e-3)
    x_in = np.zeros_like(t)
    x = model.simulate(t, x_in, x0=8.0)
    r = analyze_free_response(t, x, mass_kg=0.5, t_release=0.0)
    # pure Coulomb: drop of 4 Fc / k per cycle = 1.0 mm
    assert r.drop_per_cycle_mm == pytest.approx(1.0, rel=0.05)
    assert r.fc_N == pytest.approx(0.05, rel=0.08)
    assert r.r2_linear > r.r2_exponential


def test_detect_release_negative_displacement():
    t = np.arange(0, 8, 1e-3)
    x = damped_release(t, -6.0, 1.2, MODEL)
    assert detect_release(t, x) == pytest.approx(1.2, abs=0.02)


def test_step_response():
    t = np.arange(0, 6, 1e-3)
    xin = np.clip((t - 1.0) * 300.0, 0, 5.0)  # fast ramp (ideal step)
    xc = np.round(xin * 40) / 40
    x = np.round(MODEL.simulate(t, xc) / Q) * Q
    r = analyze_step_response(t, x, xc, 0.0, 5.0, mass_kg=0.5)
    assert r.G == pytest.approx(0.5, rel=0.01)
    assert r.Td_peaks == pytest.approx(2 * math.pi / (20 * math.sqrt(1 - 0.05**2)), rel=0.01)
    assert r.wn == pytest.approx(20.0, rel=0.01)
    assert r.zeta == pytest.approx(0.05, rel=0.1)
    assert r.k1 == pytest.approx(100.0, rel=0.03)
    assert r.k2 == pytest.approx(100.0, rel=0.03)
    assert r.ideal_step is True
    assert r.rise_time is not None and r.settling_time is not None


def test_step_response_slow_move_is_flagged():
    t = np.arange(0, 6, 1e-3)
    xin = np.clip((t - 1.0) * 50.0, 0, 10.0)  # 200 ms move > Tn/10 = 31 ms
    x = MODEL.simulate(t, xin)
    r = analyze_step_response(t, x, xin, 0.0, 10.0, mass_kg=0.5)
    assert r.ideal_step is False
    assert any("not an ideal step" in w for w in r.warnings)


def test_step_response_downward():
    t = np.arange(0, 6, 1e-3)
    xin = 5.0 - np.clip((t - 1.0) * 300.0, 0, 8.0)  # 5 -> -3
    x = MODEL.simulate(t, xin, x0=2.5)
    r = analyze_step_response(t, x, xin, 5.0, -3.0, mass_kg=0.5)
    assert r.G == pytest.approx(0.5, rel=0.01)
    assert r.PO > 0


def test_step_response_log_decrement_matches_viscous_model():
    t = np.arange(0, 6, 1e-3)
    xin = np.clip((t - 1.0) * 300.0, 0, 5.0)
    x = MODEL.simulate(t, xin)
    for n in (2, 4, None):
        r = analyze_step_response(t, x, xin, 0.0, 5.0, mass_kg=0.5, decrement_peaks=n)
        assert r.zeta == r.zeta_dec == pytest.approx(0.05, rel=0.03)
        if n != 2:  # the friction fit needs 3+ peaks
            assert r.zeta_viscous == pytest.approx(0.05, rel=0.05)
        else:
            assert r.zeta_viscous is None
        if n:
            assert r.dec_n + 1 == n


def test_step_response_po_over_100_is_not_negative_damping():
    """A wall move that pumps the cart (PO > 100 %) used to give zeta < 0."""
    t = np.arange(0, 6, 1e-3)
    xin = np.clip((t - 1.0) * 5.0 / 0.16, 0, 5.0)  # 160 ms move ~ Tn/2: pumps the cart
    x = MODEL.simulate(t, xin)
    r = analyze_step_response(t, x, xin, 0.0, 5.0, mass_kg=0.5, damping="po")
    if r.PO >= 100:
        assert math.isnan(r.zeta_po) and any(">= 100 %" in w for w in r.warnings)
    r = analyze_step_response(t, x, xin, 0.0, 5.0, mass_kg=0.5)
    assert r.zeta == pytest.approx(0.05, rel=0.05)  # log decrement unaffected by the move


def test_sine_fit_and_phase_correction():
    f, amp, delay = 2.5, 5.0, 0.0005
    t = np.arange(0, 10, 1e-3)
    xc = np.round(amp * np.sin(2 * np.pi * f * t) * 40) / 40
    x = MODEL.simulate(t, xc)
    xd = np.round(np.interp(t - delay, t, x) / Q) * Q
    sel = t > 6
    r = analyze_sine(t[sel], xc[sel], xd[sel], f, phase_delay_s=delay, model=MODEL)
    assert r.ratio == pytest.approx(r.ratio_model, rel=0.005)
    assert r.phase_deg == pytest.approx(r.phase_model_deg, abs=0.3)
    assert r.phase_raw_deg < r.phase_deg  # the delay adds lag
    assert r.n_cycles == 9


def test_phase_delay_calibration():
    delay = 0.0004
    fn = MODEL.fn
    t = np.arange(0, 30, 1e-3)
    xc = 2.0 * np.sin(2 * np.pi * fn * t)
    x = MODEL.simulate(t, xc)
    xd = np.interp(t - delay, t, x)
    sel = t > 20
    r = analyze_sine(t[sel], xc[sel], xd[sel], fn)
    assert phase_delay_from_resonance(r.phase_raw_deg, fn) == pytest.approx(delay, abs=2e-5)


def test_fit_sinusoid_phase_convention():
    t = np.linspace(0, 2, 2001)
    fit = fit_sinusoid(t, 3.0 * np.sin(2 * np.pi * t + math.radians(-30)) + 1.0, 1.0)
    assert fit.amplitude == pytest.approx(3.0)
    assert fit.phase_deg == pytest.approx(-30.0)
    assert fit.offset == pytest.approx(1.0)


def test_wrap_phase():
    assert wrap_phase(-190.0) == pytest.approx(-190.0)
    assert wrap_phase(100.0) == pytest.approx(-260.0)
    assert wrap_phase(-300.0) == pytest.approx(60.0)
    assert wrap_phase(-180.0, -180.0) == pytest.approx(180.0)


def test_steady_state_detector():
    f = 2.0
    t = np.arange(0, 20, 1e-3)
    xc = 3.0 * np.sin(2 * np.pi * f * t)
    x = MODEL.simulate(t, xc)
    det = SteadyStateDetector(f)
    steady_at = None
    for t_end in np.arange(1.0, 20.0, 0.5):
        m = (t > t_end - det.window_s) & (t <= t_end)
        if det.update(t[m], xc[m], x[m]):
            steady_at = t_end
            break
    assert steady_at is not None
    assert steady_at > 2.0  # transient decays with time constant 1/(zeta wn) = 1 s


def test_max_sine_amplitude_matches_fw8():
    a, why = max_sine_amplitude(10.0, 50.0, 300.0, 2000.0, 0.96)
    assert why == "MAX_ACCEL"
    assert a == pytest.approx(0.96 * 2000 / (2 * math.pi * 10) ** 2)
    a, why = max_sine_amplitude(0.5, 50.0, 300.0, 2000.0, 0.96)
    assert why == "TRAVEL_LIMIT" and a == 50.0
    a, why = max_sine_amplitude(1.0, 50.0, 300.0, 2000.0, 0.96)  # speed binds only ~0.92-1.06 Hz
    assert why == "MAX_SPEED"


def test_savgol_derivatives():
    t = np.arange(0, 2, 1e-3)
    w = 2 * np.pi * 3
    x = np.round(4 * np.sin(w * t) / Q) * Q
    v, a = savgol_derivatives(t, x, window=31)
    core = slice(100, -100)
    assert np.max(np.abs(v[core] - 4 * w * np.cos(w * t[core]))) < 0.03 * 4 * w
    assert np.max(np.abs(a[core] + 4 * w * w * np.sin(w * t[core]))) < 0.15 * 4 * w * w


def test_steady_state_with_no_sensor_signal():
    """A flat x (sensor not moving / not connected) must still count as settled,
    so a sweep moves on instead of waiting for the time-out at every point."""
    f = 2.0
    t = np.arange(0, 6, 1e-3)
    xc = 3.0 * np.sin(2 * np.pi * f * t)
    x = np.zeros_like(t)
    det = SteadyStateDetector(f)
    hits = [det.update(t[(t > te - det.window_s) & (t <= te)], xc[(t > te - det.window_s) & (t <= te)],
                       x[(t > te - det.window_s) & (t <= te)]) for te in np.arange(1.0, 6.0, 0.5)]
    assert any(hits)


def test_chirp_analysis_matches_model_for_a_slow_ramp():
    from omtp.analysis import analyze_chirp
    from omtp.chirp import ChirpProfile

    model = OscillatorModel(m=0.6, k1=90.0, k2=90.0, c=0.7)  # fn 2.76 Hz, zeta 0.034
    ch = ChirpProfile(5.0, 0.8, 6.0, 0.02, 70, 450, 8000, 0.96)
    t = np.arange(0, ch.ramp_s + ch.sweep_s, 1e-3)
    fp = [ch.freq_phase(ti) for ti in t]
    env = np.where(t < ch.ramp_s, 0.5 * (1 - np.cos(np.pi * t / ch.ramp_s)), 1.0)
    xc = np.array([ch.amp(f) for f, _ in fp]) * env * np.sin(2 * np.pi * np.array([c for _, c in fp]))
    xc = np.round(xc * 40) / 40
    delay = 0.0015
    x = np.round(np.interp(t - delay, t, model.simulate(t, xc)) / Q) * Q
    state = np.where(t < ch.ramp_s, 6, 7)
    r = analyze_chirp(t, xc, x, state, phase_delay_s=delay, model=model)
    assert r.f[0] < 1.0 and r.f[-1] > 5.5
    assert np.median(np.abs(r.ratio / r.model_ratio - 1)) < 0.01
    assert np.median(np.abs(r.phase_deg - r.model_phase_deg)) < 1.0
    assert r.f_peak == pytest.approx(model.fn, rel=0.03)
    assert r.f_minus90 == pytest.approx(model.fn, rel=0.02)
