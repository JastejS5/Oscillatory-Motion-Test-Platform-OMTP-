# OMTP Software — User Guide (v2: ESP32-S3 + USB mouse sensor)

This guide covers setting up, flashing, operating and calibrating the OMTP software.
For the serial protocol see `PROTOCOL.md`; for which requirement is implemented where see
`REQUIREMENTS_TRACE.md`.

---

## 1. Hardware (from `reference/WiringDiagram_V3.pdf`)

| ESP32-S3 DevKitC-1 (N16R8) | Connects to |
|---|---|
| GPIO4 | TB6600 **PUL+** (step) |
| GPIO5 | TB6600 **DIR+** |
| GPIO6 | TB6600 **ENA+** |
| GND | TB6600 PUL−, DIR−, ENA− (jumpered together) |
| GPIO20 / GPIO19 | mouse USB **D+ / D−** (native USB, used as USB host) |
| 5V / GND | mouse VBUS / GND |
| **UART** USB port | PC (power + serial) |
| GPIO8 / GPIO9 | optional **VL6180X** ToF SDA / SCL (VIN → 3V3, GND → GND; GPIO0/CE and GPIO1 unconnected) |

* Leave the board's native **"USB"** connector **empty**: it shares GPIO19/20 with the mouse.
* **The cart sensor is a USB optical mouse** reading the cart along one axis (Y by default).
  The AS5600 is retired (its old driver is kept in `firmware/archive/as5600_v1/`).
* **TB6600 DIP switches:** SW1–SW3 = **8 microsteps** (table printed on your driver),
  SW4–SW6 = motor current. Another microstep setting → change `MICROSTEPS` in `config.h`.
* The firmware boots with the driver **released**. If the motor is free while the UI says
  *Driver: ON*, set `ENABLE_ACTIVE_LEVEL = HIGH` in `config.h`.

## 2. Firmware

### Upload (Arduino IDE 2.x)
1. *Boards Manager*: **esp32 by Espressif Systems** (3.x). *Library Manager*: **FastAccelStepper**.
2. Open `firmware/OMTP_Firmware/OMTP_Firmware.ino`.
3. *Tools*:
   * Board: **ESP32S3 Dev Module**
   * USB Mode: **USB-OTG (TinyUSB)**
   * USB CDC On Boot: **Disabled**
   * Flash Size: **16MB**, PSRAM: **OPI PSRAM**
   * Port: the COM port of the board's **UART** connector
4. Upload. In the Serial Monitor (921600 baud) you should see the banner, the `CFG` block,
   `READY OMTP 2.0.0 2` and `EVT SENSOR status=DISCONNECTED`, then
   `EVT SENSOR status=CONNECTED vid=… pid=… interval_ms=…` once the mouse is plugged in.

Command line: `.\tools\build_firmware.ps1` (compile) or `.\tools\build_firmware.ps1 -Port COM7`
(compile + upload) — it uses exactly these settings.

Compiling for the wrong board stops with *"OMTP firmware v2 needs an ESP32-S3"*.

### Configuration (`config.h`)
All rig constants live in `firmware/OMTP_Firmware/config.h`; the UI reads them at connection.
New in v2:

| Constant | Meaning |
|---|---|
| `MOUSE_CPI` | mouse counts per inch ("DPI"); mm per count = 25.4 / CPI. Calibrate (§4). |
| `MOUSE_AXIS` | 1 = Y (forward/back, default), 0 = X |
| `SENSOR_DIRECTION` | ±1 so the cart's +x matches the wall's +x |
| `PHASE_DELAY_S` | phase correction with the mouse on the ESP32 |
| `PC_MOUSE_PHASE_DELAY_S` | phase correction with the mouse on the PC |

The same `MOUSE_CPI` / axis / direction are used in both sensor modes, so calibrate once.

### Talking to it by hand (Serial Monitor, 921600 baud, "Newline")
```
WD 0            <- turn the host watchdog off first
EN 1
JOG +1          ... JOG 0
ZERO_MOTOR
STREAM 1 100    <- telemetry at 10 Hz so it is readable
STATUS          <- includes sensor=CONNECTED vid pid interval_ms reports
SINE 5 2 10
STOP
```

## 3. Host UI

```powershell
cd host
pip install -r requirements.txt
python run_omtp.py
```

### Window layout
* **Toolbar row 1:** port (USB adapters first, then **SIMULATOR** and **PC MOUSE ONLY**),
  Connect, live x_cmd / x read-out, sample rate, dropped samples.
* **Toolbar row 2 — Cart sensor:** where the sensor mouse is plugged in (see below).
* **Status chips:** Connection, Driver, Motor zero, **Sensor**, motion State, Faults.
* **Left — Machine (every mode):** enable/disable, *Set motor zero*, *Zero sensor*, hold-to-jog,
  **STOP** (also Esc), **E-STOP**, *Clear latched faults*; *Cart & model* (mass m, k1, k2, c).
* **Middle — tests:** Free, Step, Sine, Sweep, Calibration.
* **Right — plots:** *Live*, *Run analysis*, *Bode*.
* **Bottom — Messages:** commands, replies, **clamps (orange)** and **rejections (red)**.

### Cart sensor: mouse on the ESP32 or mouse on the PC
Choose in **Cart sensor** (toolbar row 2):

* **Mouse on ESP32 (USB host)** — the normal set-up. The ESP32 reads the mouse and stamps
  it on the same clock as the wall (best timing). The *Sensor* chip shows *ESP32 mouse OK* or
  *NO MOUSE*; hover for the mouse's VID/PID and polling interval.
* **ToF on ESP32 (VL6180X, no contact)** — the time-of-flight sensor on GPIO8/9 measures the
  cart's distance without touching it, at the cost of precision: whole-millimetre steps ×
  `TOF_RANGE_SCALING` (default 2 → 2 mm steps, ~200 mm range), ~50 Hz (`TOF_PERIOD_MS` 20),
  and a larger delay (`TOF_PHASE_DELAY_S`). Mount it so the whole cart travel stays in range
  and the target is light-coloured and flat. Use the **Moving average** (up to 10) and a
  larger *Peak noise threshold* (2–3 mm) for free responses. If no VL6180X answers, the program
  says so and goes back to the mouse. The *Sensor* chip shows *ToF OK* / *ToF: no target*.
* **Mouse on PC (direct)** — for now, before the mouse is wired to the ESP32. The PC reads
  the mouse with Windows Raw Input (as in `mouse_y_sensor.py`); the ESP32 only drives the
  stepper. The program maps the mouse onto the ESP32's clock automatically, so x and x_cmd
  still share one time base.
  1. Plug the sensor mouse into the PC.
  2. Select it in the mouse list, or press **Detect** and move *only the sensor mouse* for
     3 s. (Your desk mouse is ignored — the readings use only the selected device.)
  3. Optional **Lock cursor during tests**: the sensor mouse also moves the Windows pointer;
     with this ticked the pointer is frozen while a test runs. **SPACE** (or Esc) releases it.
  The *Sensor* chip shows *PC mouse N Hz* (reports in the last second; 0 while it is still).
* **Port "PC MOUSE ONLY"** — no ESP32 connected at all: the PC mouse is read and plotted and
  the free-response test works, but there is no motor (enable is refused).

The sensor cannot be switched while a test is running (a run never mixes two sensors).

### Starting and stopping tests
* Pressing **Start** (or *Arm*, *Move to A*, *Start sweep*) **always works**: a test that is still
  running is ended first; if the wall is still moving (e.g. a sine ramping down) the new test
  starts automatically as soon as it has stopped.
* Starting a test switches to the **Live** plot and makes it follow live data (a sweep shows
  its Bode plot instead).
* **STOP** (or Esc): a sine ramps down and keeps its measurement; a test that is only waiting
  (armed step, armed free response, sweep, shuttle) is ended.

### Live plots and graph navigation
Controls above the plots:
* **⏸ Pause / ▶ Follow live** — pause to browse the last 5 minutes; *Follow live* returns.
* **Window** — seconds shown while following.
* **Vertical scaling** — auto-scale to the visible window or to the whole record.
* **Moving average** — **1 to 10 samples**, applied to **position, velocity and acceleration**
  (1 = off). It is centred, so it smooths without shifting the curves in time. Tick
  **also for analysis** to apply the same average to x before the free/step/sine analyses.
* **Savitzky–Golay** — the window used to differentiate x into v and a (Req. 6.1).

Mouse and keyboard on any graph (Live, Run analysis, Bode), as in `mouse_y_sensor.py`:

| Action | Effect |
|---|---|
| Wheel | zoom time (around the cursor) |
| Ctrl + wheel | zoom vertical |
| Shift + wheel / Alt + wheel | scroll time / scroll vertical |
| Drag | pan (Shift + drag: time only) |
| Wheel or drag on the axis numbers | scale that axis (drag up/right = zoom in) |
| Arrows · + / − · PgUp / PgDn | pan · zoom time · zoom vertical |
| Double-click or R | reset (Live: follow live again) |
| Right-click | pyqtgraph menu (export image/CSV, …) |

Zooming or panning time on the Live plot pauses it automatically; use the **Scroll time**
slider to move through the paused record. Below the plots, each graph has **min / max** boxes
(type a range, press Enter), **+ / −** and **Auto**.

### First steps after connecting
1. Pick the cart sensor (and the mouse, in PC mode). 2. Enable the driver. 3. Jog the wall to
the centre. 4. *Set motor zero*. 5. *Zero sensor* with the cart at rest. 6. Enter the cart mass.

### Tests
* **Free response (§6.2):** *Arm & record*, displace the cart, hold, release. Td, ωd, δ, ζ, ωn,
  k_eff, c and the peaks used are shown; a linear envelope fit estimates Coulomb friction.
* **Step (§6.3):** A and B → *1. Move to A* → *2. Start step*. **Step speed** and **Step acceleration**
  default to MAX_SPEED / MAX_ACCEL and go up to STEP_MAX_SPEED_MM_S / STEP_MAX_ACCEL_MM_S2 (config.h); the
  motor RPM and the peak speed the step can reach over |B − A| are shown. Above the normal limits check for
  lost steps (the wall must return to its mark). PO, ζ, tp, Td, ωd, ωn, k_eff, c, G, k1, k2, rise and 2 % settling time.
  **Damping ζ from**: *Log decrement* (default), *Viscous + friction fit* (separates rolling/sliding
  friction from viscous damping — use it when the result warns that the peaks fall linearly) or *PO*;
  **Peaks used**: all, or the first 2-10 after the wall stopped. Changing either re-analyses the last step.
* **Sine (§6.4):** f and A (A limited per FW-8). **Run mode**: *Automatic* (stops after a
  steady-state measurement), *Fixed run time* (set **Run time** in seconds: the ESP32 runs the
  nearest whole number of full-amplitude cycles, shown next to the box, then ramps down; the
  result uses the last full-amplitude cycles), or *Manual test* (run until Stop).
  X/Xin, raw phase, phase corrected with the active sensor's delay, model phase.
* **Sweep (§9):** stepped sine over a frequency list → Bode plot with the model. Each point
  moves on as soon as the response is steady, or after **Max settle time per point**
  (default 10 s), then measures over ≥ 2 s. Expect ~15 s for a 0.5 Hz point, ~5 s at 8 Hz.

Mouse notes: a mouse reports only when it moves, at its polling rate (125–1000 Hz), in steps
of 25.4/CPI mm (0.032 mm at 800 CPI). A 1000 Hz "gaming" mouse gives the cleanest data; use
the moving average if the curves look stepped. If the *Faults* chip shows *mouse report
saturated*, the cart moved more counts per report than the mouse can send — use a lower CPI
or a higher polling rate.

* **Ramp (continuous frequency ramp):** start frequency, stop frequency, **ramp rate in Hz/s**
  and a maximum amplitude. The ESP32 sweeps the frequency continuously (up or down) and
  lowers the amplitude automatically as the frequency rises; *This run* shows the amplitude
  at both ends and the duration. Gain and phase curves build up live on the **Bode** tab
  (as lines, next to the stepped-sweep points and the model); the table gives the peak
  ratio, the frequency at the peak and where the phase crosses −90°. **Rate matters:** a
  ramp is only close to the steady-state response when it is slow compared with the rig —
  near resonance about `π·ζ²·fn²` Hz/s or less. With a model or a free-response result the
  tab shows that recommended rate and warns when you exceed it (a fast ramp reads the peak
  low and late, with ripple after resonance). STOP ramps down and keeps the part measured.
  Needs firmware 2.1.0 (protocol 3).

### Export / re-analysis
*Export run to CSV…* writes the record + configuration + parameters + results (and the
moving-average length if it was used for the analysis). *File → Open run CSV and re-analyse…*
repeats an analysis offline.

### Simulator
Port **SIMULATOR** runs everything without hardware (virtual cart with springs, damping,
friction and a mouse-resolution sensor). The *Simulator* box can displace the cart by hand
and change the physics.

### Scripted runs (command line)
`host/omtp_cli.py` runs a plan of actions over one connection with the same code as the UI, e.g.

    cd host
    py -3.14 omtp_cli.py "home; step 0 20 speed=1000 accel=15000 repeat=2 back=1"
    py -3.14 omtp_cli.py --port SIMULATOR "home; sweep 4 7 12 1"      (try it on the simulator)

Press **Disconnect** in the UI first (one program per port). `py -3.14 omtp_cli.py --help` lists the
actions (status, home, goto, step, sine, sweep, ramp, free, ...). **home** sets the true motor zero:
driver off, the spring pulls the wall onto its end stop, then the wall moves `HOME_OFFSET_MM` (config.h)
back to the centre. Runs are saved to `data/runs/` and open in the UI (*File → Open run CSV*). The UI's
saved settings apply (mouse direction, bias correction, sensor mouse, mass and model, step damping).

### Run tags and the digital twin
**Run tags** (left column): configuration, added mass, damper, session, role (bookend_start / test /
bookend_end), note. They are written into every export (`# tag.*`) and tell the twin which mass and
damper the run had. The **Twin** tab (right) compares the rig with models M0–M3: pick a parameter set
(`host/params/`), a level and blocks (friction on/off and an Fc slider), then *Replay* a recorded run or
*Run* a predicted test. Views: time (overlay and residual), frequency (model Bode with measured points;
click for the pointwise ζ/ωn), s-plane, virtual sensors (accelerometer and RC filter) and an animation of
the measured and twin carts. Every view exports a report-style figure and its data. The same functions
run from the command line (`py -3.14 omtp_twin.py --help`, reference: `docs/TWIN.md`).

## 4. Calibration (Requirements §7) — Calibration tab
1. **Motor travel** → `MOTOR_MM_PER_REV`.
2. **Sensor travel** → `MOUSE_CPI` (mouse modes) or `TOF_GAIN` (ToF mode): zero the sensor,
   move the cart a known distance; the helper prints the corrected constant for the active mode.
   ToF direction: if x decreases when the cart moves +x, set `TOF_DIRECTION = -1`.
3. **Phase delay** → `PHASE_DELAY_S` (mouse on the ESP32), `TOF_PHASE_DELAY_S` (ToF) or
   `PC_MOUSE_PHASE_DELAY_S` (mouse on the PC) — the helper writes the one for the active mode. Run it in each
   mode you use.
4. **Speed / acceleration limits**: back-and-forth test at MAX_SPEED / MAX_ACCEL.
5. **Sensor slip check**: mark, run, return, compare (< 0.1 mm).

Direction set-up: jog +; if the wall moves the wrong way, `MOTOR_DIRECTION = -1`. Push the
cart in +x; if x decreases, `SENSOR_DIRECTION = -1`.

## 5. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| "No OMTP firmware answered" | Wrong port (use the **UART** connector's port), firmware not uploaded, or the Serial Monitor is open. |
| Sensor: NO MOUSE (ESP32 mode) | Check D+ → GPIO20, D− → GPIO19, 5 V and GND; the native "USB" connector must be empty; `Tools > USB Mode = USB-OTG (TinyUSB)`, `USB CDC On Boot = Disabled`. |
| "No VL6180X found" / Sensor: NO ToF | Check SDA → GPIO8, SCL → GPIO9, 3.3 V and GND; the firmware re-checks every 2 s. |
| Sensor: ToF: no target | The cart is outside the ToF range or the surface reflects poorly; move/aim the sensor, add a light card on the cart, or raise `TOF_RANGE_SCALING`. |
| `EVT SENSOR status=UNSUPPORTED` | The device has no relative X/Y input (not a mouse, or an unusual one); try another mouse. |
| `EVT FAULT code=USB_HOST_INSTALL_FAILED` | Wrong Tools settings (see above). |
| Sensor: PC: select mouse | Choose the sensor mouse or press Detect and move it. |
| Desk mouse moves the plot | The wrong device is selected — press Detect and move only the sensor mouse. |
| x is stepped / noisy | Increase *Moving average*; prefer a 1000 Hz mouse. |
| Driver chip ON but the motor is free | Flip `ENABLE_ACTIVE_LEVEL`. |
| Motion stops after ~1 s in the Serial Monitor | Host watchdog: send `WD 0` first. |
| Steps lost at high speed | Lower `MAX_SPEED_MM_S` / `MAX_ACCEL_MM_S2`; check TB6600 current; 3.3 V drive into the 5 V optos may need a buffer (Concept §5.6). |
