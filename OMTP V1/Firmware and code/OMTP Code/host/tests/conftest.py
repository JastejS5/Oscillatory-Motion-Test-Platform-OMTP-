import sys
import time
from pathlib import Path

import pytest

HOST = Path(__file__).resolve().parents[1]
if str(HOST) not in sys.path:
    sys.path.insert(0, str(HOST))

from omtp.link import DeviceLink  # noqa: E402
from omtp.simulator import RigPhysics, RigSimulator  # noqa: E402


class SimHarness:
    """DeviceLink connected to a RigSimulator that advances only when told to
    (much faster than real time, deterministic)."""

    def __init__(self, physics: RigPhysics | None = None):
        self.sim = RigSimulator(physics=physics, realtime=False)
        self.link = DeviceLink()
        self.link.connect("SIMULATOR", transport=self.sim, heartbeat=False)
        self.messages: list = []

    def drain(self) -> list:
        # wait until the reader thread has consumed everything the simulator wrote
        for _ in range(2000):
            with self.sim._lock:
                empty = len(self.sim._out) == 0
            if empty:
                break
            time.sleep(0.001)
        time.sleep(0.003)
        msgs = self.link.poll_messages()
        self.messages.extend(msgs)
        return msgs

    def send(self, line: str) -> list:
        self.link.send(line)
        return self.drain()

    def advance(self, seconds: float, exp=None, step: float = 0.05) -> None:
        t = 0.0
        while t < seconds - 1e-9:
            self.sim.advance(step)
            t += step
            msgs = self.drain()
            if exp is not None:
                for m in msgs:
                    exp.on_message(m)
                exp.poll()
                if exp.done:
                    return

    def run_until(self, exp, timeout_s: float, step: float = 0.05) -> None:
        t = 0.0
        while not exp.done and t < timeout_s:
            self.sim.advance(step)
            t += step
            for m in self.drain():
                exp.on_message(m)
            exp.poll()

    def prepare(self) -> None:
        """Enable the driver and set the motor and sensor zero."""
        self.send("WD 0")
        self.send("EN 1")
        self.advance(0.1)
        self.send("ZERO_MOTOR")
        self.send("ZERO_SENSOR")
        self.advance(0.2)

    def close(self) -> None:
        self.link.disconnect()


@pytest.fixture
def harness():
    h = SimHarness(RigPhysics(m=0.5, k1=120.0, k2=80.0, c=0.8, fc=0.0, sensor_delay_s=0.0004))
    yield h
    h.close()
