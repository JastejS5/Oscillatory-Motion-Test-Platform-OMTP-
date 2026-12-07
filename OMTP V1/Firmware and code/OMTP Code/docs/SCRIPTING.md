# Running the rig from scripts — operator's handbook

For anyone (including another Claude instance) who runs tests on the OMTP rig without the UI.
Two command-line programs, both in `host/`, using the same code as the UI:

| Program | What it does | Touches the rig? |
|---|---|---|
| `omtp_cli.py` | runs a **plan** of actions (home, step, sine, sweep, ramp, …) on the rig or the simulator, saves every run | yes (or the simulator) |
| `omtp_twin.py` | digital twin: replays / predicts / identifies / compares runs offline | **never** (reference: `docs/TWIN.md`) |

Read `CLAUDE.md` and `PROJECT_LOG.md` first; this file is the how-to.

## 1. Setup

```
cd "OMTP V1/Firmware and code/OMTP Code/host"
py -3.14 omtp_cli.py --help          # the laptop: py -3.14 (its default `python` is 3.8 32-bit, too old)
```
On another PC use whatever Python ≥ 3.10 has `requirements.txt` installed (`pip install -r requirements.txt`).

- **One program per serial port.** If the OMTP UI is connected, the CLI stops with "COMx is in use: press
  Disconnect in the OMTP program first" (exit 5) and nothing moves. Ask the user to press **Disconnect**.
- The ESP32 is the **USB-Enhanced-SERIAL CH343** port (COM6 on the laptop). `--port auto` picks it.
- `--port SIMULATOR` runs the same plan on the built-in simulator in fast simulated time.

## 2. The rig: limits and facts (2026-12-06)

The firmware enforces the limits (it clamps and reports `EVT CLAMP`); values live in
`firmware/OMTP_Firmware/config.h` and are read at connection — check them with `status`.

| Fact | Value | Notes |
|---|---|---|
| Firmware / protocol | 2.5.0 / 7 | `status` shows it |
| Wall travel | **±35 mm** about the true centre | clearance included; `TRAVEL_LIMIT_MM` |
| True centre | **40 mm** in −x from the end stop | `HOME_OFFSET_MM`; set by `home` |
| Step speed | up to 1000 mm/s | `STEP_MAX_SPEED_MM_S` |
| Step acceleration toward +x | ≤ **15000 mm/s²** | `STEP_MAX_ACCEL_MM_S2` |
| Step acceleration toward −x | ≤ **10000 mm/s²** | against the spring; skips steps at 15000 (`STEP_MAX_ACCEL_NEG_MM_S2`) |
| Sines / sweeps / ramps | MAX_SPEED 450 mm/s, MAX_ACCEL 8000 mm/s² | amplitude reduced automatically (FW-8) |
| Natural frequency | ≈ 5.6 Hz | gain k1/(k1+k2) ≈ 0.52 |
| Sweep amplitude near resonance | **1.1 mm** | the user's choice: higher gives bad data and the cart amplitude runs away |
| Damping | dominated by **Coulomb friction** (mouse contact), Fc ≈ 0.25–0.3 N | viscous ζ ≈ 0.004; varies day to day |
| Motor | NEMA 23 on a TB6600 at 1.5 A, 16 microsteps | more current runs warm: do not ask for it |
| Cart sensor | USB mouse on the **PC** (sensor mode `pc`), Logitech `HID VID_046D PID_C08B MI_00` | UI saves it; `Reverse mouse direction` is on |
| Mouse direction bias | not yet calibrated (≈ 1–1.5 %) | absolute positions creep slowly; relative results fine |
| Known fault | `EVT FAULT code=TRAJ_UNDERRUN` at the start of sweeps | latched, has not stopped a run; open item |

**Homing** (`home`): driver off → wait (the spring pulls the wall onto its end stop) → driver on → zero at the
stop → move `HOME_OFFSET_MM` in −x → zero (true centre) → cart settles → sensor zero. The user's procedure:
**driver off, wait 5 s**, then back — use `home relax=5`. Re-home at the start of every session, after any
reflash or power cycle, and whenever the zero is suspect (lost steps, odd x_cmd vs cart data). Disabling the
driver or a reset always loses the motor zero.

## 3. Safety rules (OMTP-TWIN-REQ §8.3 — binding)

1. **No real motion unless the user asked for it in the current conversation.** Homing is pre-approved when
   the zero is suspect; everything else needs the request. Reading `status` is always fine.
2. **Preflight** runs automatically before every real plan; a refusal stops with exit 4 before anything is sent.
3. **Dry run first** (`--dry-run`) for every new plan.
4. **The first run of a new test type is supervised** — the user at the rig with STOP / E-STOP in reach.
5. **One program per port.**
6. Never exceed the limits above by editing `config.h`; changing a rig constant is the user's decision and needs
   a reflash (`.\tools\build_firmware.ps1 -Port COM6`, only when the user asks for it).

## 4. Workflow

```
py -3.14 omtp_cli.py --port auto status                                   # read-only: zero? driver? limits?
py -3.14 omtp_cli.py --params rig_20261206 --plan S6.json --dry-run       # simulator with the rig's physics + preflight
py -3.14 omtp_cli.py --port auto --params rig_20261206 --plan S6.json --json > S6.jsonl 2> S6.log
py -3.14 omtp_twin.py --json replay "step:session=S6" --params rig_20261206 --levels M1,M2,M3 --figures
```
Long plans: run in the background and read the log afterwards. Then append a line to `PROJECT_LOG.md`.

## 5. `omtp_cli.py` reference

```
py -3.14 omtp_cli.py [options] "ACTION args key=value; ACTION ...; ..."
py -3.14 omtp_cli.py [options] --plan session.json
```

### Options
| Option | Meaning |
|---|---|
| `--port COMx \| auto \| SIMULATOR` | default `auto` (the USB-serial adapter) |
| `--sensor auto \| esp \| pc \| tof` | default `auto`: the ESP32's mouse if one is plugged in, else the PC mouse |
| `--params NAME` | twin parameter set (`host/params/NAME.json`) for preflight and dry runs |
| `--plan FILE` | session file (below) instead of a plan string |
| `--tag key=value` | tag for every run (repeatable) |
| `--dry-run` | the whole plan on SIMULATOR with the parameter set's physics; nothing saved unless `--out` |
| `--json` | JSON Lines on stdout (see output); human messages go to stderr |
| `--out DIR` | where run CSVs go (default `data/runs/`) |
| `--no-save` | do not write files |
| `--mass KG` | moving mass for the analyses (default: the UI's saved value) |
| `--realtime-sim`, `--sim-physics m=..,k1=..,k2=..,c=..,fc=..` | simulator options |

### Actions
| Action | Arguments | Notes |
|---|---|---|
| `status` | | driver, zero, state, positions, flags, sensor, limits — read-only |
| `home` | `[relax=6] [offset=HOME_OFFSET_MM] [zero_sensor=1]` | use `home relax=5`; identifies the PC sensor mouse if unknown |
| `tag` | `key=value ...` (`key=` removes, `tag clear`) | tags for all following runs |
| `enable` / `disable` | | disable loses the motor zero |
| `zero_motor` / `zero_sensor` / `clear_faults` / `stop` | | |
| `goto` | `X [speed=MM_S]` | positioning move (50 mm/s default) |
| `wait` | `SECONDS` | |
| `step` | `A B [speed=] [accel=] [record=7] [damping=decrement\|friction\|po] [peaks=N] [repeat=1] [back=0] [settle=3]` | records `record` s after the wall stops; `repeat` goes back to A (+`settle` s) between runs; `back=1` also at the end. No speed/accel = 450 / 8000 |
| `sine` | `F AMP [time=S] [settle=15]` | no `time`: stops at steady state |
| `sweep` | `F0 F1 N AMP [lin=0] [cart_limit=MM] [settle=10]` | stepped sine; `lin=1` for linear spacing; writes a segment table |
| `ramp` | `AMP F0 F1 RATE` | continuous frequency ramp (chirp) |
| `free` | `[threshold=0.2] [displace=1] [timeout=60]` | needs a person to pluck the cart on the rig; automatic on the simulator. A fast step's tail is a repeatable alternative |
| `sim_set` / `sim_load` | `M K1 K2 C [FC]` / `PARAMS [config=]` | simulator only |

Motion is refused (exit 5, nothing moves) unless the driver is on and the motor zero is set — `home` does both.

### Session file (`--plan`)
```json
{ "session": "S6", "tags": {"config": "nominal", "role": "test", "note": "what and why"},
  "actions": [
    {"do": "home relax=5"},
    {"do": "step 0 20 speed=1000 accel=10000 record=7", "tags": {"role": "bookend_start"}},
    {"do": "step 0 30 speed=1000 accel=15000 record=7 repeat=5 back=1"},
    {"do": "step 0 -30 speed=1000 accel=10000 record=7 repeat=5 back=1"},
    {"do": "sweep 4 7.5 15 1.1 lin=1 settle=15"},
    {"do": "step 0 20 speed=1000 accel=10000 record=7", "tags": {"role": "bookend_end"}},
    {"do": "goto 0"}
  ] }
```
File tags apply to every run; per-action `tags` only to that action. Tag keys: `config, added_mass_g, damper
(off|1+1|2+2), damper_mass_g, spring_set, session, role (bookend_start|test|bookend_end), source, note`.
Use a new session id per session (S1…S5 are taken, see `PROJECT_LOG.md`).

### Output
- Human (default): one block per action with the analysis summary and `saved <path>` lines.
- `--json`: JSON Lines on stdout — first `{"type": "preflight", "verdict", "actions": [...], "duration_s_total"}`,
  then one `{"type": "action", "index", "action", "ok", "duration_s", "records": [{kind, params, summary,
  warnings, path, table_path, table}], ...}` per action as it completes, last `{"type": "report", "port",
  "actions", "error", "preflight"}` (`error` is null on success). Dry runs add `predicted` per action.
- **Exit codes:** 0 ok · 1 usage (bad plan/option) · 2 input/file · 4 preflight refused · 5 rig or port refused
  (port busy, motion refused, connection lost).

## 6. Where runs go and how to find them again

- Every recorded test is written to **`data/runs/`** as `omtp_<kind>_<YYYYMMDD_HHMMSS>.csv`
  (`_2`, `_3` … if two land in the same second); sweeps and ramps also write
  `omtp_<kind>_table_<stamp>.csv` with a `run_csv=` line pointing at the recording.
- Same format as the UI's *Export run to CSV*: `#` metadata (`kind`, `tag.*`, `host.*` software version,
  `param.*` test settings incl. `sensor_mode`, `cfg.*` firmware configuration, `result.*` analysis summary,
  `note=` warnings), then `t_s, t_rel_s, xcmd_mm, x_mm, enabled, state, flags, seq[, x_raw_mm]`.
- Open one in the UI with **File → Open run CSV and re-analyse** (starts in `data/runs/`), or select them with
  the twin: `py -3.14 omtp_twin.py runs "step:session=S4"`; selectors `kind:key=value,...` work in every twin
  command (`"*:session=S5"`, `"sweep:*"`).
- Twin outputs go to `data/twin/<job_id>/`; parameter sets to `host/params/`.
- **`data/runs/` holds only the paper's test data.** The commissioning runs of 2026-12-05/06 (12-05, S2–S5) were
  moved to `data/reference/2026-12-05_06_commissioning/` (see its README). Selectors only search `data/runs/`, so
  use a path for those: `omtp_twin.py replay data/reference/2026-12-05_06_commissioning/runs/omtp_step_20261206_021245.csv`.

## 7. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `COMx is in use` | the UI is connected: ask the user to press Disconnect |
| `could not open port 'COMx': FileNotFoundError` | the ESP32 is unplugged / off: ask the user |
| `connection lost: ... Access is denied` mid-run | USB dropped (the user unplugged it, or power/EMI). The firmware's 1 s host watchdog stops the motion; re-home before the next run |
| `the driver is disabled` / `motor zero is not set` | run `home relax=5` |
| `sensor mouse not known yet` | it is identified during `home` (or a 2 mm nudge if already zeroed) |
| `preflight: REFUSE` | the plan would exceed the cart travel or the torque margin; shrink it |
| `EVT CLAMP ... reason=STEP_MAX_ACCEL_NEG` | a −x step asked for more than 10000 mm/s²; it ran at 10000 |
| `firmware protocol X != host protocol Y` | the board needs the current firmware (the user decides on flashing) |
| `build_firmware.ps1` fails on the first build with a FastAccelStepper warning | Windows PowerShell 5.1 quirk; run it again |
