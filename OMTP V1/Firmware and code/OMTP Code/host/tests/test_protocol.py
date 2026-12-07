"""Protocol parsing, config handling and CSV round trip."""

import math

import numpy as np
import pytest

from omtp import protocol as P
from omtp.buffer import Run, TelemetryBuffer
from omtp.config import FirmwareConfig
from omtp.export import load_run_csv, save_run_csv


def test_parse_telemetry():
    m = P.parse_line("D,42,1234567,-12.3250,-11.9876,1,7,32")
    assert isinstance(m, P.Telemetry)
    assert (m.seq, m.t_us, m.xcmd, m.x, m.enabled, m.state, m.flags) == (42, 1234567, -12.325, -11.9876, 1, 7, 32)
    assert P.parse_telemetry("D,1,2,3") is None


def test_parse_replies_and_events():
    r = P.parse_line("OK STEP a=1.0000 b=-2.5000")
    assert isinstance(r, P.Reply) and r.ok and r.command == "STEP" and r.fields["b"] == "-2.5000"
    e = P.parse_line("ERR SINE OUT_OF_RANGE param=f min=0 max=20.0000")
    assert isinstance(e, P.Reply) and not e.ok and e.reason == "OUT_OF_RANGE" and e.fields["param"] == "f"
    ev = P.parse_line("EVT CLAMP param=amp requested=40.0000 applied=12.1000 reason=MAX_SPEED")
    assert isinstance(ev, P.Event) and ev.name == "CLAMP" and ev.get_float("applied") == pytest.approx(12.1)
    assert isinstance(P.parse_line("CFG MICROSTEPS 8"), P.ConfigItem)
    assert isinstance(P.parse_line("CFG_END"), P.ConfigEnd)
    rd = P.parse_line("READY OMTP 1.0.0 1")
    assert isinstance(rd, P.Ready) and rd.protocol == 1
    assert isinstance(P.parse_line("# hello"), P.Log)
    st = P.parse_line("STATUS state=1 enabled=1 zero_valid=0")
    assert isinstance(st, P.Status) and st.fields["zero_valid"] == "0"


def test_command_builders():
    assert P.cmd_jog(1) == "JOG +1"
    assert P.cmd_jog(-5) == "JOG -1"
    assert P.cmd_jog(0) == "JOG 0"
    assert P.cmd_step(0.0, 5.25) == "STEP 0 5.25"
    assert P.cmd_sine(3.0, 2.5) == "SINE 3 2.5"
    assert P.cmd_sine(3.0, 2.5, 10) == "SINE 3 2.5 10"
    assert P.cmd_enable(True) == "EN 1"


def test_flags_and_states():
    assert P.MotionState.name_of(7) == "SINE_STEADY"
    txt = P.describe_flags(int(P.Flag.SENSOR_SATURATED | P.Flag.MOTOR_ZERO_INVALID))
    assert txt == ["mouse report saturated (move slower or lower CPI)"]


def test_config_from_items_and_derived():
    cfg = FirmwareConfig.from_items({"MICROSTEPS": "16", "MOTOR_MM_PER_REV": "40.0", "FOO": "bar"})
    assert cfg.microsteps == 16
    assert cfg.steps_per_mm == pytest.approx(80.0)
    assert cfg.extra["FOO"] == "bar"
    d = FirmwareConfig.defaults()
    assert d.steps_per_mm == pytest.approx(d.motor_steps_per_rev * d.microsteps / d.motor_mm_per_rev)  # from config.h
    assert d.mm_per_count == pytest.approx(25.4 / d.mouse_cpi)
    assert d.max_motor_rpm == pytest.approx(d.max_speed_mm_s / d.motor_mm_per_rev * 60)
    assert d.clamp_position(1000) == d.travel_limit_mm
    a, why = d.max_sine_amplitude(10.0)
    assert why == "MAX_ACCEL" and a == pytest.approx(d.sine_limit_margin * d.max_accel_mm_s2 / (20 * math.pi) ** 2)


def test_buffer_wraps_and_counts_gaps():
    b = TelemetryBuffer(capacity=100)
    rows = [(i, i * 1000, 0.0, float(i), 1, 1, 0) for i in range(150) if i != 60]
    b.extend(rows[:50])
    b.extend(rows[50:])
    assert b.total == 149
    assert b.seq_gaps == 1
    last = b.latest(10)
    assert last.x[-1] == 149.0 and len(last) == 10
    assert b.lost_before(0)
    assert last.t[-1] == pytest.approx(0.149)


def test_csv_round_trip(tmp_path):
    n = 500
    run = Run(
        seq=np.arange(n),
        t=np.arange(n) * 1e-3 + 5.0,
        xcmd=np.linspace(0, 5, n),
        x=np.sin(np.arange(n) / 50),
        en=np.ones(n, dtype=np.int8),
        state=np.full(n, 5, dtype=np.int8),
        flags=np.zeros(n, dtype=np.int64),
    )
    cfg = FirmwareConfig.defaults()
    p = save_run_csv(tmp_path / "r.csv", run, "step", cfg, {"A_mm": 0.0, "B_mm": 5.0}, {"zeta": 0.05}, ["hello"])
    back = load_run_csv(p)
    assert back.kind == "step"
    assert back.params["B_mm"] == "5"
    assert back.results["zeta"] == "0.05"
    assert back.config.max_speed_mm_s == pytest.approx(cfg.max_speed_mm_s)
    assert np.allclose(back.run.x, run.x, atol=1e-4)
    assert np.allclose(back.run.t, run.t, atol=1e-6)
