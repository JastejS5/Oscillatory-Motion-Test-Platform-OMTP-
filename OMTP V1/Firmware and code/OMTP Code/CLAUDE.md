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

Driving the rig from scripts (`host/omtp_cli.py` front end, `host/omtp/rig.py` API; same code as the UI):
* `py -3.14 omtp_cli.py --json "home; step 0 20 speed=1000 accel=15000 repeat=2 back=1; status"` —
  actions separated by `;`, see `--help`. Try a plan on `--port SIMULATOR` first (fast, simulated time).
* The UI must be disconnected first (one program per port). Motion is refused unless the driver is on and
  the motor zero set. Runs are saved to `data/runs/`; the UI's saved settings (mouse direction, bias, sensor
  mouse, mass/model, step damping) apply.
* `home`: driver off -> the spring pulls the wall onto its end stop (~5 s) -> zero there -> move
  `HOME_OFFSET_MM` (config.h) in -x -> true centre, then sensor zero. Re-home whenever the zero is suspect
  (lost steps, x_cmd and cart data disagree). Only move the real rig when the user asked for it.

Digital twin (`docs/TWIN.md`, OMTP-TWIN-REQ): `host/omtp/twin/` (numpy + scipy only — never import Qt,
pyqtgraph or pyserial there), `host/omtp_twin.py` (offline CLI, `--json` envelopes, exit codes 0-5), UI Twin tab.
* `py -3.14 omtp_twin.py --json replay "step:session=S1" --params NAME --levels M0,M1,M2,M3` / `predict` /
  `identify free|step|frf|mass` / `preflight`. Parameter sets live in `host/params/*.json` (with provenance).
* Real scripted runs: `omtp_cli.py --params NAME --plan S1.json --dry-run` first, then without `--dry-run`;
  preflight is mandatory and refuses with exit 4.

Checks before finishing a change:
* Firmware: `.\tools\build_firmware.ps1` (compiles for the ESP32-S3 with the IDE's arduino-cli).
* Host: `.\tools\run_tests.ps1` (pytest; includes simulator end-to-end and an offscreen UI test).
