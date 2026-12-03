"""PC-mouse sensor mode: source, clock mapping, merging, end-to-end, smoothing, config.h."""

import math
import threading
import time

import numpy as np
import pytest

from omtp import protocol as P
from omtp.analysis import fit_sinusoid, moving_average
from omtp.config import FirmwareConfig, read_config_h
from omtp.link import DeviceLink
from omtp.pcmouse import ClockMapper, MergeSettings, PcMouseMerger, PcMouseSource, now
from omtp.simulator import RigSimulator
from omtp.transport import MOUSE_ONLY_PORT

SENSOR, DESK = 0x111, 0x222  # raw-input handles: sensor mouse, desk mouse


class FakeBackend:
    """Stands in for the Raw Input capture process."""

    def __init__(self):
        self.error = None
        self.batches = []

    def start(self):
        pass

    def stop(self):
        pass

    def push(self, t_complete, events):
        self.batches.append((t_complete, events))

    def read(self):
        out, self.batches = self.batches, []
        return out


class SineMouse(FakeBackend):
    """A sensor mouse moving the cart sinusoidally in real (QPC) time, plus a
    desk mouse moving at the same time (must be ignored)."""

    def __init__(self, amp_counts=300, f=2.0, rate=1000):
        super().__init__()
        self.amp, self.f, self.dt = amp_counts, f, 1.0 / rate
        self.t0 = now()
        self.t_last = self.t0
        self.pos = 0
        self.lock = threading.Lock()

    def read(self):
        with self.lock:
            t_end = now()
            events = []
            t = self.t_last
            while t + self.dt <= t_end:
                t += self.dt
                target = int(round(self.amp * math.sin(2 * math.pi * self.f * (t - self.t0))))
                d = target - self.pos
                if d:
                    events.append((t, SENSOR, 0, d))
                    events.append((t, DESK, 5, 7))  # someone moving the desk mouse
                    self.pos = target
            self.t_last = t
            return [(t, events)]


def test_source_filters_device_axis_and_zero():
    b = FakeBackend()
    src = PcMouseSource(b)
    src.start()
    src.set_device(SENSOR)
    b.push(1.0, [(0.1, SENSOR, 9, 5), (0.2, DESK, 0, 100), (0.3, SENSOR, 0, -2), (0.4, SENSOR, 3, 0)])
    src.drain()
    assert src.counts == 3
    assert list(src.counts_at(np.array([0.05, 0.1, 0.25, 0.35, 2.0]))) == [0, 5, 5, 3, 3]
    src.zero()
    assert src.counts == 0 and src.counts_at(np.array([2.0]))[0] == 0
    act = src.take_activity()
    assert act[DESK] == 100 and act[SENSOR] == 7
    assert src.complete_until == 1.0


def test_clock_mapper_takes_minimum_latency():
    cm = ClockMapper()
    for k in range(50):
        t_esp = k * 0.01
        latency = 0.002 + (0.004 if k % 3 else 0.0)  # USB jitter
        cm.feed(100.0 + t_esp + latency, t_esp)
    assert cm.offset == pytest.approx(100.002, abs=1e-9)
    cm.feed(300.0, 0.0)  # ESP32 rebooted -> new offset, old window dropped
    assert cm.offset == pytest.approx(300.0)


def test_merger_holds_rows_until_mouse_data_complete():
    b = FakeBackend()
    src = PcMouseSource(b)
    src.start()
    src.set_device(SENSOR)
    m = PcMouseMerger(src, MergeSettings(mm_per_count=0.1, direction=-1))
    flags = int(P.Flag.SENSOR_NOT_CONNECTED | P.Flag.MOTOR_ZERO_INVALID)
    rows = [(i, 1_000_000 + i * 1000, 0.0, 99.0, 1, 1, flags) for i in range(10)]  # t_esp 1.000..1.009 s
    m.feed(rows, t_recv=51.0095)  # offset = 50.0005 -> rows at PC time 51.0005..51.0095
    b.push(51.004, [(51.0030, SENSOR, 0, 4)])  # events known up to 51.004
    out = m.release(now_pc=51.005)
    assert [r[0] for r in out] == [0, 1, 2]  # 51.0005 .. 51.0025 <= 51.004 - 1 ms margin
    assert all(r[3] == 0.0 for r in out)
    b.push(51.02, [])
    out = m.release(now_pc=51.02)
    assert [r[0] for r in out] == list(range(3, 10))
    assert out[0][3] == pytest.approx(-0.4)  # 4 counts x 0.1 mm x direction -1
    assert out[0][6] == int(P.Flag.MOTOR_ZERO_INVALID)  # the ESP32's sensor flags are masked


def test_pc_mouse_mode_end_to_end_with_simulated_esp32():
    """Real-time simulator as the ESP32 + a sinusoidal 'PC mouse'; x in the
    telemetry must follow the PC mouse, x_cmd still comes from the ESP32."""
    link = DeviceLink()
    link.connect("SIMULATOR", transport=RigSimulator(realtime=True))
    try:
        mouse = SineMouse(amp_counts=300, f=2.0)
        src = PcMouseSource(mouse)
        src.start()
        src.set_device(SENSOR)
        link.set_sensor_mode("pc", src)
        assert link.phase_delay_s == pytest.approx(link.config.pc_mouse_phase_delay_s)
        time.sleep(2.5)
        run = link.buffer.latest_seconds(2.0)
        assert len(run) > 1500
        mm = 300 * link.config.mm_per_count * link.config.sensor_direction
        fit = fit_sinusoid(run.t, run.x, 2.0)
        assert fit.amplitude == pytest.approx(abs(mm), rel=0.03)
        assert fit.rms_residual < 0.05 * abs(mm)  # clean sine: merged without glitches
        assert np.all(run.xcmd == 0.0)  # wall not commanded
        link.set_sensor_mode("esp")
        assert link.phase_delay_s == pytest.approx(link.config.phase_delay_s)
    finally:
        link.disconnect()


def test_mouse_only_device_has_no_motor():
    link = DeviceLink()
    link.connect(MOUSE_ONLY_PORT)
    try:
        assert link.is_mouse_only and link.config.stepper_driver == "NONE"
        link.send("EN 1")
        time.sleep(0.3)
        msgs = link.poll_messages()
        rej = [m for m in msgs if isinstance(m, P.Reply) and m.command == "EN"]
        assert rej and not rej[0].ok and rej[0].reason == "NO_MOTOR"
        link.send("SENSOR TOF")  # no ESP32 -> no ToF either
        time.sleep(0.3)
        rej = [m for m in link.poll_messages() if isinstance(m, P.Reply) and m.command == "SENSOR"]
        assert rej and rej[0].reason == "TOF_NOT_FOUND"
        assert link.buffer.total > 100  # the telemetry clock still runs
    finally:
        link.disconnect()


@pytest.mark.parametrize("n", [2, 3, 4, 5, 10])
def test_moving_average_has_no_phase_shift(n):
    t = np.arange(0, 2, 1e-3)
    x = np.sin(2 * np.pi * 3 * t)
    y = moving_average(x, n)
    fx, fy = fit_sinusoid(t[50:-50], x[50:-50], 3.0), fit_sinusoid(t[50:-50], y[50:-50], 3.0)
    assert fy.phase_deg == pytest.approx(fx.phase_deg, abs=1e-6)
    assert fy.amplitude < fx.amplitude <= fy.amplitude * 1.01


def test_moving_average_basics():
    x = np.array([1.0, 1.0, 1.0, 1.0])
    assert np.allclose(moving_average(x, 3), x)  # constants unchanged, edges included
    z = np.arange(10.0)
    assert np.allclose(moving_average(z, 1), z)
    assert np.allclose(moving_average(z, 4)[2:-2], z[2:-2])  # linear ramps unchanged (zero phase)


def test_config_h_is_the_source_of_defaults():
    items = read_config_h()
    assert {"MOUSE_CPI", "MOUSE_AXIS", "SENSOR_DIRECTION", "PC_MOUSE_PHASE_DELAY_S"} <= set(items)
    cfg = FirmwareConfig.defaults()
    assert cfg.mouse_cpi == pytest.approx(float(items["MOUSE_CPI"]))
    assert cfg.mm_per_count == pytest.approx(25.4 / cfg.mouse_cpi)
    assert cfg.travel_limit_mm == pytest.approx(float(items["TRAVEL_LIMIT_MM"]))
