# OMTP Software — Project Log & Tracking File

> **Read this first in every new session.** It records what exists, why it was
> built that way, what has been verified, and what is still open. Update the
> *Status*, *Decisions* and *Session history* sections at the end of every work
> session so later runs stay consistent (even after a conversation is compacted).

---

## 1. What this project is

Software for the **Oscillatory Motion Test Platform (OMTP)**: a spring–mass–damper
teaching rig. A stepper-driven *moving wall* excites spring k1 → cart (mass m) →
spring k2 → fixed wall. **Since v2 (2026-12-02) a USB optical mouse measures the cart
position** (Y axis) — plugged into the ESP32-S3's USB host pins, or into the PC (toggle in
the UI). The AS5600 encoder of v1 is retired (code kept in `firmware/archive/as5600_v1/`).

Two programs, talking over USB serial:

| Part | Language / tool | Location |
|------|-----------------|----------|
| Firmware (ESP32-S3 DevKitC-1 N16R8, board "ESP32S3 Dev Module") | C++ / Arduino IDE | `firmware/OMTP_Firmware/` |
| Host UI (PC) | Python 3 + PySide6 + pyqtgraph | `host/` |

Authoritative specs (do not edit, they are the customer's documents):
`docs/reference/OMTP_Software_Requirements updated.pdf` (Rev 1.1, FW-n / UI-n numbers),
`docs/reference/Oscillation_Rig_Concept_3.pdf`, **`docs/reference/WiringDiagram_V3.pdf` (current)**
(`WiringDiagram_V2.drawio.pdf` = old ESP32 + AS5600 wiring). Also the user's
`mouse_y_sensor.py` (Raw Input mouse tester) was the model for the PC-mouse sensor and the graph
navigation; it is not in the folder.

## 2. Folder layout

```
OMTP Code/
├── PROJECT_LOG.md            ← this file (tracking / hand-over)
├── CLAUDE.md                 ← short pointer for AI assistants → this file
├── README.md                 ← quick start for humans
├── OMTP Digital Twin/        ← web digital twin for the grader (OMTP-WEBTWIN-REQ): OMTP_Digital_Twin.html
│                               generated from src/ by build/; tests/ (golden vs the Python twin, Playwright)
├── docs/
│   ├── reference/            ← original PDFs + render (read-only inputs)
│   ├── PROTOCOL.md           ← serial protocol contract (firmware ⇄ host)
│   ├── USER_GUIDE.md         ← setup, flashing, operating, calibrating
│   └── REQUIREMENTS_TRACE.md ← every FW-n / UI-n → where it is implemented
├── firmware/OMTP_Firmware/   ← Arduino sketch folder (open the .ino in Arduino IDE)
├── firmware/archive/         ← retired code (AS5600 v1), not compiled
├── host/
│   ├── omtp/                 ← Python package (protocol, link, simulator, analysis, ui)
│   ├── tests/                ← pytest suite (analysis, protocol, simulator end-to-end, UI smoke)
│   ├── requirements.txt
│   └── run_omtp.py           ← launches the UI
├── tools/                    ← build/check scripts (compile firmware via arduino-cli, run tests)
├── data/runs/                ← default folder for exported CSV runs (the paper's data from 2026-12-06 on)
└── data/reference/           ← older runs kept for reference (2026-12-05_06_commissioning: 12-05, S2-S5 + a twin replay)
```

## 3. Fixed facts (hardware ↔ software contract)

* Pins (WiringDiagram_V3, ESP32-S3): STEP/PUL+ = **GPIO4**, DIR+ = **GPIO5**, ENA+ = **GPIO6**;
  mouse USB D+ = **GPIO20**, D− = **GPIO19** (native USB OTG used as host), mouse VBUS = 5V pin.
  PUL−/DIR−/ENA− tied to GND (common cathode). ENA+ LOW = driver enabled. PC on the board's
  **UART** connector; the native "USB" connector stays empty.
  Arduino Tools: USB Mode = USB-OTG (TinyUSB), USB CDC On Boot = Disabled, 16MB, OPI PSRAM.
  (v1 pins were GPIO25/33/26 + I2C 21/22 on a classic ESP32.)
* Config constants live ONLY in `firmware/OMTP_Firmware/config.h`. The UI reads them at
  connect time with `GET_CONFIG` (FW-16) — never duplicate them in Python
  (the simulator holds a copy of the defaults only to impersonate a device).
* Units: mm, s, Hz. Telemetry timestamps are ESP32 microseconds (one clock for x and x_cmd).
* Serial: 921600 baud, line-based ASCII both ways. See `docs/PROTOCOL.md`.
* Homing reference (user, 2026-12-05/06): with the driver disabled the spring pulls the wall onto an
  end stop within ~5 s; the true centre is `HOME_OFFSET_MM` = 40 mm from it in −x (was 80; set 2026-12-06,
  keeps clearance even in failure). Travel ±35 mm about that centre (clearance included). `omtp_cli.py home`
  uses it (zero at the stop, two −40 mm moves with a re-zero between: the travel limit is ±70 mm).

## 4. Key design decisions (with reasons)

1. **FastAccelStepper (v2.0.1)** generates step pulses in ESP32 hardware (MCPWM/PCNT).
   AccelStepper polling cannot hold ~18 k steps/s while sampling + streaming (Req. §8).
   Installed into the user's sketchbook (`Documents/Arduino/libraries`). It is the only
   external library (v2 mouse: ESP-IDF's built-in USB Host Library, no extra library).
2. **Sine motion uses `moveTimed()`** (streamed 2 ms segments into the hardware queue,
   ~10 ms look-ahead) evaluated on the *queue's own tick timeline*, so the trajectory is
   exact and direction-change pauses injected by the library are absorbed without drift.
   Jog / positioning / step moves use the library ramp generator (`moveTo`, `stopMove`).
3. **Core split.** Core 1: FastAccelStepper engine + ISR, motion task, 1 kHz sensor task.
   Core 0: comms task (UART ISR, command parsing, telemetry formatting).
   Reason: FastAccelStepper's `getCurrentPosition()` masks interrupts only on the calling
   core, so x_cmd must be sampled on the stepper's core to be read atomically (FW-19).
   Pulse timing is in hardware, so sharing the core does not add step jitter; the serial
   I/O (the real jitter source) is isolated on core 0. (Req. §8 "task split" intent kept.)
4. **Sine envelope.** Ramp-up = raised cosine over `SINE_RAMP_CYCLES` (≥2) cycles.
   Ramp-down = cubic Hermite from the current envelope value *and slope* over the same
   time, so velocity is continuous even if STOP arrives mid-ramp (FW-7).
   Numerically checked over all stop phases: ramps raise peak acceleration by ≤4.0 %
   (speed does not exceed Aω), therefore FW-8 uses `SINE_LIMIT_MARGIN = 0.95` (static_assert
   ≤ 0.96) so ramps never exceed the authoritative limits. The UI reads the margin from the
   firmware. A per-segment speed guard in `feedSine` aborts the sine if a segment would ever
   need more steps than MAX_SPEED allows.
5. **Jog is allowed while motor zero is invalid** (otherwise the operator could not jog
   to the centre before setting zero, FW-2). Without a valid zero the soft travel limit
   cannot be applied, so jog is then unlimited at JOG_SPEED (operator responsibility;
   reported with an event). All test motions (STEP/SINE/GOTO) require a valid zero (FW-5).
6. **Host watchdog (FW-17)** on by default (HOST_TIMEOUT_MS = 1000). The UI sends `PING`
   every 250 ms. For manual testing in the Arduino Serial Monitor send `WD 0`.
7. **Telemetry is ASCII** (`D,seq,t_us,xcmd_mm,x_mm,en,state,flags`, ~45 B × 1 kHz =
   45 kB/s < 92 kB/s at 921600 baud) so it can be read in the Serial Monitor.
   Telemetry starts OFF at boot; the host sends `STREAM 1` after reading the config.
8. **Extra config constants** beyond Req. §3.2 (clearly marked in config.h):
   MOTOR_DIRECTION, MOVE_SPEED_MM_S, MOVE_ACCEL_MM_S2, SINE_RAMP_CYCLES,
   SINE_LIMIT_MARGIN, SINE_MAX_FREQ_HZ, HOST_TIMEOUT_MS, SERIAL_BAUD; v2: MOUSE_CPI,
   MOUSE_AXIS, PC_MOUSE_PHASE_DELAY_S (SENSOR_MM_PER_REV / I2C_CLOCK_HZ removed).
9. **Simulator.** `host/omtp/simulator.py` impersonates the firmware (same protocol,
   same limits, physics model of the rig) so the full UI and analysis can be run and
   tested without hardware. Select "SIMULATOR" as the port in the UI.
10. **(v2) Mouse on the ESP32** (`mouse_host.cpp`): ESP-IDF USB Host Library on core 0; reads
    the HID report descriptor to find the relative X/Y field (handles 8/12/16-bit, report
    IDs), falls back to the boot protocol; one interrupt-IN transfer always in flight;
    counts accumulate in an atomic the 1 kHz sampler reads. Hot-plug supported. Protocol v2.
11. **(v2) Mouse on the PC** (`host/omtp/pcmouse.py`, per the user's `mouse_y_sensor.py`):
    Raw Input in a separate high-priority process, QPC timestamps, 5 ms heartbeats. The host
    maps PC time onto the ESP32 clock (sliding-minimum of arrival − sample time) and replaces
    x in the telemetry rows, so all analysis code is unchanged and x/x_cmd share one clock.
    The ESP32 then only drives the stepper. Device is chosen explicitly (or "Detect") so the
    desk mouse never counts. Optional cursor lock (SPACE/Esc releases). Port "PC MOUSE ONLY"
    = simulator with `motor_present=False` (telemetry clock, no motor) for using a PC mouse
    with no ESP32 at all. The sensor cannot be switched while a test runs.
12. **(v2) Moving average 1–10 samples** (centred → zero phase; even lengths re-centred) on
    displayed x, v, a; optional "also for analysis" (sets `Experiment.smooth_samples`).
13. **(v2) Graph navigation** (`ui/navigation.py`) copies `mouse_y_sensor.py` bindings on all
    plots; Live plot has follow/browse modes (5-min snapshot, scroll slider, Y-range bars).
14. **(v2) `FirmwareConfig.defaults()` parses config.h** at run time, so even the simulator /
    no-ESP32 mode use the real constants (`FIRMWARE_DEFAULTS` is only a fallback).

## 5. Status (end of session 3, v2)

| Area | State | How verified |
|---|---|---|
| Firmware v2 (ESP32-S3 + USB mouse) | Written, compiles clean (452 KB / 27 KB) | arduino-cli build for ESP32-S3; motion logic unchanged from v1 (reviewed); mouse driver independently reviewed |
| Host analysis (§6.1–6.4) | Done | exact synthetic data (`test_analysis.py`) |
| Host link / protocol / CSV | Done | `test_protocol.py` |
| Experiments (free, step, sine, sweep, shuttle) | Done | end-to-end vs simulator (`test_simulator_e2e.py`) |
| Desktop UI (UI-1..UI-14) | Done | offscreen smoke test + scripted run with screenshots (1000 Hz, 0 drops) |
| v2 host: PC-mouse sensor, sensor toggle, moving average, graph navigation | Done | `test_pcmouse.py`, `test_ui_smoke.py`; real Raw Input capture started on the dev PC (5 mice listed, heartbeats OK) |
| Docs | README, USER_GUIDE, PROTOCOL, REQUIREMENTS_TRACE | – |
| **Real hardware** | v1: AS5600 reading confirmed by the user (session 2). **v2 not yet run** | – |

Run everything: `.\tools\build_firmware.ps1` and `.\tools\run_tests.ps1` (48 tests).

## 6. Open items / next steps

* **v2 bring-up.** User starts with the mouse on the PC (sensor toggle "Mouse on PC") and the
  ESP32-S3 driving only the stepper. Order: upload (Tools settings above); Serial Monitor shows
  READY 2.0.0 + `EVT SENSOR status=DISCONNECTED`; UI connect; Cart sensor → Mouse on PC →
  Detect; enable; jog both ways (MOTOR_DIRECTION); set zero; push cart (+x?) →
  SENSOR_DIRECTION; set MOUSE_CPI (Calibration tab). Later: wire the mouse to GPIO19/20 and
  check `EVT SENSOR status=CONNECTED vid=… interval_ms=…`, then switch the toggle to ESP32.
  Hardware-only checks: ENA polarity, TB6600 with 3.3 V pulses, mouse enumeration on the S3
  (USB-OTG mode), mouse polling rate / saturation flag, USB throughput (dropped count).
* Calibrate per Req. §7 and edit `config.h` (MOTOR_MM_PER_REV, MOUSE_CPI, MAX_SPEED/ACCEL,
  PHASE_DELAY_S and PC_MOUSE_PHASE_DELAY_S). The UI's Calibration tab computes the values.
* Optional later (from WiringDiagram_V3): VL6180X ToF on GPIO8/9 — not implemented.
* Not implemented: §9 "ideal-response playback with the cart detached" (needs an
  arbitrary-trajectory upload command in the firmware; the moveTimed streaming in
  `feedSine` is the natural place to add a trajectory buffer).
* Nice to have: keyboard arrow keys for jog; PlatformIO not needed so far.

## 7. Session history

### Session 1 — 2026-11-27
* Read all reference docs; created folder structure; moved reference files to `docs/reference/`.
* Installed FastAccelStepper 2.0.1 via the IDE's arduino-cli (ESP32 core 3.3.7 already present).
* Wrote `docs/PROTOCOL.md` (contract), firmware (`config.h`, `pins.h`, `derived.h`,
  `protocol_defs.h`, `shared.*`, `as5600.*`, `sensor.*`, `motion.*`, `comms.*`, `.ino`).
  Firmware compiles clean for esp32:esp32:esp32 (393 KB flash / 28 KB RAM, no warnings in
  sketch files with `--warnings all`). Note: `DISABLED` is an Arduino macro → enum member
  is `MotionState::DRV_DISABLED` (protocol name stays "DISABLED").
* Host core written: protocol, config, buffer, transport, link, simulator (exact
  matrix-exponential cart physics), analysis (§6.1–6.4), experiments, export.
* Tests: `python -m pytest host/tests` → analysis/protocol 22 passed, simulator e2e 12 passed.
  Default free-response peak threshold = 0.2 mm (0.05 mm let AS5600 quantization bias ζ by ~3 %).
* UI written (`host/omtp/ui`: three columns — machine controls always visible | test tabs |
  live/analysis/Bode plots; message log shows clamps/rejections). Scripted offscreen run
  against the real-time simulator: connect → enable → jog → zero → free → step → sine →
  clamp display all worked; 1000 Hz, 0 dropped samples. (Offscreen screenshots need
  `QT_QPA_FONTDIR=C:/Windows/Fonts` or text renders as boxes.)
* Added ShuttleExperiment (calibration back-and-forth) + UI smoke test → 36 tests pass.
* Docs: README, docs/USER_GUIDE.md, docs/REQUIREMENTS_TRACE.md, CLAUDE.md, .gitignore,
  tools/build_firmware.ps1, tools/run_tests.ps1.
* Folder is NOT a git repository yet (user did not ask); `.gitignore` is ready.
* Independent firmware review (sub-agent, read-only, checked against FastAccelStepper source).
  Fixed: (1) `abortSine()` no longer calls `forceStop()` — it left the ramp generator's
  immediate-stop flag set, silently dropping the next `moveTo()` to the same target (verified
  in RampGenerator.cpp); added `beginSine()` "must be at motor zero" check with retry and a
  per-segment speed guard (`MAX_STEPS_PER_SEG`). (2) STATUS line was truncated (200-byte
  buffer → 384). (3) ESTOP no longer jumps the command queue (an earlier `EN 1` could undo it);
  STOP/ESTOP wait up to 20 ms for queue space. (4) Watchdog STOP retried if the queue was full.
  (5) Missed sample periods now appear as `seq` gaps. Also: magnet NOT_DETECTED checked first;
  JOG toward a limit already reached stops an opposite jog; EVT LIMIT only at the limit;
  `SINE … cycles` never rounds a positive value to 0 (= forever); `WD` clamped 100–600000 ms;
  event queue 64 deep with 3 ms wait so replies are not lost. Ramp overshoot re-checked over
  all stop phases: worst 4.0 % → `SINE_LIMIT_MARGIN` default 0.95 (assert ≤ 0.96). Simulator,
  host defaults, PROTOCOL.md and tests updated to match. Firmware rebuilt clean (394 KB),
  36 host tests pass.

### Session 2 — 2026-11-27 (hardware first light)
* User connected the real ESP32 + AS5600 over USB: **sensor reading confirmed working on
  hardware** (UI shows live cart position). Motion functions (enable, jog, zero, step, sine,
  sweep) and calibration not yet tested on the rig — next step.
* (Correction, session 3: the "modified on disk" notices in session 2 were the session-1
  review fixes themselves — file timestamps match; there were no outside edits.)

### Session 3 — 2026-12-02 (v2: ESP32-S3 + USB mouse sensor)
* User request: move to ESP32-S3 N16R8 (WiringDiagram_V3), retire the AS5600, use a USB mouse
  (Y axis) as the sensor — first on the PC (toggle in the program; ESP32 drives only the
  stepper), later on the ESP32's USB host pins; keep all functionality; add a 1–10 sample
  moving average for position/velocity/acceleration; make graphs movable like the user's
  `mouse_y_sensor.py`.
* Firmware v2.0.0 / protocol 2: new `pins.h`, `mouse_host.*` (USB host HID mouse), `sensor.cpp`
  rewritten, config/derived/protocol_defs/shared/comms updated; AS5600 files moved to
  `firmware/archive/as5600_v1/`. Builds clean for ESP32-S3 (452 KB). `build_firmware.ps1`
  targets the S3 with the diagram's Tools settings.
* Host: `pcmouse.py` (Raw Input capture from the user's script + heartbeats, ClockMapper,
  PcMouseMerger), `link.set_sensor_mode`, "PC MOUSE ONLY" port, `analysis/smoothing.py`,
  `ui/navigation.py`, LivePlots follow/browse rewrite, sensor toolbar row (mode, mouse list,
  Detect, cursor lock), Sensor chip, calibration → MOUSE_CPI and per-mode phase delay,
  config.h parsed for defaults. 48 tests pass (12 new + extended UI smoke test).
* Docs: PROTOCOL v2, USER_GUIDE rewritten, REQUIREMENTS_TRACE v2 table, README, CLAUDE.md.
* Independent review of `mouse_host.cpp` (sub-agent, against the IDF usb_host headers and the
  Arduino core). Fixed: IN-transfer errors now recover (endpoint halt/flush/clear, CLEAR_FEATURE
  after a STALL, resubmit; gives up after 5 in a row) instead of silently freezing x; USB host
  installed from a core-0 task (its ISR was on the real-time core 1); new-device events queued
  (a re-plug during CLOSING was lost); keyboard interfaces never used and boot fallback only for
  boot mice (combo receivers); one X/Y field kept per report ID; SET_IDLE(0) sent; software
  timeout for control transfers (IDF ignores timeout_ms); IN transfer sized to the longest
  report; HID descriptor type checked; Variable bit required; report-count loop capped (task
  watchdog); vid/pid cleared on disconnect; release/close/task-create results checked.
  Reviewer confirmed: USB-OTG (TinyUSB) + CDC-on-boot disabled does not start TinyUSB in the
  Arduino core (no conflict); descriptor parser correct for 8/12/16-bit and report-ID mice.
  Rebuilt clean for ESP32-S3 (453 KB). Hardware note: mouse VBUS comes from the 5V pin as in
  WiringDiagram_V3 (the DevKitC-1's OTG connector itself does not supply 5 V).

### Session 4 — 2026-12-02 (user feedback after first v2 runs)
* User report: sweep stayed on one frequency; live mouse data did not show during tests;
  "test running" blocked new tests; wants higher amplitude limits (motor handles it).
* Causes: each sweep point waited for a 2 %/2° steady state with a 60 s fallback, and a flat or
  noisy x never qualified (ratio > 0 was required); the Live plot only updates while its tab is
  shown and not paused, but tests switched to Run analysis/Bode and stayed there; a running
  (e.g. armed-but-idle) test blocked starting another.
* Fixes: SteadyStateDetector tolerances 3 %/3° plus absolute 0.05 mm amplitude tolerance, phase
  ignored for responses below noise; sine settle time-out 15 s (sweep: UI field "Max settle
  time per point", default 10 s); measurement over >= 2 s (>= 3 cycles). `start_experiment`
  now ends a running test and, if the wall is still moving, queues the new one until IDLE
  (STOP sent; 30 s limit); starting a test shows the Live tab in follow mode. STOP ends waiting
  tests (armed step/free, sweep, shuttle), sine ramps down and keeps its result. PC mode
  refuses to start a test without a selected sensor mouse.
* Limits raised in config.h (user request): TRAVEL_LIMIT_MM 50 → 70, MAX_SPEED_MM_S 300 → 450,
  MAX_ACCEL_MM_S2 2000 → 8000, SINE_LIMIT_MARGIN 0.95 → 0.96 (largest allowed). Tests now read
  limits from the config instead of hard-coding them. 49 tests pass; firmware rebuilt.
* Simulated 6-point sweep 0.5–8 Hz: ~16 s for the 0.5 Hz point, ~5 s at 8 Hz, ~50 s total.
* Sine tab: **Run mode** combo (Automatic / Fixed run time / Manual) + **Run time [s]**. Fixed
  run time sends `SINE amp f cycles` with cycles = round(run_s·f) (full-amplitude time; ramps
  extra), so the ESP32 times it; the result is measured at `EVT SINE_RAMP_DOWN` over the last
  full-amplitude cycles (`SineExperiment(run_s=...)`). Host-only change, no reflash.
  Test `test_sine_fixed_run_time`; 50 tests pass.

### Session 5 — 2026-12-03 (continuous frequency ramp)
* User request: continuous frequency ramp at a selectable Hz/s to see the whole range.
* Firmware 2.1.0 / **protocol 3**: `CHIRP <amp> <f0> <f1> <rate>` streamed through the same
  moveTimed sine machinery (`motion.cpp`: `chirpAmp`, `chirpFreqPhase`, envelope ramp-down
  uses `down_T`); config `CHIRP_MAX_RATE_HZ_S = 5`. Rate eases in/out (smoothstep) so the
  frequency-dependent amplitude never changes abruptly; amplitude bound includes the sweep's
  own terms (u = 2π·rate/ω²; v ≤ Aω(1+2u), a ≤ Aω²(1+5.5u+6u²)), smooth-min p = 6. First
  version (abrupt sweep ends, simpler bound) exceeded accel ×10 on fast low-frequency
  down-ramps in a numeric check; final version ≤ 0.93 V_max / 0.995 A_max over 0.3–20 Hz,
  0.05–5 Hz/s, STOP anywhere. Builds clean (461 KB). **Needs reflash.**
* Host: `chirp.py` (profile mirror for simulator/UI), `analysis/chirp_response.py` (Hilbert
  complex ratio averaged over ~2 local cycles, frequency from x_cmd's own phase, per-point
  phase wrapping — unwrapping across the record piles up degrees when ringing beats against
  the forced motion), `ChirpExperiment` (live partial curves every 2 s), "Ramp" tab with
  amplitude/duration preview and recommended-rate warning (π·ζ²·fn² from model or last free
  response), Bode ramp curves, curve table export. Slow-ramp accuracy vs model: median
  ratio error < 0.1 %, phase 0.1°. 54 tests pass.

### Session 6 — 2026-12-03 (third sensor mode: VL6180X ToF)
* User request: recommend free pins for a VL6180X (I2C) and add a third sensor mode "ToF only"
  (no-contact measurement, lower precision).
* Pins: **GPIO8 = SDA, GPIO9 = SCL** (already reserved for an optional ToF in WiringDiagram_V3;
  not strapping/PSRAM/flash, also the S3's default I2C pins). VIN → 3V3, GND; CE/GPIO1 unused.
* Firmware 2.2.0 / **protocol 4**: `tof_sensor.*` — Pololu VL6180X library (v1.4.0, was already
  installed) only for set-up (ST tuning, `setScaling`), then own non-blocking polling every 2 ms
  in a core-0 task (the library's continuous read busy-polls I2C); Wire is started inside that
  task so the I2C ISR is on core 0; re-probe every 2 s if missing; ranging watchdog toggles
  SYSRANGE__START if no result for 10 periods (an ESP32 reset can leave the sensor running and
  the start command toggles). `SENSOR MOUSE|TOF` (comms, takes a word) selects the x source;
  telemetry sample now carries `sensor_um` (per-source scaling in `sensor.cpp`); fault bits 0/3
  follow the active sensor; ZERO_SENSOR zeroes both. Config: TOF_RANGE_SCALING 2,
  TOF_PERIOD_MS 20, TOF_MAX_CONVERGENCE_MS 10, TOF_DIRECTION, TOF_GAIN, TOF_PHASE_DELAY_S 0.012.
  Builds clean (489 KB); build script installs VL6180X if missing. **Needs reflash.**
* Host: sensor mode "tof" (Cart sensor combo: Mouse on ESP32 / ToF on ESP32 / Mouse on PC),
  ERR SENSOR → falls back to the mouse with a message, Sensor chip (ToF OK / no target / NO ToF),
  per-mode phase delay, calibration → TOF_GAIN / TOF_PHASE_DELAY_S. Simulator models the ToF
  (50 Hz sample-and-hold, 2 mm steps, 0.8 mm noise, one-period delay). 55 tests pass.
* Not yet verified on hardware: VL6180X start-up/ranging on the real board.

### Session 7 — 2026-12-05 (laptop set-up, mouse direction switch, 16:10 screens)
* Second machine (laptop, Windows 11): default `python` there is 3.8 32-bit (no PySide6 wheels);
  host deps installed for Python 3.14 64-bit → run with `py -3.14 run_omtp.py` /
  `py -3.14 -m pytest`. ESP32 core upgraded 2.0.17 → 3.3.7, FastAccelStepper 2.0.1, VL6180X 1.4.0.
  `build_firmware.ps1` under Windows PowerShell 5.1 aborts the *first* build because
  FastAccelStepper's compiler warning on stderr becomes a terminating error
  (`$ErrorActionPreference = "Stop"`); the second run (cached) is fine. Not yet fixed.
* "Reverse mouse direction" checkbox (Cart sensor toolbar, mouse modes only): host-side sign
  flip of x (`DeviceLink.reverse_mouse`), on top of SENSOR_DIRECTION; the firmware uses x only
  for telemetry, so no protocol change. Saved in an .ini via QSettings; locked while a test runs;
  recorded as a note in exported run CSVs.
* 16:10 / scaled screens: the window needed ≥ 1827 px (live-plot control row and Y-range bar in
  single rows); laptop is 1920 × 1200 @ 125 % = 1536 × 912 logical. Now `FlowLayout` wraps those
  rows, the window opens at 1700 × 960 or maximised if that does not fit, splitter sizes are
  proportional and the mode column is as wide as its widest panel (Sine was clipped). Minimum
  width now ~1140 px. 56 tests pass.
* Mouse direction bias (user: x slides away during sines, ~-8 mm/s at ~3.4 Hz, ±15 mm). Cause
  modelled as a mouse reading one direction short: x_meas = x_true - β·S (S = path since zero).
  Fix at the source, not a high-pass "centre line" (that would also remove real slow motion:
  step final values, free-response settling): `mousecorr.py` adds β·S on the host (both mouse
  modes, after the reverse switch; path restarts on the firmware's OK ZERO_SENSOR in stream
  order, on PC-mouse zero, mode change, reverse toggle, or a > 10 mm sample jump). β is
  estimated by least squares of x on [1, S] over live data (springs keep the true centre
  fixed), Calibration step 6 "Measure and apply"; stored in QSettings (per PC, not config.h —
  move it there once the value is settled if both PCs should share it). Residual drift: sine
  fit now has a linear drift term (reported as "x drift [mm/s]"), chirp analysis detrends
  linearly. Simulator: `RigPhysics.mouse_bias`; estimate within 2e-4 for β = -0.05…0.08,
  creep after correction ~0.05 mm/s (same as an ideal mouse). 63 tests pass.
  Not yet verified on the real mouse; if creep remains after calibration it is speed-dependent
  (lost counts), which needs a hardware fix (surface, lens height, sensor).
* Step speed / acceleration selectable (user: "the motor can take more", trial and error). User chose
  step-only ceilings: config.h `STEP_MAX_SPEED_MM_S = 1000`, `STEP_MAX_ACCEL_MM_S2 = 30000` (static
  asserts: ≥ MAX_ limits, ≤ 200 kHz step rate). Firmware 2.3.0 / **protocol 5**: `START [speed]
  [accel]` (default MAX_SPEED / MAX_ACCEL, clamped to STEP_MAX_* with EVT CLAMP), `configureRamp` /
  `startMoveTo` take the ceilings only for the step move; jog, GOTO, sine, chirp unchanged. Host: Step
  tab speed/accel boxes (remembered), RPM + reachable peak speed (triangle profile √(a·d)) + move time;
  host sends plain START to protocol < 5 firmware. Builds clean (489 KB). **Needs reflash.** 64 tests pass.
* Step damping (user: PO gave ζ < 0 at 1000 mm/s, 10000 mm/s², 20 mm). PO was > 100 %: the 89 ms
  wall move ≈ Td/2 pumps the cart, so the PO formula's ln > 0. Their peaks also fell ~linearly
  (8.8, 7.7, 6.6, 5.5 … mm about x_f): Coulomb friction dominates. Step analysis now: log decrement
  over the ringing peaks after the wall stops (first N or all, dropdown), PO ≥ 100 % → ζ_PO = NaN +
  warning, linear-vs-exponential envelope diagnosis + Fc, and a viscous + Coulomb fit X(i+1) = r·X(i)
  − d (r = e^-δ, d = 4Fc/k). Simulator check (m 0.5, k1 263, k2 349, c 0.15, Fc 0.17 N, same step):
  decrement ζ 0.035-0.092 depending on peaks vs true viscous 0.0043; fit 0.0039-0.0046 and Fc
  0.165-0.169 N. Damping dropdowns re-analyse the last step; choice remembered. 67 tests pass.
* MICROSTEPS 8 -> 16 (user changed the TB6600 DIP switches): STEPS_PER_MM 80, 0.0125 mm/step; step
  rate 36 kHz at MAX_SPEED, 80 kHz at STEP_MAX_SPEED (asserts: <= 200 kHz; sine segment 73 steps < 255).
  test_config_from_items_and_derived now derives steps/mm from config.h. Flashed to COM6 and read back
  (MICROSTEPS 16, STEPS_PER_MM 80). Motor zero must be set again after the reflash. 67 tests pass.
* Scripted control (user: "make the host side easier to drive for yourself"): `omtp/rig.py` (Rig: connect
  incl. UI settings and PC-mouse identification, status, cmd with OK/ERR, home, goto, step/sine/sweep/
  ramp/free via the UI's experiment classes, CSV + table export, fast simulated time) and `omtp_cli.py`
  (';'-separated plans, --json report, --port SIMULATOR, --sim-physics). Refuses motion without driver
  + zero. Homing per the user's procedure; firmware 2.4.0 / **protocol 6** adds CFG `HOME_OFFSET_MM`
  (80, config.h — a rig constant, so not hard-coded in Python). Simulator: after an explicit EN 0/ESTOP
  the free wall slides onto its stop (step counter frozen); `output_pending()`. UI now remembers the
  cart & model values and the sensor mouse (by name) — scripts use the same. 72 tests pass.

### Session 8 — 2026-12-05 (digital twin, OMTP-TWIN-REQ Rev. 1.0)
* User request: build the program in the "OMTP Digital Twin: Simulator Requirements" PDF so rig data can be
  compared with simulation in the MSE 281 report. Built in priority order: all P1 and P2 items; P3 not done
  except the cubic spring, ToF option and output-error fit. Reference: `docs/TWIN.md`; trace in
  `docs/REQUIREMENTS_TRACE.md`.
* Core `host/omtp/twin/` (numpy + scipy only): params (provenance, bench vs identified values, configs),
  blocks (M0–M3 + `+block/-block`), solvers (own RK4, exact ZOH), plant (+ torque check), sensors (mouse
  delay/bias/poll/quant, ToF, virtual accelerometer), replay, predict (emulator trajectory, re-analysed),
  identify (free, step, FRF with CI, mass scaling, output error), frf (theory, pointwise, order note,
  describing function solved in closed form, Fc from phase), compare, validate (cross-validation,
  validation table, bookends), preflight, figures (matplotlib Agg), io (envelopes, selectors). CLI
  `host/omtp_twin.py`; UI Twin tab `ui/twin_panel.py`; shared `omtp/filters.py` (UI's moving average and
  Savitzky-Golay now use it).
* Host additions: run tags (UI box, `tag`/`--tag`), `x_raw_mm` column (buffer stores x before the bias
  correction), host provenance lines, `param.sensor_mode`, sweep segment table (start/settled/measurement
  times + settled flag), ramp table times; `omtp/plan.py` (actions, shared with the twin); `omtp_cli.py`:
  `--plan` session files with JSON Lines, `sim_load`, `--dry-run`, mandatory preflight (exit 4), exit codes.
* Fixes found on the way: stick-slip stop now located inside the sub-step (ExactStepper and both twin
  solvers; the old end-of-sub-step stop lengthened the period by up to ~0.2 %, enough to spoil mass-scaling
  identification); scripted steps now wait ≥ 1.2 s at A before firing (the 1 s pre-window included the
  move to A); fast simulator step-locked to the reader thread (`advance_synced`, deterministic, ~5x faster).
* Spec issue: TW-A13's wording ("M2 only if M1 under-predicts") is inverted (M2 never exceeds M1);
  implemented as larger of M1/M2, M2 near resonance once a measured sweep shows M1 over-predicting.
* On the user's four real step runs: replay M1→M2 R² 0.59→0.93; free-decay fit Fc 0.122 ± 0.014 N, viscous
  ζ 0.0059 ± 0.0006 (consistent with the step method); describing function reproduces the −36…−40° phase lag
  at 4 Hz. Starting set `host/params/rig_estimate_20261205.json` (mass ASSUMED 0.5 kg; G0 biased by the
  uncorrected mouse bias — see its notes). No firmware change in this session part. 87 tests pass.
* 2026-12-06, first scripted session with the twin (S2/S3, PC mouse, firmware still 2.3.0 so `home offset=`):
  S2 homed with 80 mm, which the user found too far (rig unplugged mid-sweep); S3 with `home offset=60`
  (user trying 60 mm; HOME_OFFSET_MM in config.h still 80 until confirmed). 30 mm step: G0 0.52, fn 5.59 Hz,
  step-tail Fc 0.25-0.29 N (about double 2026-12-05's 0.12 N), viscous zeta ~0.004. Sweep 4-7.5 Hz, 15 points
  at 1.1 mm, all settled: peak only +9 dB at 5.5 Hz (vs ~+27 dB in the user's earlier sweep) and -74 deg below
  resonance - consistent with the higher friction. Twin: step replay M2 R2 0.98-0.99; sweep with step-tail Fc
  over-predicts sticking above resonance (4Fc/pi ~ k1*1.1 mm); output-error fit on the sweep (Fc 0.25 N,
  c 0.48 N s/m) matches the peak within ~2 dB but falls off too fast above resonance -> single Coulomb Fc
  does not fit both amplitudes; mass is still assumed 0.5 kg. Parameter set host/params/rig_20261206.json.
  Open: EVT FAULT TRAJ_UNDERRUN at the start of both sweeps (sine step queue ran empty, latched) - check with
  16 microsteps. Preflight now implements the TW-A13 evidence rule (params.evidence.measured_peak_ratio).
* 2026-12-06 S4: user picked a 53 mm homing offset (`home offset=53`; config.h HOME_OFFSET_MM still 80 until
  confirmed + reflash). 10 x step 0->30 mm (1000 mm/s, 15000 mm/s^2, record 7 s, back to 0 + 3 s between),
  all completed; runs data/runs/omtp_step_20261206_021245.csv ... _021434.csv, tagged session=S4 (not analysed).
* 2026-12-06 S5: `home offset=43 relax=5`, step 0->+35 mm at 15000 mm/s^2 (G 0.522, fn 5.56 Hz, PO 74 %) and
  0->-35 mm at 10000 mm/s^2 (G 0.542, fn 5.61 Hz, PO 65 %); runs omtp_step_20261206_022505/022514 (session S5).
* Clamps from the user's measurements (firmware 2.5.0 / **protocol 7**, compiled, NOT flashed yet):
  TRAVEL_LIMIT_MM 70 -> 35, HOME_OFFSET_MM -> 40 (user's final choice of true centre), STEP_MAX_ACCEL_MM_S2
  30000 -> 15000 (+x safe; TB6600 at 1.5 A is marginal for the NEMA 23, more current runs warm), new
  STEP_MAX_ACCEL_NEG_MM_S2 = 10000 for steps toward -x (against the spring: skips at 15000), clamped with
  EVT CLAMP reason=STEP_MAX_ACCEL_NEG; host (config, simulator, preflight, Step tab note) and PROTOCOL.md in
  step. Fixed: protocol_defs.h still said protocol 5 after the v6 change (comment only had been edited).
  88 tests pass. Until flashed, scripted homing needs `home offset=40`.
* Firmware 2.5.0 / protocol 7 **flashed** 2026-12-06 and read back (travel 35, step accel 15000 / -x 10000,
  HOME_OFFSET_MM 40, 16 microsteps). Added `docs/SCRIPTING.md`: the operator's handbook for scripted tests
  (rig limits and facts, safety rules, workflow, omtp_cli reference, outputs, file locations, troubleshooting),
  so another Claude instance can run tests; CLAUDE.md points to it.


### Session 9 — 2026-12-06 (web digital twin for the grader, OMTP-WEBTWIN-REQ Rev. 1.0)
* User request: the grader needs an easy-to-use UI version of the simulator, with a clear place in the folder
  structure. Built `OMTP Code/OMTP Digital Twin/`: `OMTP_Digital_Twin.html` (one self-contained file,
  1.35 MB, opens by double-click from file://, no network), generated by `build/build.py` from `src/`
  (`model/` maths only: params, cart, solvers, actuator_stepper, actuator_dcmotor, sensors, frf, identify, sim;
  `ui/`: plot (own canvas plots), anim, widgets, app, tour, tabs 1-5 + Equations).
* Data: `build/pack_data.py` packs the 19 runs of data/runs (resampled, integer um, provenance) and
  host/params/omtp_nominal.json, plus the Python twin's ladder (M0-M3 replay metrics), identification and
  validation table. New parameter set `host/params/omtp_nominal.json` (S4 steps; mass 0.228 kg ESTIMATE from
  parts; configs nominal / ±100 g / damper_on with assumed damper values; evidence from the S3 sweep).
* One `Sim` class runs both the live animation (step per frame) and the plotted record, so they are identical.
  DC motor and rotor model integrated with the cart (operator splitting at h <= 1/(50 f_max)).
* Verification: `build/export_golden.py` (Python solvers.rk4 / frf golden vectors) + `tests/tests.html` +
  `tests/run_browser_tests.py`: 57 checks ALL PASSED - JS RK4 = Python to ~1e-13, RK4 vs analytic 2.6e-9
  over 10 s, FRFs 1e-16, pointwise exact, RC -3.0103 dB / -45 deg, replay M2 R2 within 0.0023 of Python on all
  19 runs, 10 s record 27 ms, page interactive 0.3 s, no console errors or network requests. Screenshots of
  every tab (light/dark) in `OMTP Digital Twin/tests/screenshots/`.
* User review: belt idler moved to the cart's right-hand side (between the cart and the moving wall); the
  Friction and Cart parameters sections are greyed out with the reason when the subsystem is the DC motor alone
  or the sensor chain (they stay live when the DC motor drives the cart as the actuator).
* Open: team names placeholder in the README/About; W-T8 on a real display (`--fps-seconds 60 --headed`);
  manual `tests/UI_CHECKLIST.md` in Edge/Firefox; mass-scaling runs (tab 5 accepts the three fn values).
* Before the paper's tests (user request): every pre-paper file was moved out of data/runs and data/twin into
  `data/reference/2026-12-05_06_commissioning/` (runs/ = 18 steps + the S3 sweep and its table; twin/ = the S5
  replay job), with a README listing each session. data/runs and data/twin are now empty (.gitkeep). The run
  CSVs stay git-ignored (`data/reference/*/runs/*.csv` added to .gitignore). host/params unchanged
  (omtp_nominal still points at the S4 file names). `pack_data.py --runs-dir DIR` packs another folder and
  refuses an empty pack; the web page still embeds the commissioning runs until it is re-packed with the paper runs.

## 2026-12-06/07 — paper tests P1, P2, P3 recorded

Ran 18:52 to 00:37, one test at a time with a review of each plot (`data/handoff/2026-12-06_paper_tests/run_test.py`).
100 accepted files are in `data/runs/` (index: `data/runs/INDEX.md`) and 27 rejected files are in the handoff folder's
`discarded/`. P3 became damper 1+1 + 100 g (one magnet broke, and the magnets-only cart barely tracked); the
magnets-only runs are kept as a partial extra configuration. Bookend f_d: P1 6.63 Hz, P2 5.53 Hz, P3 5.02 Hz, which
confirms a moving mass of about 0.229 kg. Magnification depends on amplitude (friction). The deviations, issues
and findings are in `data/handoff/2026-12-06_paper_tests/HANDBACK.md`. Not committed yet.

**Clean-up (2026-12-07):** the hand-off folder `data/handoff/2026-12-06_paper_tests/` was deleted, including its
plans, status and hand-back notes, helper scripts, review plots, logs and the 27 discarded CSVs. The run log moved to
`data/runs/RUNLOG.md`. The 100 accepted CSVs in `data/runs/` are no longer git-ignored and go into the repository.
