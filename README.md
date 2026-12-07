<h1 align="center">OMTP: Oscillatory Motion Test Platform</h1>

<p align="center">
  <img src="docs/SolidWorks_Visualize_Render/SolidWorks_Visualize_Render.jpg" alt="OMTP CAD render: stepper-driven moving wall, spring-mounted cart on aluminum rails, copper eddy-current dampers and height-adjustable end towers" width="900">
</p>

<p align="center">
  <b>An open-source, single-axis spring–mass–damper rig that turns textbook vibration curves into real measured data.</b><br>
  Stepper-driven base excitation · eddy-current damping · scripted tests · Python and web digital twins · CAD, BOM, firmware, data and report included
</p>

---

## Why this exists

Free response, step response and frequency response are taught everywhere, but almost always as equations and simulated
plots. OMTP is a physical machine that produces those curves:
- a cart oscillates between two springs;
- a stepper motor moves the far end of one spring with a known input;
- the cart's position is recorded at 1 kHz.

A digital twin then replays every recorded test through the model, so each difference between the textbook and the
hardware can be measured and explained.

OMTP was built as an MSE 281 (Modelling of Mechatronic Systems) final project at Simon Fraser University, with the
instructor's permission to replace the standard OSCAR project. The design is fully open, so that students, instructors
and hobbyists can build one, reproduce the results and extend it.

## Where to start

| I want to… | Go to |
|---|---|
| **Try the model without any hardware** | [`OMTP Digital Twin/OMTP_Digital_Twin.html`](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/OMTP%20Digital%20Twin/OMTP_Digital_Twin.html). Download it and double-click it: it opens in any browser, offline, with no install. See its [README](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/OMTP%20Digital%20Twin/README.md). |
| Read the results | The final report in [`OMTP V1/Report/`](OMTP%20V1/Report/) |
| Look at the measured data | [`data/runs/`](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/data/runs/): 100 CSV files, with the [index](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/data/runs/INDEX.md) and the [run log](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/data/runs/RUNLOG.md) |
| Build or run the rig | [Software README](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/README.md) and [user guide](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/docs/USER_GUIDE.md) |
| Script a test session | [`docs/SCRIPTING.md`](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/docs/SCRIPTING.md) |
| Use the Python digital twin | [`docs/TWIN.md`](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/docs/TWIN.md) |

## What it can do

| Test | What it measures |
|---|---|
| **Free response** (hand release, wall fixed) | Damped frequency, viscous damping and Coulomb friction from the decay envelope |
| **Step response** (wall step of up to ±30 mm) | Static gain and the k₁/k₂ split, decay, overshoot |
| **Sines** | Gain and phase at one frequency, and their dependence on amplitude |
| **Stepped-sine sweeps** | FRF magnitude and phase, measured once each point has settled; −90° crossing |
| **Frequency ramps (chirps)** | Continuous FRF, and the effect of sweep rate |

Configurations change by adding 100 g of ballast and by fitting magnets (eddy-current damping). Tests can be run from
the desktop UI, or written as plain-text plans and run by `omtp_cli.py`. Every plan is checked first by a preflight
that predicts the motion with the twin and refuses any plan that would exceed a limit.

## How it works

```
NEMA 23 ─► GT2 belt ─► moving wall ─► spring k₁ ─► cart (m) ─► spring k₂ ─► fixed wall
                                                     │
                                       eddy-current damping c to ground
```

- **Base excitation.** The stepper positions the *end of a spring*, never the cart itself, so the cart responds
  freely through the springs. Because a stepper is a stiff position source, the commanded wall trajectory x<sub>in</sub>(t)
  is the input, with no extra sensor.
- **Oscillator.** The cart rides on four 20T idler wheels running on the 0.085 in edge of two aluminum angle rails. The
  wheel flanges straddle the edge to guide the cart sideways. Pre-tensioned extension springs connect the cart to the
  moving wall and to the fixed wall. The rail height is adjustable, so the springs can carry most of the cart's weight and
  the wheels only just touch the rails.
- **Damping.** C110 copper bars on the outer rail faces, with N52 magnets on the cart, produce contactless,
  velocity-proportional eddy-current drag. The tests used one magnet per side (1 + 1).
- **Sensing.** A Logitech G502 gaming mouse looks up at a plate under the cart at 800 CPI (0.032 mm per count).
  - It is read either by the ESP32-S3's USB host port or by the PC. The paper tests read it on the PC, which polled it
    at about 125 Hz.
  - The mouse replaced two earlier sensors: an AS5600 encoder on a belt loop, which added too much friction, and a
    VL6180X time-of-flight sensor, which was too noisy. A contactless linear magnetic encoder is the recommended upgrade.
- **Electronics.**
  - An ESP32-S3 generates the step pulses in hardware, samples the wall command and the cart position on one 1 kHz
    clock, and streams them to the PC.
  - Every limit (travel, speed, acceleration) is set once, in the firmware's `config.h`.

The governing model is a classical second-order system with Coulomb friction. Damping acts relative to ground, so the
transfer function has no zero:

```
m·ẍ + c·ẋ + F_c·sgn(ẋ) + (k₁ + k₂)·x = k₁·x_in(t)

X/X_in = k₁ / (m·s² + c·s + k₁ + k₂)        ω_n = √((k₁ + k₂)/m)        ζ = c / (2√((k₁ + k₂)·m))
```

## Results in brief

From the paper tests of 2026-12-06/07 (three configurations, every test twice, 100 accepted data files):

- **Mass scaling** gives k = k₁ + k₂ = 400 ± 3 N/m, an effective moving mass of 229 ± 2 g (the parts estimate was
  228 g) and a magnet assembly of 59 ± 1 g. The measured damped frequencies (6.65, 5.54 and 5.11 Hz) agree with these
  values within 0.1 %.
- **The static gain** G = 0.511 splits the stiffness into k₁ ≈ 204 N/m and k₂ ≈ 195 N/m.
- **Coulomb friction (0.10–0.26 N) dominates the damping.** Every decay envelope is a straight line, not an
  exponential. Most of the friction comes from the mouse touching the sensor plate. The viscous damping ratio is only
  0.002–0.03, even with the magnets fitted.
- **Friction explains the main differences from the linear model:**
  - a 50–80° phase lag far below resonance;
  - resonance peaks that depend strongly on drive amplitude;
  - overshoot-based damping ratios that are 10–40 times too high.
- **Digital-twin model ladder:** adding Coulomb friction to the identified linear model raises the median step-replay
  R² from 0.86 to 0.99, and cuts the sweep error from 6.1 dB / 50° to 1.1 dB / 11°.

## Key specifications

| | |
|---|---|
| Wall travel | ±35 mm about the homed centre (firmware limit) |
| Drive | NEMA 23 (57HS112, 3 N·m), TB6600 driver, 20T GT2 pulley (40 mm/rev), 16 microsteps (0.0125 mm/step) |
| Wall speed / acceleration | Steps: 1000 mm/s, 15 000 mm/s² (+x), 10 000 mm/s² (−x). Sines: 450 mm/s, 8000 mm/s² |
| Natural frequency | 5.1–6.7 Hz over the configurations tested |
| Position sensor | Logitech G502 HERO mouse, 800 CPI (0.032 mm), read by the ESP32-S3 USB host or by the PC |
| Sample rate | 1 kHz telemetry; wall command and cart position on one clock |
| Damping | Eddy current: C110 copper bars on the rails, N52 40 × 10 × 5 mm magnets on the cart (1 + 1 tested) |
| Controller | ESP32-S3 N16R8 DevKitC-1 (Arduino IDE), USB serial at 921 600 baud to a Python host |
| Power | 36 V 5 A supply for the driver; the ESP32-S3 and the mouse run from USB |
| Cost | $367.67 CAD in parts used |

## Repository structure

```
├── README.md, LICENSE
├── docs/                                 Renders and images for this README
└── OMTP V1/
    ├── CAD/                              SolidWorks parts and assemblies
    │   ├── 00_Reference/                 Vendor and off-the-shelf models (NEMA 23, pulleys, idlers, MGN12 rail, angle, spring)
    │   ├── 10_Frame/                     Wooden base, base mounts, leveling screws and shelves, motor mount, top covers
    │   ├── 20_Drive/                     Drive belt, belt clamp, idler bushing, pulley tower, moving wall and its carriage
    │   ├── 40_Cart/                      Cart body, offset plate, wheel bushings, spring hooks
    │   ├── 50_Sensor/                    Mouse holder (current) and the earlier AS5600 belt-loop sensor
    │   ├── 60_Damper/                    Copper damping plate, magnets and magnet holder
    │   ├── 70_Electronics/               Electrical box assembly and wire-management strap
    │   ├── 90_Exports/                   Generated STL, STEP and DXF files
    │   ├── 99_Archive/                   Superseded revisions
    │   ├── 100_Main_Assembly/            Master_Assembly.SLDASM (top-level assembly)
    │   └── FORMAT/                       Folder and part-numbering scheme
    ├── Concept, Parts, and Bill of Materials/   Concept overview (present and old revisions), OMTP_BOM.pdf
    ├── Electrical/                       Wiring diagram V2 (superseded; V3 is in OMTP Code/docs/reference/)
    ├── Report/                           Final report, figures, analysis scripts and outputs
    ├── Firmware and code/
    │   ├── OMTP_Software_Requirements updated.pdf/.docx
    │   └── OMTP Code/
    │       ├── OMTP Digital Twin/        Web digital twin: OMTP_Digital_Twin.html (open this), sources, build, tests
    │       ├── firmware/OMTP_Firmware/   ESP32-S3 sketch (config.h holds every rig constant)
    │       ├── host/                     Python UI (run_omtp.py), scripting CLI (omtp_cli.py), Python twin (omtp_twin.py),
    │       │                             device simulator, analysis, tests; params/ holds the parameter sets
    │       ├── data/runs/                The paper data (100 CSVs) with INDEX.md and RUNLOG.md
    │       ├── data/reference/           Commissioning runs of 2026-12-05/06 (README; CSVs kept locally)
    │       ├── docs/                     PROTOCOL, USER_GUIDE, SCRIPTING, TWIN, REQUIREMENTS_TRACE, reference/ (wiring V3)
    │       ├── tools/                    Firmware build and test scripts (PowerShell)
    │       └── PROJECT_LOG.md            Design decisions and session history
    └── _Archive_/                        Earlier concept and parts list
```

## Getting started

1. **Try the twin first.** Open
   [`OMTP_Digital_Twin.html`](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/OMTP%20Digital%20Twin/OMTP_Digital_Twin.html)
   in a browser. It contains the model, the rig's recorded runs and a guided tour (**? Tour**).
2. **Open the CAD.** The top-level assembly is
   [`Master_Assembly.SLDASM`](OMTP%20V1/CAD/100_Main_Assembly/Master_Assembly.SLDASM), and each subsystem has its own
   folder under [`OMTP V1/CAD/`](OMTP%20V1/CAD/).
3. **Build the hardware.**
   - Order the parts in the [bill of materials](OMTP%20V1/Concept,%20Parts,%20and%20Bill%20of%20Materials/OMTP_BOM.pdf).
     The N52 magnets and C110 copper bars are not yet in the BOM; they are listed in the final report's Table 6.
   - Print the parts from [`90_Exports/`](OMTP%20V1/CAD/90_Exports/).
   - Wire the electronics following
     [wiring diagram V3](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/docs/reference/WiringDiagram_V3.pdf).
4. **Flash the firmware and run the UI.** Follow the quick start in the
   [software README](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/README.md). In short:
   - flash `firmware/OMTP_Firmware/` with the Arduino IDE (board **ESP32S3 Dev Module**, library **FastAccelStepper**);
   - install `host/requirements.txt`;
   - run `py host/run_omtp.py`.

   The UI also runs against a built-in simulator, with no hardware.
5. **Home and calibrate.** Home the wall with the spring (`home relax=5`), which sets the same spring preload for
   every session. Then follow the [user guide](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/docs/USER_GUIDE.md).

## Documentation

- **[Concept overview (present revision)](OMTP%20V1/Concept,%20Parts,%20and%20Bill%20of%20Materials/Oscillation_Rig_Concept_present.pdf):**
  architecture, subsystems, model and design constraints. The [older revision](OMTP%20V1/Concept,%20Parts,%20and%20Bill%20of%20Materials/Oscillation_Rig_Concept_old.pdf) is kept for reference.
- **[Software requirements (Rev. 1.1)](OMTP%20V1/Firmware%20and%20code/OMTP_Software_Requirements%20updated.pdf)**
  ([.docx](OMTP%20V1/Firmware%20and%20code/OMTP_Software_Requirements%20updated.docx)): firmware and UI requirements,
  analysis methods and calibration. The [requirements trace](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/docs/REQUIREMENTS_TRACE.md)
  maps each requirement to the code.
- **[Wiring diagram V3](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/docs/reference/WiringDiagram_V3.pdf):** ESP32-S3,
  TB6600, stepper, USB mouse and power connections.
- **[Serial protocol](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/docs/PROTOCOL.md)**,
  **[scripting](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/docs/SCRIPTING.md)** and
  **[Python twin](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/docs/TWIN.md)** references.
- **[Bill of materials](OMTP%20V1/Concept,%20Parts,%20and%20Bill%20of%20Materials/OMTP_BOM.pdf):** parts, suppliers and
  prices (CAD).
- **[Project log](OMTP%20V1/Firmware%20and%20code/OMTP%20Code/PROJECT_LOG.md):** design decisions and the history of
  every test session.

## Project status

The rig is built, programmed and tested. The paper data set is recorded, and the final report is written.

- [x] Concept and architecture
- [x] Mechanical design (CAD)
- [x] Build and assembly
- [x] Firmware (ESP32-S3, v2.5.0)
- [x] Python UI, scripting CLI and device simulator
- [x] Digital twin (Python reference and self-contained web page)
- [x] Validation against the model (mass scaling, decays, FRFs, model ladder)
- [ ] Re-pack the web twin with the paper runs and the identified parameter set (`omtp_paper_20261207`)
- [ ] Contactless linear encoder in place of the mouse
- [ ] Stronger damper (2 + 2 magnets, smaller gap)
- [ ] Demo video with live plots

## Safety

- **N52 magnets** pinch skin and shatter if they snap together (one of ours broke this way). Slide them apart sideways,
  and keep them away from electronics, cards and pacemakers.
- **Moving parts:** keep hands clear of the belt drive and the cart during powered tests.
- **36 V supply:** wire and fuse it properly, and disconnect power before rewiring.
- **Travel limits** are enforced by the firmware. Do not raise them in `config.h` without checking the clearances to the
  end stops.

## Acknowledgements

Inspired by the OSCAR teaching rig used in MSE 281 (Modelling of Mechatronic Systems) at Simon Fraser University. OMTP is
an independent design, built with the permission of Dr. Farid Golnaraghi.

## License

See [`LICENSE`](LICENSE).

- **Hardware** (CAD, BOM, drawings): [CERN-OHL-P v2](https://ohwr.org/cern_ohl_p_v2.txt)
- **Software** (firmware, UI, digital twins): [MIT](https://opensource.org/licenses/MIT)
- **Documentation, data and media:** [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
