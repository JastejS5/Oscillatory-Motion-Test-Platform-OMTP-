"""DeviceLink: one connection to an OMTP device (real ESP32 or the simulator).

* A reader thread splits the byte stream into lines, puts telemetry into the
  TelemetryBuffer and every other message into `messages` (a queue the UI or
  a test drains with `poll_messages()`).
* A heartbeat thread sends PING every 250 ms (FW-17 host watchdog).
* `connect()` performs the handshake of docs/PROTOCOL.md section 3 and returns
  the FirmwareConfig the firmware reported (FW-16).
* Sensor mode: "esp" (x from the ESP32's USB mouse, default), "tof" (x from the
  ESP32's VL6180X time-of-flight sensor - no contact, less precise) or "pc" (x
  from a mouse on the PC, merged onto the ESP32 clock by pcmouse.PcMouseMerger;
  the ESP32 then only drives the stepper).
* Mouse direction: `reverse_mouse` flips the sign of x in both mouse modes, on
  top of SENSOR_DIRECTION from config.h (a run-time swap for a mouse mounted
  the other way round; the ToF sensor is not affected - see TOF_DIRECTION).
  The firmware uses x only for telemetry, so this is host-side only.
* Mouse direction bias: `mouse_bias` (beta) corrects a mouse that reads one
  direction short, which makes x creep during oscillation (mousecorr.py). The
  path is restarted at each sensor zero, sensor switch or direction swap.
"""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass

from . import protocol as P
from .buffer import TelemetryBuffer
from .config import FirmwareConfig
from .mousecorr import DirectionalCorrector
from .transport import MOUSE_ONLY_PORT, SIM_PORT, SerialTransport, Transport


@dataclass
class Sent:
    line: str


@dataclass
class LinkLost:
    reason: str


@dataclass
class Connected:
    port: str
    config: FirmwareConfig


class DeviceLink:
    HEARTBEAT_S = 0.25

    def __init__(self, buffer: TelemetryBuffer | None = None):
        self.buffer = buffer or TelemetryBuffer()
        self.messages: queue.Queue = queue.Queue()
        self.transport: Transport | None = None
        self.config: FirmwareConfig | None = None
        self.port = ""
        self.last_status: dict[str, str] = {}
        self.rx_samples = 0
        self.rx_lines = 0
        self._stop = threading.Event()
        self._write_lock = threading.Lock()
        self._cfg_items: dict[str, str] = {}
        self._cfg_pending: dict[str, str] = {}
        self._cfg_event = threading.Event()
        self._reader: threading.Thread | None = None
        self._heartbeat: threading.Thread | None = None
        self._connected = False
        # sensor mode
        self.sensor_mode = "esp"
        self.pc_mouse = None  # pcmouse.PcMouseSource
        self._merger = None  # pcmouse.PcMouseMerger
        self._merger_lock = threading.Lock()
        self._reverse_mouse = False
        self._corrector = DirectionalCorrector()

    # ------------------------------------------------------------------
    #  Sensor mode
    # ------------------------------------------------------------------
    @property
    def phase_delay_s(self) -> float:
        """Delay correction for the active sensor (Req. 6.4)."""
        if self.config is None:
            return 0.0
        if self.sensor_mode == "pc":
            return self.config.pc_mouse_phase_delay_s
        if self.sensor_mode == "tof":
            return self.config.tof_phase_delay_s
        return self.config.phase_delay_s

    def set_sensor_mode(self, mode: str, source=None) -> None:
        """'esp' (mouse on the ESP32), 'tof' (VL6180X on the ESP32) or 'pc'.
        For 'pc' pass a started pcmouse.PcMouseSource. For 'esp'/'tof' the
        firmware is told which sensor feeds x (SENSOR MOUSE|TOF); its reply
        (OK / ERR SENSOR TOF_NOT_FOUND) arrives in `messages`."""
        from .pcmouse import MergeSettings, PcMouseMerger

        with self._merger_lock:
            flushed = self._merger.flush() if self._merger is not None else []
            if mode == "pc":
                if source is None:
                    raise ValueError("PC sensor mode needs a PcMouseSource")
                self.pc_mouse = source
                cfg = self.config
                if cfg is not None:
                    source.axis = cfg.mouse_axis
                    settings = MergeSettings(mm_per_count=cfg.mm_per_count, direction=cfg.sensor_direction)
                else:
                    settings = MergeSettings(mm_per_count=25.4 / 800.0)
                self._merger = PcMouseMerger(source, settings)
            else:
                self._merger = None
            self.sensor_mode = mode
            self._corrector.reset()
        if flushed:
            self.buffer.extend(self._orient(flushed, "pc"))
        if self.connected:
            self.send(P.cmd_sensor("TOF" if mode == "tof" else "MOUSE"))

    @property
    def reverse_mouse(self) -> bool:
        return self._reverse_mouse

    @reverse_mouse.setter
    def reverse_mouse(self, on: bool) -> None:
        if bool(on) != self._reverse_mouse:
            self._reverse_mouse = bool(on)
            self._corrector.reset()  # x changes sign: not motion

    @property
    def mouse_bias(self) -> float:
        """Direction-bias correction beta (fraction; 0.01 = 1 mm per metre travelled)."""
        return self._corrector.beta

    @mouse_bias.setter
    def mouse_bias(self, beta: float) -> None:
        self._corrector.beta = float(beta)

    @property
    def mouse_path_mm(self) -> float:
        """Path length the cart has travelled since the last sensor zero (mouse modes)."""
        return self._corrector.path_mm

    def _orient(self, rows: list[tuple], mode: str) -> list[tuple]:
        """Mouse modes: the 'reverse mouse direction' switch, then the
        direction-bias correction, applied to x (row[3])."""
        if mode not in ("esp", "pc") or not rows:
            return rows
        sign = -1.0 if self._reverse_mouse else 1.0
        raw = [sign * r[3] for r in rows]
        xs = self._corrector.apply(raw)
        # 8-tuples: x corrected, x_raw before the bias correction (TW-D2)
        return [(r[0], r[1], r[2], float(x), r[4], r[5], r[6], xr) for r, x, xr in zip(rows, xs, raw)]

    def _orient_split(self, rows: list[tuple], mode: str, zero_at: list[int]) -> list[tuple]:
        """_orient, restarting the path where the firmware replied OK ZERO_SENSOR
        (also when that reply ends the chunk and the zeroed rows come later)."""
        out: list[tuple] = []
        start = 0
        for i in zero_at:
            out.extend(self._orient(rows[start:i], mode))
            self._corrector.reset()
            start = i
        out.extend(self._orient(rows[start:], mode))
        return out

    def zero_sensor(self) -> None:
        """FW-13 in either mode."""
        if self.sensor_mode == "pc" and self.pc_mouse is not None:
            self.pc_mouse.zero()
            self._corrector.reset()  # the ESP32's OK ZERO_SENSOR does not order the PC mouse rows
        self.send(P.CMD_ZERO_SENSOR)

    # ------------------------------------------------------------------
    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def is_simulator(self) -> bool:
        return self.port == SIM_PORT

    @property
    def is_mouse_only(self) -> bool:
        return self.port == MOUSE_ONLY_PORT

    @property
    def simulator(self):
        from .simulator import RigSimulator

        return self.transport if isinstance(self.transport, RigSimulator) else None

    def connect(
        self,
        port: str,
        baud: int = 921600,
        timeout: float = 4.0,
        transport: Transport | None = None,
        heartbeat: bool = True,
    ) -> FirmwareConfig:
        """Open the port, read the configuration and start streaming."""
        if self._connected:
            self.disconnect()
        if transport is None:
            if port in (SIM_PORT, MOUSE_ONLY_PORT):
                from .simulator import RigSimulator

                transport = RigSimulator(motor_present=(port == SIM_PORT))
            else:
                transport = SerialTransport(port, baud)
        self.transport = transport
        self.port = port
        self._stop.clear()
        self._cfg_event.clear()
        self.buffer.clear()
        self._corrector.reset()
        self._reader = threading.Thread(target=self._read_loop, name="omtp-reader", daemon=True)
        self._reader.start()

        self._connected = True
        try:
            self.send(P.cmd_stream(False), log=False)
            deadline = time.monotonic() + timeout
            # ask twice: the first request may be swallowed if the ESP32 is still booting
            while not self._cfg_event.is_set() and time.monotonic() < deadline:
                self.send(P.CMD_GET_CONFIG, log=False)
                self._cfg_event.wait(min(1.5, max(0.05, deadline - time.monotonic())))
            if not self._cfg_event.is_set():
                raise ConnectionError(
                    f"No OMTP firmware answered on {port} (check the port, the 921600 baud setting "
                    "and that the OMTP firmware is uploaded)."
                )
            self.config = FirmwareConfig.from_items(self._cfg_items)
            if self.config.protocol_version != P.PROTOCOL_VERSION:
                self.messages.put(
                    P.Log(
                        f"WARNING: firmware protocol {self.config.protocol_version} != host protocol "
                        f"{P.PROTOCOL_VERSION}; update the firmware or the host software."
                    )
                )
            self.send(P.CMD_STATUS, log=False)
            self.send(P.cmd_stream(True), log=False)
        except Exception:
            self._teardown()
            raise
        if heartbeat:
            self._heartbeat = threading.Thread(target=self._heartbeat_loop, name="omtp-heartbeat", daemon=True)
            self._heartbeat.start()
        self.messages.put(Connected(port=port, config=self.config))
        return self.config

    def disconnect(self) -> None:
        if self._connected and self.transport is not None:
            try:
                self.send(P.CMD_STOP, log=False)  # never leave the wall moving unattended
                self.send(P.cmd_stream(False), log=False)
                time.sleep(0.05)
            except Exception:
                pass
        self._teardown()

    def _teardown(self) -> None:
        self._connected = False
        self._stop.set()
        if self.transport is not None:
            try:
                self.transport.close()
            except Exception:
                pass
        for th in (self._reader, self._heartbeat):
            if th is not None and th is not threading.current_thread():
                th.join(timeout=1.0)
        self._reader = None
        self._heartbeat = None
        self.transport = None

    # ------------------------------------------------------------------
    def send(self, line: str, log: bool = True) -> None:
        if self.transport is None:
            raise ConnectionError("not connected")
        with self._write_lock:
            try:
                self.transport.write((line + "\n").encode("ascii"))
            except Exception as exc:
                self._lost(f"write failed: {exc}")
                raise ConnectionError(str(exc)) from exc
        if log and line != P.CMD_PING:
            self.messages.put(Sent(line))

    def request_config(self, timeout: float = 2.0) -> FirmwareConfig | None:
        self._cfg_event.clear()
        self.send(P.CMD_GET_CONFIG, log=False)
        if self._cfg_event.wait(timeout):
            self.config = FirmwareConfig.from_items(self._cfg_items)
            return self.config
        return None

    def poll_messages(self, limit: int = 10_000) -> list:
        out = []
        try:
            while len(out) < limit:
                out.append(self.messages.get_nowait())
        except queue.Empty:
            pass
        return out

    # ------------------------------------------------------------------
    def _lost(self, reason: str) -> None:
        if self._connected:
            self._connected = False
            self.messages.put(LinkLost(reason))
        self._stop.set()

    def _heartbeat_loop(self) -> None:
        while not self._stop.wait(self.HEARTBEAT_S):
            try:
                self.send(P.CMD_PING, log=False)
            except Exception:
                return

    def _read_loop(self) -> None:
        pending = bytearray()
        tr = self.transport
        while not self._stop.is_set():
            try:
                data = tr.read(1 << 16)
            except Exception as exc:  # USB unplugged, port closed ...
                if not self._stop.is_set():
                    self._lost(f"read failed: {exc}")
                return
            if not data:
                continue
            pending.extend(data)
            if b"\n" not in data:
                continue
            *lines, rest = pending.split(b"\n")
            pending = bytearray(rest)
            rows = []
            zero_at: list[int] = []  # row indices at which the firmware zeroed the sensor
            for raw in lines:
                line = raw.decode("ascii", "replace").strip()
                if not line:
                    continue
                self.rx_lines += 1
                if line.startswith("D,"):
                    tup = P.parse_telemetry(line)
                    if tup is not None:
                        rows.append(tup)
                    continue
                msg = P.parse_line(line)
                if isinstance(msg, P.ConfigBegin):
                    self._cfg_pending = {}
                    continue
                if isinstance(msg, P.ConfigItem):
                    self._cfg_pending[msg.key] = msg.value
                    continue
                if isinstance(msg, P.ConfigEnd):
                    self._cfg_items = dict(self._cfg_pending)
                    self._cfg_event.set()
                    continue
                if isinstance(msg, P.Status):
                    self.last_status = msg.fields
                if isinstance(msg, P.Reply) and msg.ok and msg.command == "ZERO_SENSOR":
                    zero_at.append(len(rows))
                self.messages.put(msg)
            mode = self.sensor_mode
            merger = self._merger
            if merger is not None:
                from .pcmouse import now as qpc_now

                with self._merger_lock:
                    if merger is self._merger:
                        t = qpc_now()
                        merger.feed(rows, t)
                        rows = merger.release(t)
            if merger is not None:
                rows = self._orient(rows, "pc")
            else:
                rows = self._orient_split(rows, mode, zero_at)
            if rows:
                self.buffer.extend(rows)
                self.rx_samples += len(rows)
