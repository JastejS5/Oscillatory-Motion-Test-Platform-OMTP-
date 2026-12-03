"""End-to-end: DeviceLink + experiments against the simulated firmware/rig.

Physics in the fixture: m = 0.5 kg, k1 = 120, k2 = 80 N/m, c = 0.8 N s/m,
no Coulomb friction  ->  wn = 20 rad/s, zeta = 0.04, static gain 0.6.
"""

import math

import numpy as np
import pytest

from omtp import protocol as P
from omtp.analysis import OscillatorModel
from omtp.experiments import (
    FreeResponseExperiment,
    SineExperiment,
    StepExperiment,
    SweepExperiment,
)

WN, ZETA, G, M = 20.0, 0.04, 0.6, 0.5


def events(msgs, name):
    return [m for m in msgs if isinstance(m, P.Event) and m.name == name]


def replies(msgs, cmd):
    return [m for m in msgs if isinstance(m, P.Reply) and m.command == cmd]


def test_handshake_reads_config(harness):
    cfg = harness.link.config
    from omtp.config import read_config_h

    assert cfg.travel_limit_mm == pytest.approx(float(read_config_h()["TRAVEL_LIMIT_MM"]))  # from config.h
    assert cfg.stepper_driver == "SIMULATED"
    harness.advance(0.2)
    assert harness.link.buffer.total >= 190  # telemetry streaming at 1 kHz


def test_motion_requires_enable_and_zero(harness):
    harness.send("WD 0")
    msgs = harness.send("SINE 2 1")
    assert replies(msgs, "SINE")[0].reason == "DRIVER_DISABLED"
    harness.send("EN 1")
    msgs = harness.send("STEP 0 5")
    assert replies(msgs, "STEP")[0].reason == "ZERO_INVALID"
    msgs = harness.send("ZERO_MOTOR")
    assert replies(msgs, "ZERO_MOTOR")[0].ok


def test_clamps_are_reported(harness):
    harness.prepare()
    cfg = harness.link.config
    lim = cfg.travel_limit_mm
    msgs = harness.send(f"GOTO {lim + 30}")
    clamp = events(msgs, "CLAMP")[0]
    assert clamp.fields["reason"] == "TRAVEL_LIMIT" and clamp.get_float("applied") == pytest.approx(lim)
    harness.advance(lim / cfg.move_speed_mm_s + 1.5)
    assert harness.link.buffer.last()[2] == pytest.approx(lim)  # x_cmd
    harness.send("GOTO 0")
    harness.advance(lim / cfg.move_speed_mm_s + 1.5)
    msgs = harness.send("SINE 40 10")
    clamp = events(msgs, "CLAMP")[0]
    assert clamp.fields["reason"] == "MAX_ACCEL"
    assert clamp.get_float("applied") == pytest.approx(
        cfg.sine_limit_margin * cfg.max_accel_mm_s2 / (20 * math.pi) ** 2, rel=1e-3
    )
    harness.send("STOP")


def test_jog_stops_at_limit(harness):
    harness.prepare()
    cfg = harness.link.config
    harness.send("JOG +1")
    harness.advance(cfg.travel_limit_mm / cfg.jog_speed_mm_s + 0.7)
    msgs = harness.messages
    assert events(msgs, "LIMIT")
    assert harness.link.buffer.last()[2] == pytest.approx(cfg.travel_limit_mm)
    assert int(harness.link.buffer.last()[6]) & int(P.Flag.AT_TRAVEL_LIMIT)


def test_jog_release_holds(harness):
    harness.prepare()
    harness.send("JOG -1")
    harness.advance(0.5)
    harness.send("JOG 0")
    harness.advance(0.3)
    x1 = harness.link.buffer.last()[2]
    harness.advance(0.5)
    assert harness.link.buffer.last()[2] == x1
    assert -11.0 < x1 < -8.0
    assert int(harness.link.buffer.last()[5]) == P.MotionState.IDLE


def test_free_response_experiment(harness):
    harness.prepare()
    exp = FreeResponseExperiment(harness.link, mass_kg=M)
    exp.start()
    harness.send("SIM_PLUCK 8 0.8")
    harness.run_until(exp, 40.0)
    assert exp.done and exp.error is None, exp.status
    r = exp.result
    assert r.zeta == pytest.approx(ZETA, rel=0.05)
    assert r.wn == pytest.approx(WN, rel=0.01)
    assert r.k_eff == pytest.approx(200.0, rel=0.02)


def test_step_experiment(harness):
    harness.prepare()
    exp = StepExperiment(harness.link, 0.0, 3.0, mass_kg=M)
    for m in harness.messages:
        exp.on_message(m)
    exp.start()
    harness.run_until(exp, 5.0)
    harness.advance(0.2, exp)
    assert exp.armed
    exp.fire()
    harness.run_until(exp, 40.0)
    assert exp.done and exp.error is None, exp.status
    r = exp.result
    assert r.G == pytest.approx(G, rel=0.02)
    assert r.Td_peaks == pytest.approx(2 * math.pi / (WN * math.sqrt(1 - ZETA**2)), rel=0.01)
    assert r.k1 == pytest.approx(120.0, rel=0.06)
    assert r.k2 == pytest.approx(80.0, rel=0.06)
    # Req 6.3: flagged exactly when the wall's move takes longer than Tn/10
    assert r.ideal_step == (r.move_time <= 2 * math.pi / r.wn / 10)


def test_sine_experiment_auto(harness):
    harness.prepare()
    model = OscillatorModel(M, 120.0, 80.0, 0.8)
    f = 2.0
    exp = SineExperiment(harness.link, 4.0, f, model=model)
    exp.start()
    harness.run_until(exp, 60.0)
    assert exp.done and exp.error is None, exp.status
    r = exp.result
    assert r.ratio == pytest.approx(r.ratio_model, rel=0.02)
    # simulator sensor delay 0.4 ms vs PHASE_DELAY_S 0.5 ms -> < 0.1 deg residual at 2 Hz
    assert r.phase_deg == pytest.approx(r.phase_model_deg, abs=1.0)
    st = int(harness.link.buffer.last()[5])
    assert st == P.MotionState.IDLE
    assert harness.link.buffer.last()[2] == pytest.approx(0.0)  # back at motor zero


def test_sine_envelope_respects_limits(harness):
    harness.prepare()
    i0 = harness.link.buffer.total
    harness.send("SINE 50 6 3")  # clamped to the accel limit
    harness.advance(4.0)
    run = harness.link.buffer.range(i0)
    v = np.gradient(run.xcmd, run.t)
    from scipy.signal import savgol_filter

    vs = savgol_filter(run.xcmd, 15, 3, deriv=1, delta=1e-3)
    acc = savgol_filter(run.xcmd, 31, 3, deriv=2, delta=1e-3)
    cfg = harness.link.config
    assert np.max(np.abs(vs)) <= cfg.max_speed_mm_s * 1.01
    assert np.max(np.abs(acc[20:-20])) <= cfg.max_accel_mm_s2 * 1.02
    assert np.max(np.abs(run.xcmd)) <= cfg.travel_limit_mm
    assert abs(run.xcmd[-1]) < 1e-9  # finished at zero after 3 cycles
    assert v.size  # sanity


def test_stop_during_ramp_up_is_smooth(harness):
    harness.prepare()
    i0 = harness.link.buffer.total
    harness.send("SINE 5 2")
    harness.advance(0.6)  # inside the 1 s ramp-up
    harness.send("STOP")
    harness.advance(1.5)
    run = harness.link.buffer.range(i0)
    from scipy.signal import savgol_filter

    vs = savgol_filter(run.xcmd, 21, 3, deriv=1, delta=1e-3)
    dv = np.abs(np.diff(vs))
    assert np.max(dv) < 2.0  # no velocity jump (mm/s per sample)
    assert int(harness.link.buffer.last()[5]) == P.MotionState.IDLE


def test_estop_disables_and_invalidates_zero(harness):
    harness.prepare()
    harness.send("SINE 5 1")
    harness.advance(0.5)
    msgs = harness.send("ESTOP")
    assert replies(msgs, "ESTOP")[0].ok
    harness.advance(0.05)
    last = harness.link.buffer.last()
    assert int(last[4]) == 0 and int(last[5]) == P.MotionState.DISABLED
    assert int(last[6]) & int(P.Flag.MOTOR_ZERO_INVALID)


def test_sweep_builds_bode_points(harness):
    harness.prepare()
    model = OscillatorModel(M, 120.0, 80.0, 0.8)
    exp = SweepExperiment(harness.link, [1.0, 3.0, 5.0], 3.0, cart_amp_limit_mm=20.0, model=model)
    exp.start()
    harness.run_until(exp, 200.0)
    assert exp.done and exp.error is None, exp.status
    for pt in exp.result:
        assert pt.result is not None, pt
        assert pt.result.ratio == pytest.approx(pt.result.ratio_model, rel=0.03)
        assert pt.result.phase_deg == pytest.approx(pt.result.phase_model_deg, abs=2.0)


def test_shuttle_returns_to_zero(harness):
    from omtp.experiments import ShuttleExperiment

    harness.prepare()
    exp = ShuttleExperiment(harness.link, 20.0, 2)
    exp.start()
    harness.run_until(exp, 30.0)
    assert exp.done and exp.error is None, exp.status
    assert exp.moves_done == 4
    assert harness.link.buffer.last()[2] == pytest.approx(0.0)


def test_sine_fixed_run_time(harness):
    """'Fixed run time': the firmware runs round(run_s * f) full cycles, then ramps
    down by itself; the result comes from the last full-amplitude cycles."""
    harness.prepare()
    f, run_s = 2.0, 6.0
    exp = SineExperiment(harness.link, 3.0, f, run_s=run_s)
    assert exp.cycles == 12
    i0 = harness.link.buffer.total
    exp.start()
    harness.run_until(exp, 30.0)
    assert exp.done and exp.error is None, exp.status
    assert exp.result is not None and exp.result.ratio > 0
    run = harness.link.buffer.range(i0)
    steady = run.t[np.abs(run.xcmd) > 0.99 * 3.0]  # peaks at full amplitude
    full_amp_span = steady[-1] - steady[0]
    assert full_amp_span == pytest.approx(run_s, abs=1.0 / f)
    assert any(isinstance(m, P.Event) and m.name == "SINE_RAMP_DOWN" and m.fields.get("reason") == "CYCLES_DONE"
               for m in harness.messages)


def test_chirp_ramp_end_to_end(harness):
    """CHIRP through the simulated firmware: frequency ramps continuously, limits
    hold, the wall ends at zero, and the measured curve follows the model."""
    from scipy.signal import savgol_filter

    from omtp.experiments import ChirpExperiment

    harness.prepare()
    model = OscillatorModel(M, 120.0, 80.0, 0.8)  # fn 3.18 Hz, zeta 0.04
    cfg = harness.link.config
    i0 = harness.link.buffer.total
    exp = ChirpExperiment(harness.link, 20.0, 1.0, 6.0, 0.05, model=model)
    exp.start()
    harness.run_until(exp, 200.0)
    assert exp.done and exp.error is None, exp.status
    r = exp.result
    assert r.f[0] < 1.3 and r.f[-1] > 5.7
    off = (np.abs(r.f - model.fn) > 0.6)  # away from resonance
    assert np.median(np.abs(r.ratio[off] / r.model_ratio[off] - 1)) < 0.05
    assert np.median(np.abs(r.phase_deg[off] - r.model_phase_deg[off])) < 3.0
    assert r.f_peak == pytest.approx(model.fn, rel=0.05)
    run = harness.link.buffer.range(i0)
    vs = savgol_filter(run.xcmd, 15, 3, deriv=1, delta=1e-3)
    acc = savgol_filter(run.xcmd, 31, 3, deriv=2, delta=1e-3)
    assert np.max(np.abs(vs)) <= cfg.max_speed_mm_s * 1.01
    assert np.max(np.abs(acc[20:-20])) <= cfg.max_accel_mm_s2 * 1.02
    assert harness.link.buffer.last()[2] == pytest.approx(0.0)
    assert int(harness.link.buffer.last()[5]) == P.MotionState.IDLE


def test_chirp_stop_midway_keeps_partial_result(harness):
    from omtp.experiments import ChirpExperiment

    harness.prepare()
    exp = ChirpExperiment(harness.link, 10.0, 1.0, 8.0, 0.2)
    exp.start()
    harness.advance(15.0, exp)
    exp.stop()
    harness.run_until(exp, 30.0)
    assert exp.done and exp.result is not None
    assert exp.result.f[-1] < 8.0  # stopped before the top frequency
    assert any("Stopped before the end" in n for n in exp.result.notes)
    assert harness.link.buffer.last()[2] == pytest.approx(0.0)


def test_chirp_rejects_bad_requests(harness):
    harness.prepare()
    cfg = harness.link.config
    msgs = harness.send(f"CHIRP 5 1 4 {cfg.chirp_max_rate_hz_s * 2}")
    assert replies(msgs, "CHIRP")[0].reason == "OUT_OF_RANGE"
    msgs = harness.send("CHIRP 5 2 2 0.1")
    assert replies(msgs, "CHIRP")[0].reason == "BAD_ARGS"


def test_tof_sensor_mode(harness):
    """SENSOR TOF: x comes from the (simulated) VL6180X - 2 mm steps at 50 Hz with
    noise - and a free response still gives the natural frequency."""
    harness.prepare()
    harness.link.set_sensor_mode("tof")
    msgs = harness.drain()
    assert any(isinstance(m, P.Reply) and m.command == "SENSOR" and m.ok for m in msgs)
    assert harness.link.phase_delay_s == pytest.approx(harness.link.config.tof_phase_delay_s)
    harness.send("ZERO_SENSOR")
    harness.advance(0.5)
    run = harness.link.buffer.latest_seconds(0.4)
    steps = np.unique(np.round(np.diff(run.x), 6))
    assert set(np.abs(steps)) <= {0.0, 2.0, 4.0, 6.0}  # whole mm x scaling 2
    exp = FreeResponseExperiment(harness.link, mass_kg=M, threshold_mm=3.0)
    exp.smooth_samples = 10
    exp.start()
    harness.send("SIM_PLUCK 25 0.8")
    harness.run_until(exp, 40.0)
    assert exp.done and exp.error is None, exp.status
    assert exp.result.wn == pytest.approx(WN, rel=0.05)
    harness.link.set_sensor_mode("esp")
    msgs = harness.drain()
    assert any(isinstance(m, P.Reply) and m.command == "SENSOR" and m.fields.get("source") == "MOUSE" for m in msgs)
