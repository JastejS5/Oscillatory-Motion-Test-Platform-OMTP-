"""Thread-safe ring buffer for 1 kHz telemetry.

The reader thread appends; the UI reads windows for live plots; experiments
remember absolute sample indices and fetch their run when it ends.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np

COLUMNS = ("seq", "t", "xcmd", "x", "en", "state", "flags", "x_raw")
C_SEQ, C_T, C_XCMD, C_X, C_EN, C_STATE, C_FLAGS, C_XRAW = range(8)
# x_raw: the mouse position before the host-side direction-bias correction and
# any filtering (after the 'reverse mouse direction' sign), OMTP-TWIN-REQ TW-D2.
# Rows may be 7-tuples (parser) or 8-tuples (link, with x_raw).


@dataclass
class Run:
    """A slice of telemetry (copies), times in seconds on the ESP32 clock."""

    seq: np.ndarray
    t: np.ndarray
    xcmd: np.ndarray
    x: np.ndarray
    en: np.ndarray
    state: np.ndarray
    flags: np.ndarray
    x_raw: np.ndarray | None = None

    def __post_init__(self) -> None:
        if self.x_raw is None:
            self.x_raw = np.asarray(self.x, dtype=float).copy()

    def __len__(self) -> int:
        return len(self.t)

    @classmethod
    def from_block(cls, block: np.ndarray) -> "Run":
        return cls(
            seq=block[:, C_SEQ].astype(np.int64),
            t=block[:, C_T].copy(),
            xcmd=block[:, C_XCMD].copy(),
            x=block[:, C_X].copy(),
            en=block[:, C_EN].astype(np.int8),
            state=block[:, C_STATE].astype(np.int8),
            flags=block[:, C_FLAGS].astype(np.int64),
            x_raw=block[:, C_XRAW].copy() if block.shape[1] > C_XRAW else None,
        )

    @classmethod
    def empty(cls) -> "Run":
        return cls.from_block(np.zeros((0, len(COLUMNS))))

    def between(self, t0: float, t1: float) -> "Run":
        m = (self.t >= t0) & (self.t <= t1)
        return Run(*(getattr(self, c)[m] for c in COLUMNS))

    @property
    def dropped(self) -> int:
        if len(self.seq) < 2:
            return 0
        d = np.diff(self.seq)
        return int(np.sum(d[d > 1] - 1))


class TelemetryBuffer:
    def __init__(self, capacity: int = 600_000):
        self.capacity = capacity
        self._data = np.zeros((capacity, len(COLUMNS)), dtype=np.float64)
        self._total = 0  # samples ever appended (absolute index of the next sample)
        self._lock = threading.Lock()
        self.seq_gaps = 0
        self._last_seq: int | None = None

    def clear(self) -> None:
        with self._lock:
            self._total = 0
            self.seq_gaps = 0
            self._last_seq = None

    @property
    def total(self) -> int:
        return self._total

    def extend(self, rows: list[tuple]) -> None:
        """rows: (seq, t_us, xcmd, x, en, state, flags) tuples from the parser."""
        if not rows:
            return
        arr = np.asarray(rows, dtype=np.float64)
        if arr.shape[1] == len(COLUMNS) - 1:  # no x_raw given: it equals x
            arr = np.column_stack([arr, arr[:, C_X]])
        arr[:, C_T] *= 1e-6  # microseconds -> seconds
        n = len(arr)
        with self._lock:
            if self._last_seq is not None:
                first = int(arr[0, C_SEQ])
                if first > self._last_seq + 1:
                    self.seq_gaps += first - self._last_seq - 1
            seqs = arr[:, C_SEQ]
            if n > 1:
                d = np.diff(seqs)
                self.seq_gaps += int(np.sum(d[d > 1] - 1))
            self._last_seq = int(seqs[-1])
            if n >= self.capacity:
                arr = arr[-self.capacity :]
                self._total += n - self.capacity
                n = self.capacity
            start = self._total % self.capacity
            end = start + n
            if end <= self.capacity:
                self._data[start:end] = arr
            else:
                k = self.capacity - start
                self._data[start:] = arr[:k]
                self._data[: n - k] = arr[k:]
            self._total += n

    def _block(self, i0: int, i1: int) -> np.ndarray:
        """Copy of absolute indices [i0, i1) (clipped to what is still stored)."""
        i0 = max(i0, self._total - self.capacity, 0)
        i1 = min(i1, self._total)
        if i1 <= i0:
            return np.zeros((0, len(COLUMNS)))
        s0 = i0 % self.capacity
        n = i1 - i0
        if s0 + n <= self.capacity:
            return self._data[s0 : s0 + n].copy()
        k = self.capacity - s0
        return np.vstack([self._data[s0:], self._data[: n - k]])

    def range(self, i0: int, i1: int | None = None) -> Run:
        with self._lock:
            return Run.from_block(self._block(i0, self._total if i1 is None else i1))

    def latest(self, n: int) -> Run:
        with self._lock:
            return Run.from_block(self._block(self._total - n, self._total))

    def latest_seconds(self, seconds: float, rate_hz: float = 1000.0) -> Run:
        return self.latest(int(seconds * rate_hz) + 1)

    def last(self) -> np.ndarray | None:
        with self._lock:
            if self._total == 0:
                return None
            return self._data[(self._total - 1) % self.capacity].copy()

    def lost_before(self, i0: int) -> bool:
        """True if samples from absolute index i0 have already been overwritten."""
        return i0 < self._total - self.capacity
