# OMTP Code — notes for AI assistants

**Read `PROJECT_LOG.md` first.** It is the tracking file: what exists, key design decisions
and why, verified status, open items, and a dated session history. Append to its session
history at the end of every working session.

Non-negotiables:
* `firmware/OMTP_Firmware/config.h` is the single source of the rig constants (Req. §3.2).
  The host reads them at connect time (`GET_CONFIG`); never copy them into Python (the
  simulator's `FIRMWARE_DEFAULTS` mirror exists only to impersonate a device).
* The serial protocol is defined in `docs/PROTOCOL.md`. A protocol change must be made in the
  firmware (`comms.cpp`, `motion.cpp`, `protocol_defs.h`), `host/omtp/protocol.py`,
  `host/omtp/simulator.py` and the doc together, and bump `PROTOCOL_VERSION`.
* The firmware's limits are authoritative (FW-18); the UI only mirrors them.
* `DISABLED` is an Arduino macro: the enum member is `MotionState::DRV_DISABLED`.
* Hardware v2 (2026-12-02): ESP32-S3 DevKitC-1 N16R8, pins per `docs/reference/WiringDiagram_V3.pdf`;
  the cart sensor is a USB mouse (ESP32-S3 USB host in `mouse_host.cpp`, or on the PC via
  `host/omtp/pcmouse.py`, chosen in the UI); optional VL6180X ToF on GPIO8/9 (`tof_sensor.cpp`,
  sensor mode "tof"). The AS5600 is retired (`firmware/archive/`). Libraries: FastAccelStepper,
  VL6180X (Pololu).
  Build FQBN: `esp32:esp32:esp32s3:USBMode=default,CDCOnBoot=default,FlashSize=16M,PSRAM=opi`.
* Keep `docs/REQUIREMENTS_TRACE.md` up to date when behaviour changes.

Checks before finishing a change:
* Firmware: `.\tools\build_firmware.ps1` (compiles for the ESP32-S3 with the IDE's arduino-cli).
* Host: `.\tools\run_tests.ps1` (pytest; includes simulator end-to-end and an offscreen UI test).
