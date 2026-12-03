"""OMTP host software: serial link, simulator, analysis and desktop UI.

Package layout
--------------
protocol     line protocol with the ESP32 firmware (docs/PROTOCOL.md)
config       FirmwareConfig, read from the firmware at connection (FW-16)
transport    serial port access (pyserial) and port listing
simulator    software stand-in for the ESP32 + rig (port name "SIMULATOR")
link         DeviceLink: background reader, heartbeat, telemetry buffering
buffer       TelemetryBuffer ring buffer
analysis     Section 6 analysis methods (pure numpy/scipy, no UI)
experiments  Qt-free controllers for free / step / sine / sweep tests
export       CSV export / import of recorded runs
ui           PySide6 + pyqtgraph desktop application
"""

__version__ = "1.0.0"
