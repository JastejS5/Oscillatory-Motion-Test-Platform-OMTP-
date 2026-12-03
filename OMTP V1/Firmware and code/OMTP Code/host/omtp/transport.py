"""Byte transports: a real serial port, or the built-in simulator."""

from __future__ import annotations

from typing import Protocol

SIM_PORT = "SIMULATOR"
# No ESP32 at all: telemetry clock only, x comes from the PC mouse, no motor.
MOUSE_ONLY_PORT = "PC MOUSE ONLY"


class Transport(Protocol):
    name: str

    def read(self, max_bytes: int) -> bytes: ...  # returns b"" on timeout

    def write(self, data: bytes) -> None: ...

    def close(self) -> None: ...


class SerialTransport:
    """pyserial port opened WITHOUT toggling DTR/RTS, so the ESP32 is not reset."""

    def __init__(self, port: str, baud: int = 921600, timeout: float = 0.05):
        import serial  # imported lazily so the analysis can run without pyserial

        self.name = port
        ser = serial.Serial()
        ser.port = port
        ser.baudrate = baud
        ser.timeout = timeout
        ser.write_timeout = 1.0
        ser.dtr = False  # applied at open(): the DevKit auto-reset circuit stays idle
        ser.rts = False
        ser.open()
        try:
            ser.set_buffer_size(rx_size=1 << 20, tx_size=1 << 16)  # Windows only; harmless elsewhere
        except (AttributeError, Exception):
            pass
        self._ser = ser

    def read(self, max_bytes: int) -> bytes:
        n = self._ser.in_waiting
        if n:
            return self._ser.read(min(n, max_bytes))
        return self._ser.read(1)  # blocks up to `timeout`

    def write(self, data: bytes) -> None:
        self._ser.write(data)

    def close(self) -> None:
        try:
            self._ser.close()
        except Exception:
            pass


def list_ports() -> list[tuple[str, str]]:
    """[(device, description)], USB-serial adapters (CP210x / CH340) first."""
    try:
        from serial.tools import list_ports as lp
    except ImportError:
        return []
    ports = []
    for p in lp.comports():
        desc = p.description or ""
        score = 0 if any(k in desc.upper() for k in ("CP210", "CH340", "CH910", "USB", "UART")) else 1
        ports.append((score, p.device, desc))
    ports.sort()
    return [(dev, desc) for _, dev, desc in ports]
