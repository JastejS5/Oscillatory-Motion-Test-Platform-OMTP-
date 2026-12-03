"""PC mouse as the cart sensor ("PC mouse" sensor mode, Windows only).

The capture code follows the user's mouse_y_sensor.py: raw, relative mouse
counts from the Windows Raw Input API (unaffected by pointer acceleration or
screen edges), received in a separate high-priority process so GUI redraws can
never delay the timestamps, each report stamped with QueryPerformanceCounter.

On top of that this module
  * sends a heartbeat with every batch so the host knows the events are
    complete up to a given instant (a mouse sends nothing while still),
  * keeps a per-device cumulative count of the chosen axis,
  * maps PC time onto the ESP32's telemetry clock (ClockMapper) and replaces x
    in the telemetry stream with the mouse position at each sample's instant
    (PcMouseMerger). x_cmd, state and flags still come from the ESP32, which in
    this mode only drives the stepper.

Units: counts -> mm with MOUSE_CPI, MOUSE_AXIS and SENSOR_DIRECTION from the
firmware's config.h (same values as when the mouse is on the ESP32).
"""

from __future__ import annotations

import collections
import ctypes
import multiprocessing as mp
import sys
import threading
from dataclasses import dataclass

import numpy as np

from . import protocol as P

IS_WINDOWS = sys.platform == "win32"

# --------------------------------------------------------------------------
#  Win32 bindings (from mouse_y_sensor.py)
# --------------------------------------------------------------------------
if IS_WINDOWS:
    from ctypes import wintypes as wt

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

    WM_INPUT = 0x00FF
    WM_QUIT = 0x0012
    RID_INPUT = 0x10000003
    RIM_TYPEMOUSE = 0
    RIDEV_INPUTSINK = 0x00000100
    RIDI_DEVICENAME = 0x20000007
    MOUSE_MOVE_ABSOLUTE = 0x01
    HWND_MESSAGE = wt.HWND(-3)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wt.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wt.HINSTANCE),
            ("hIcon", wt.HICON),
            ("hCursor", wt.HANDLE),
            ("hbrBackground", wt.HBRUSH),
            ("lpszMenuName", wt.LPCWSTR),
            ("lpszClassName", wt.LPCWSTR),
        ]

    class RAWINPUTDEVICE(ctypes.Structure):
        _fields_ = [
            ("usUsagePage", wt.USHORT),
            ("usUsage", wt.USHORT),
            ("dwFlags", wt.DWORD),
            ("hwndTarget", wt.HWND),
        ]

    class RAWINPUTDEVICELIST(ctypes.Structure):
        _fields_ = [("hDevice", wt.HANDLE), ("dwType", wt.DWORD)]

    class RAWINPUTHEADER(ctypes.Structure):
        _fields_ = [
            ("dwType", wt.DWORD),
            ("dwSize", wt.DWORD),
            ("hDevice", wt.HANDLE),
            ("wParam", wt.WPARAM),
        ]

    class _BTNS(ctypes.Structure):
        _fields_ = [("usButtonFlags", wt.USHORT), ("usButtonData", wt.USHORT)]

    class _BTNU(ctypes.Union):
        _fields_ = [("ulButtons", wt.ULONG), ("s", _BTNS)]

    class RAWMOUSE(ctypes.Structure):
        _fields_ = [
            ("usFlags", wt.USHORT),
            ("u", _BTNU),
            ("ulRawButtons", wt.ULONG),
            ("lLastX", wt.LONG),
            ("lLastY", wt.LONG),
            ("ulExtraInformation", wt.ULONG),
        ]

    class RAWINPUT(ctypes.Structure):
        _fields_ = [("header", RAWINPUTHEADER), ("mouse", RAWMOUSE)]

    user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.RegisterClassW.restype = wt.ATOM
    user32.CreateWindowExW.argtypes = [
        wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
    ]  # fmt: skip
    user32.CreateWindowExW.restype = wt.HWND
    user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wt.UINT, wt.UINT]
    user32.RegisterRawInputDevices.restype = wt.BOOL
    user32.GetRawInputData.argtypes = [wt.HANDLE, wt.UINT, wt.LPVOID, ctypes.POINTER(wt.UINT), wt.UINT]
    user32.GetRawInputData.restype = wt.UINT
    user32.GetRawInputDeviceList.argtypes = [ctypes.POINTER(RAWINPUTDEVICELIST), ctypes.POINTER(wt.UINT), wt.UINT]
    user32.GetRawInputDeviceList.restype = wt.UINT
    user32.GetRawInputDeviceInfoW.argtypes = [wt.HANDLE, wt.UINT, wt.LPVOID, ctypes.POINTER(wt.UINT)]
    user32.GetRawInputDeviceInfoW.restype = wt.UINT
    user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
    user32.GetMessageW.restype = wt.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
    user32.DispatchMessageW.restype = LRESULT
    user32.PeekMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT]
    user32.PeekMessageW.restype = wt.BOOL
    user32.SetTimer.argtypes = [wt.HWND, ctypes.c_size_t, wt.UINT, ctypes.c_void_p]
    user32.SetTimer.restype = ctypes.c_size_t
    user32.ClipCursor.argtypes = [ctypes.POINTER(wt.RECT)]
    user32.ClipCursor.restype = wt.BOOL
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wt.HMODULE
    kernel32.GetCurrentProcess.restype = wt.HANDLE
    kernel32.GetCurrentThread.restype = wt.HANDLE

    _qpc_freq = ctypes.c_int64()
    kernel32.QueryPerformanceFrequency(ctypes.byref(_qpc_freq))

    def now() -> float:
        """Seconds from QueryPerformanceCounter; comparable across processes."""
        c = ctypes.c_int64()
        kernel32.QueryPerformanceCounter(ctypes.byref(c))
        return c.value / _qpc_freq.value

else:  # pragma: no cover - the PC mouse mode is Windows only
    import time as _time

    def now() -> float:
        return _time.perf_counter()


def _short_name(path: str) -> str:
    # \\?\HID#VID_046D&PID_C077#7&...  ->  HID VID_046D PID_C077
    parts = path.replace("\\\\?\\", "").split("#")
    if len(parts) >= 2:
        ids = parts[1].split("&")
        keep = [p for p in ids if p.upper().startswith(("VID", "PID", "MI_"))]
        return f"{parts[0]} {' '.join(keep) if keep else parts[1][:30]}"
    return path[:40]


def list_mice() -> list[tuple[int, str]]:
    """[(handle, short name)] for every raw-input mouse (Windows)."""
    if not IS_WINDOWS:
        return []
    n = wt.UINT(0)
    user32.GetRawInputDeviceList(None, ctypes.byref(n), ctypes.sizeof(RAWINPUTDEVICELIST))
    if n.value == 0:
        return []
    arr = (RAWINPUTDEVICELIST * n.value)()
    got = user32.GetRawInputDeviceList(arr, ctypes.byref(n), ctypes.sizeof(RAWINPUTDEVICELIST))
    if got == 0xFFFFFFFF:
        return []
    mice = []
    for d in arr[:got]:
        if d.dwType != RIM_TYPEMOUSE:
            continue
        size = wt.UINT(0)
        user32.GetRawInputDeviceInfoW(d.hDevice, RIDI_DEVICENAME, None, ctypes.byref(size))
        buf = ctypes.create_unicode_buffer(size.value + 1)
        user32.GetRawInputDeviceInfoW(d.hDevice, RIDI_DEVICENAME, buf, ctypes.byref(size))
        mice.append((d.hDevice or 0, _short_name(buf.value)))
    return mice


# --------------------------------------------------------------------------
#  Cursor lock (the sensor mouse also moves the Windows pointer)
# --------------------------------------------------------------------------
def freeze_cursor(x: int, y: int) -> None:
    if not IS_WINDOWS:
        return
    user32.SetCursorPos(x, y)
    p = wt.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    r = wt.RECT(p.x, p.y, p.x + 1, p.y + 1)
    user32.ClipCursor(ctypes.byref(r))


def release_cursor() -> None:
    if IS_WINDOWS:
        user32.ClipCursor(None)


def key_down(vk: int) -> bool:
    return bool(IS_WINDOWS and user32.GetAsyncKeyState(vk) & 0x8000)


VK_SPACE = 0x20
VK_ESCAPE = 0x1B


# --------------------------------------------------------------------------
#  Capture process (from mouse_y_sensor.py, plus heartbeats)
# --------------------------------------------------------------------------
HEARTBEAT_MS = 5


def _capture_process(conn) -> None:
    """Runs in its own process: receives WM_INPUT and timestamps each report
    immediately. Sends (t_complete, [(t, device, dx, dy), ...]) batches; a
    timer makes it send (possibly empty) batches at least every few ms so the
    host knows that no events are missing up to t_complete."""
    try:
        kernel32.SetPriorityClass.argtypes = [wt.HANDLE, wt.DWORD]
        kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), 0x80)  # HIGH_PRIORITY_CLASS
        kernel32.SetThreadPriority.argtypes = [wt.HANDLE, ctypes.c_int]
        kernel32.SetThreadPriority(kernel32.GetCurrentThread(), 15)  # TIME_CRITICAL
        winmm = ctypes.WinDLL("winmm")
        winmm.timeBeginPeriod(1)  # 1 ms timer resolution for the heartbeat
    except Exception:  # noqa: BLE001
        pass

    buf = ctypes.create_string_buffer(256)
    hdr_size = ctypes.sizeof(RAWINPUTHEADER)
    batch: list = []

    def wndproc(hwnd, msg, wparam, lparam):
        if msg == WM_INPUT:
            t = now()
            size = wt.UINT(ctypes.sizeof(buf))
            r = user32.GetRawInputData(lparam, RID_INPUT, buf, ctypes.byref(size), hdr_size)
            if r != 0xFFFFFFFF and r >= hdr_size:
                ri = RAWINPUT.from_buffer(buf)
                if (
                    ri.header.dwType == RIM_TYPEMOUSE
                    and not (ri.mouse.usFlags & MOUSE_MOVE_ABSOLUTE)
                    and (ri.mouse.lLastX != 0 or ri.mouse.lLastY != 0)
                ):
                    batch.append((t, ri.header.hDevice or 0, ri.mouse.lLastX, ri.mouse.lLastY))
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    try:
        hinst = kernel32.GetModuleHandleW(None)
        proc = WNDPROC(wndproc)  # keep a reference!
        wc = WNDCLASSW()
        wc.lpfnWndProc = proc
        wc.hInstance = hinst
        wc.lpszClassName = "OmtpPcMouseRawInput"
        if not user32.RegisterClassW(ctypes.byref(wc)):
            raise ctypes.WinError(ctypes.get_last_error())
        hwnd = user32.CreateWindowExW(0, wc.lpszClassName, "raw", 0, 0, 0, 0, 0, HWND_MESSAGE, None, hinst, None)
        if not hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        rid = RAWINPUTDEVICE(0x01, 0x02, RIDEV_INPUTSINK, hwnd)  # generic desktop / mouse
        if not user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(rid)):
            raise ctypes.WinError(ctypes.get_last_error())
        user32.SetTimer(hwnd, 1, HEARTBEAT_MS, None)
    except Exception as e:  # noqa: BLE001
        conn.send(("error", str(e)))
        return
    conn.send(("ready", now()))

    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
        # handle everything already queued before sending, so sends are batched
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):  # PM_REMOVE
            if msg.message == WM_QUIT:
                return
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        try:
            conn.send((now(), batch[:]))
        except (BrokenPipeError, OSError):
            return
        batch.clear()


class RawInputBackend:
    """Starts the capture process and hands its batches to PcMouseSource."""

    def __init__(self):
        self.error: str | None = None
        self._conn = None
        self._proc = None

    def start(self, timeout: float = 15.0) -> None:
        if not IS_WINDOWS:
            self.error = "the PC mouse sensor needs Windows (Raw Input API)"
            return
        ctx = mp.get_context("spawn")
        self._conn, child = ctx.Pipe(duplex=False)
        self._proc = ctx.Process(target=_capture_process, args=(child,), daemon=True, name="omtp-pcmouse")
        self._proc.start()
        if self._conn.poll(timeout):
            kind, info = self._conn.recv()
            if kind == "error":
                self.error = info
        else:
            self.error = "mouse capture process did not start"

    def read(self) -> list[tuple[float, list]]:
        out = []
        if self._conn is None:
            return out
        try:
            while self._conn.poll():
                out.append(self._conn.recv())
        except (EOFError, OSError):
            self.error = self.error or "mouse capture process stopped"
        return out

    def stop(self) -> None:
        if self._proc is not None and self._proc.is_alive():
            self._proc.terminate()
        self._proc = None
        self._conn = None


# --------------------------------------------------------------------------
#  The sensor itself
# --------------------------------------------------------------------------
class PcMouseSource:
    """Cumulative counts of one PC mouse on one axis, with QPC timestamps."""

    KEEP_S = 30.0  # history kept for counts_at() look-ups

    def __init__(self, backend=None):
        self.backend = backend if backend is not None else RawInputBackend()
        self.started = False
        self.device: int | None = None  # raw-input handle of the sensor mouse
        self.axis = 1  # 0 = X, 1 = Y (MOUSE_AXIS)
        self.complete_until = -1e18  # events are complete up to this QPC time
        self._lock = threading.Lock()
        self._t = collections.deque()  # event times (selected device / axis, moved)
        self._cum = collections.deque()  # cumulative counts after each event
        self._total = 0  # cumulative counts (selected device / axis)
        self._base = 0  # cumulative count before the oldest kept event
        self._zero = 0
        self._per_device: dict[int, int] = collections.defaultdict(int)  # |counts| per device (detect)
        self.last_event_t: float | None = None
        self._rate_events = collections.deque()

    # -- life cycle -----------------------------------------------------
    @property
    def error(self) -> str | None:
        return getattr(self.backend, "error", None)

    def start(self) -> bool:
        if not self.started:
            self.backend.start()
            self.started = self.error is None
        return self.started

    def stop(self) -> None:
        self.backend.stop()
        self.started = False

    # -- configuration --------------------------------------------------
    def set_device(self, handle: int | None) -> None:
        with self._lock:
            self.device = handle
            self._t.clear()
            self._cum.clear()
            self._base = self._total

    def zero(self) -> None:
        with self._lock:
            self._zero = self._total

    @property
    def counts(self) -> int:
        return self._total - self._zero

    # -- data -----------------------------------------------------------
    def drain(self) -> None:
        for t_complete, events in self.backend.read():
            with self._lock:
                for t, dev, dx, dy in events:
                    d = dy if self.axis == 1 else dx
                    self._per_device[dev] += abs(d)
                    if self.device is None or dev != self.device or d == 0:
                        continue
                    self._total += d
                    self._t.append(t)
                    self._cum.append(self._total)
                    self.last_event_t = t
                    self._rate_events.append(t)
                if t_complete > self.complete_until:
                    self.complete_until = t_complete
                horizon = self.complete_until - self.KEEP_S
                while self._t and self._t[0] < horizon:
                    self._t.popleft()
                    self._base = self._cum.popleft()
                while self._rate_events and self._rate_events[0] < self.complete_until - 1.0:
                    self._rate_events.popleft()

    def counts_at(self, t_pc: np.ndarray) -> np.ndarray:
        """Zero-referenced cumulative counts at each PC time (held between reports)."""
        with self._lock:
            if not self._t:
                return np.full(len(t_pc), self._total - self._zero, dtype=np.int64)
            ts = np.fromiter(self._t, dtype=float, count=len(self._t))
            cs = np.fromiter(self._cum, dtype=np.int64, count=len(self._cum))
            idx = np.searchsorted(ts, t_pc, side="right") - 1
            out = np.where(idx >= 0, cs[np.clip(idx, 0, None)], self._base)
            return out - self._zero

    @property
    def report_rate_hz(self) -> float:
        return float(len(self._rate_events))

    def take_activity(self) -> dict[int, int]:
        """|counts| per device since the last call (for 'Detect sensor mouse')."""
        with self._lock:
            out = dict(self._per_device)
            self._per_device.clear()
            return out


# --------------------------------------------------------------------------
#  Putting the PC mouse on the ESP32 clock
# --------------------------------------------------------------------------
class ClockMapper:
    """Estimates offset = t_pc - t_esp from the arrival time of telemetry.

    Each batch's newest sample can only have arrived *after* it was taken, so
    t_recv - t_esp >= true offset + latency. The minimum over a sliding window
    is the best estimate (it tracks slow crystal drift). The remaining constant
    bias (minimum USB latency) is part of PC_MOUSE_PHASE_DELAY_S.
    """

    WINDOW_S = 3.0

    def __init__(self):
        self._cands: collections.deque = collections.deque()
        self.offset: float | None = None

    def feed(self, t_recv: float, t_esp: float) -> None:
        cand = t_recv - t_esp
        if self.offset is not None and abs(cand - self.offset) > 1.0:
            self._cands.clear()  # the ESP32 rebooted or the link changed: start over
        self._cands.append((t_recv, cand))
        while self._cands and self._cands[0][0] < t_recv - self.WINDOW_S:
            self._cands.popleft()
        self.offset = min(c for _, c in self._cands)


@dataclass
class MergeSettings:
    mm_per_count: float
    direction: int = 1


class PcMouseMerger:
    """Replaces x in the telemetry rows with the PC mouse position.

    Rows are held until the mouse events up to their instant are known
    (a few ms), then released in order. Called from the link's reader thread.
    """

    MARGIN_S = 0.001
    MAX_HOLD_S = 0.25  # release anyway if the capture process stalls

    def __init__(self, source: PcMouseSource, settings: MergeSettings):
        self.source = source
        self.settings = settings
        self.clock = ClockMapper()
        self._pending: collections.deque = collections.deque()

    def feed(self, rows: list[tuple], t_recv: float) -> None:
        if not rows:
            return
        self.clock.feed(t_recv, rows[-1][1] * 1e-6)
        self._pending.extend(rows)

    def release(self, now_pc: float) -> list[tuple]:
        self.source.drain()
        off = self.clock.offset
        if off is None or not self._pending:
            return []
        limit = self.source.complete_until - self.MARGIN_S
        force = now_pc - self.MAX_HOLD_S
        n = 0
        for row in self._pending:
            t_pc = row[1] * 1e-6 + off
            if t_pc <= limit or t_pc <= force:
                n += 1
            else:
                break
        if n == 0:
            return []
        rows = [self._pending.popleft() for _ in range(n)]
        t_pc = np.array([r[1] for r in rows], dtype=float) * 1e-6 + off
        counts = self.source.counts_at(t_pc)
        k = self.settings.mm_per_count * self.settings.direction
        mask = ~int(P.ESP_SENSOR_FLAGS)
        return [
            (r[0], r[1], r[2], float(c) * k, r[4], r[5], int(r[6]) & mask)
            for r, c in zip(rows, counts)
        ]

    def flush(self) -> list[tuple]:
        rows = list(self._pending)
        self._pending.clear()
        return rows
