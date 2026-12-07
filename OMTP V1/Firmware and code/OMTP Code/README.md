# OMTP — Oscillatory Motion Test Platform: software

Firmware for the ESP32-S3 DevKitC-1 and a desktop UI for the PC that together run the OMTP
spring–mass–damper rig: free response, step input and sinusoidal (frequency-response)
tests, with live plots, analysis, calibration helpers and CSV export.

| | |
|---|---|
| Firmware | `firmware/OMTP_Firmware/` — Arduino IDE, board **ESP32S3 Dev Module** (ESP32-S3 DevKitC-1 N16R8) |
| Cart sensor | a **USB optical mouse** — on the ESP32-S3's USB host pins, or on the PC (toggle in the UI) |
| Host UI | `host/` — Python 3.10+, PySide6, pyqtgraph |
| Serial protocol | `docs/PROTOCOL.md` |
| How to use it | `docs/USER_GUIDE.md` |
| Requirement → code map | `docs/REQUIREMENTS_TRACE.md` |
| Project status / decisions | `PROJECT_LOG.md` |
| **Digital twin for the grader (web)** | `OMTP Digital Twin/OMTP_Digital_Twin.html` — double-click; see `OMTP Digital Twin/README.md` |
| Digital twin (Python, analysis engine and reference) | `host/omtp/twin/`, `host/omtp_twin.py` — see `docs/TWIN.md` |
| Original specs, wiring (current: `WiringDiagram_V3.pdf`), render | `docs/reference/` |

## Quick start

### 1. Upload the firmware (once)
1. Arduino IDE 2.x → *Boards Manager* → install **esp32 by Espressif** (3.x).
2. *Library Manager* → install **FastAccelStepper** (the only extra library).
3. Open `firmware/OMTP_Firmware/OMTP_Firmware.ino`.
4. *Tools*: Board **ESP32S3 Dev Module**, USB Mode **USB-OTG (TinyUSB)**, USB CDC On Boot
   **Disabled**, Flash Size **16MB**, PSRAM **OPI PSRAM**; port = the board's **UART** connector.
   **Upload**.

Or from PowerShell: `.\tools\build_firmware.ps1 -Port COM7` (same settings).
All tunable constants are in `firmware/OMTP_Firmware/config.h`.

### 2. Run the UI
```powershell
cd host
pip install -r requirements.txt
python run_omtp.py
```
Choose the ESP32's COM port (or **SIMULATOR** to try everything without hardware, or
**PC MOUSE ONLY** for just a mouse on the PC) and press **Connect**. In the second toolbar row
pick where the sensor mouse is plugged in: **Mouse on ESP32** or **Mouse on PC** (then select
the mouse or press **Detect** and move it). The UI reads the limits and calibration from the
firmware automatically.

### 3. Before any test
1. **Driver: OFF → ON** (enable the TB6600).
2. Hold **Jog −/+** to bring the moving wall to the centre of its travel.
3. **Set motor zero**, then **Zero sensor**.
4. Enter the cart's moving mass *m* (needed for k and c).
5. Pick a tab: **Free**, **Step**, **Sine**, **Sweep** or **Calibration**.

**STOP** (or the Esc key) stops any motion smoothly; **E-STOP** stops at once and releases
the motor.

## Folder map

```
OMTP Code/
├── OMTP Digital Twin/     ← web digital twin (MSE 281 submission): open OMTP_Digital_Twin.html
├── firmware/              ← ESP32-S3 firmware (Arduino sketch); config.h holds the rig constants
├── host/                  ← PC software: control UI, scripting (omtp_cli.py), Python digital twin (omtp/twin)
├── data/runs/             ← recorded rig runs for the paper (CSV); data/twin/ = Python twin outputs
├── data/reference/        ← older runs kept for reference (2026-12-05/06 commissioning), not the paper's data
├── docs/                  ← protocol, user guide, scripting, twin reference, requirement traces
└── tools/                 ← build and test scripts
```

## Tests
```powershell
.\tools\run_tests.ps1          # or: cd host; python -m pytest
```
The tests cover the analysis maths against exact synthetic data, the protocol and CSV round
trip, end-to-end runs of every test mode against the built-in rig simulator, and a UI smoke test.

Web twin: `py -3.14 "OMTP Digital Twin/tests/run_browser_tests.py"` (golden tests against the Python twin +
the built page in headless Chrome; see `OMTP Digital Twin/README.md`).
