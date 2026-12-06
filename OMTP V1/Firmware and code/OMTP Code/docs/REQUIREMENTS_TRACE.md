# Requirements traceability (OMTP Software Requirements Rev 1.1)

Verification key: **T** = automated test (`host/tests/…`), **C** = compile-time check,
**S** = verified by running the UI against the simulator, **H** = needs the real rig.
Firmware behaviour is exercised through the simulator, which mirrors `motion.cpp`.
**v2:** the cart sensor is a USB mouse (ESP32-S3 USB host, or on the PC) instead of the AS5600;
FW-10..FW-14 are re-interpreted for the mouse as noted. v2 firmware compiles cleanly for the
ESP32-S3 but has not yet run on hardware.

## Firmware

| Req | Implementation | Verification |
|---|---|---|
| §3.2 config block | `firmware/OMTP_Firmware/config.h`; derived values `derived.h` | C (static_asserts) |
| FW-1 mm → steps | `motion.cpp` `mmToSteps`, `configureRamp`; `derived.h` STEPS_PER_MM | T `test_clamps_are_reported`, H |
| FW-2 motor zero | `motion.cpp` `cmdZeroMotor` | T `test_motion_requires_enable_and_zero` |
| FW-3 reject/clamp + report | `motion.cpp` `clampPosition`, `clampSpeed`, `cmdSine` (EVT CLAMP) | T `test_clamps_are_reported` |
| FW-4 jog, stop at limit, hold on release | `motion.cpp` `cmdJog`, `update()` (EVT LIMIT) | T `test_jog_stops_at_limit`, `test_jog_release_holds` |
| FW-5 enable; zero invalid when disabled | `motion.cpp` `cmdEnable`, `requireZero`, `driverOutput` | T `test_motion_requires_enable_and_zero`, `test_estop_disables_and_invalidates_zero` |
| FW-6 step A→B (default max speed/accel; v5: chosen speed/accel up to STEP_MAX_*; v7: toward −x, against the spring, up to STEP_MAX_ACCEL_NEG_MM_S2) | `motion.cpp` `cmdStep`, `cmdStart(c)`, `armStep`; config.h `STEP_MAX_SPEED_MM_S` / `STEP_MAX_ACCEL_MM_S2` | T `test_step_experiment`, `test_step_speed_and_accel_chosen_up_to_step_ceilings` |
| FW-7 sine with ramped envelope | `motion.cpp` `envelope`, `feedSine`, `beginRampDown` (moveTimed streaming) | T `test_sine_envelope_respects_limits`, `test_stop_during_ramp_up_is_smooth` |
| FW-8 amplitude limit | `motion.cpp` `cmdSine` (+ `SINE_LIMIT_MARGIN`) | T `test_max_sine_amplitude_matches_fw8`, `test_clamps_are_reported` |
| FW-9 controlled stop | `motion.cpp` `cmdStop` (`stopMove` / envelope ramp-down) | T `test_stop_during_ramp_up_is_smooth` |
| FW-10 sample at SAMPLE_RATE_HZ (v2: mouse, no filter to set) | `sensor.cpp` esp_timer + task; `mouse_host.cpp` HID reports at the mouse's polling rate | H |
| FW-11 continuous position over the full travel (v2: accumulated mouse counts) | `mouse_host.cpp` `handleReport` (int32 accumulator) | H; PC mode T `test_source_filters_device_axis_and_zero` |
| FW-12 counts → mm with MOUSE_CPI / MOUSE_AXIS / SENSOR_DIRECTION | `sensor.cpp`, `comms.cpp` × MM_PER_COUNT; PC mode `pcmouse.PcMouseMerger` | H; T `test_merger_holds_rows_until_mouse_data_complete` |
| Run-time mouse direction swap (host, both mouse modes; on top of SENSOR_DIRECTION) | `link.DeviceLink.reverse_mouse` / `_orient`, toolbar "Reverse mouse direction" (saved in QSettings), noted in run CSV | T `test_reverse_mouse_direction`, `test_main_window_with_simulator` |
| Mouse direction-bias correction (x creep during oscillation): x += β·S, β measured from live data; sine fit has a drift term, chirp detrends | `mousecorr.py`, `DeviceLink.mouse_bias` (path restarted on OK ZERO_SENSOR / mode / reverse), Calibration step 6, `fit_sinusoid` slope, sim `RigPhysics.mouse_bias` | T `test_mousecorr.py`, `test_mouse_direction_bias_is_measured_and_removed` |
| FW-13 zero sensor | `comms.cpp` → `g_zeroSensorRequest` → `sensor.cpp`; PC mode `link.zero_sensor()` | S, T |
| FW-14 sensor status at start-up (v2: mouse connected / disconnected) | `mouse_host.cpp` `EVT SENSOR`, flag `SENSOR_NOT_CONNECTED` | H |
| FW-15 telemetry fields at 1 kHz | `sensor.cpp` producer, `comms.cpp` `sendSample` | T `test_handshake_reads_config`, S (1000 Hz, 0 drops) |
| FW-16 config report on connection | `comms.cpp` `printConfig` (boot + GET_CONFIG) | T `test_handshake_reads_config` |
| FW-17 stop on host loss | `comms.cpp` `checkHostWatchdog`; UI PING every 250 ms (`link.py`) | H (simulator implements the same rule) |
| FW-18 firmware limits authoritative | all limits applied in `motion.cpp`; UI only mirrors | T (clamp tests) |
| FW-19 x_cmd = steps issued | `sensor.cpp` `motionCurrentSteps()` → `getCurrentPosition()` on core 1 | H |

## User interface

| Req | Implementation | Verification |
|---|---|---|
| Scripted control (automated test series; same code paths as the UI), homing from the end stop (HOME_OFFSET_MM) | `host/omtp/rig.py`, `host/omtp_cli.py`; simulator models the free wall sliding to its stop | T `test_rig.py` |
| UI-1 Python desktop app, selectable port | `host/omtp/ui/main_window.py`, `transport.py` | T `test_main_window_with_simulator` |
| Window fits 16:10 / scaled laptop screens (≥ ~1140 × 800 logical px) | `MainWindow._fit_to_screen`, `widgets.FlowLayout` (live-plot controls and `YRangeBar` wrap), mode column min width from its widest panel | S (screenshots at 1536 × 912 = 1920 × 1200 @ 125 %) |
| UI-2 live x, x_cmd, v, a (smoothed) | `ui/plots.py` `LivePlots`, `analysis/derivatives.py` | T `test_savgol_derivatives`, S |
| UI-3 zero sensor, set motor zero, jog, enable in every mode | `ui/panels.py` `MachinePanel` (own column, always visible) | T `test_main_window_with_simulator` |
| UI-4 clamp inputs, show limits, show firmware clamps/rejections | `ui/widgets.py` `LimitedSpin`; panels' `on_connected`; log + status bar in `main_window.py` | T, S |
| UI-5 driver, zero, sensor (v2), connection always shown | status chips in `main_window.py` `_update_status`, `_update_sensor_chip` | T |
| UI-6 free response record + auto decay detection | `experiments.py` `FreeResponseExperiment` | T `test_free_response_experiment` |
| UI-7 peaks shown; Td, ωd, δ, ζ, ωn, k_eff | `analysis/free_response.py`; `RunPlot.show_free` | T `test_free_response_*` |
| UI-8 move to A, Start → B, record | `experiments.py` `StepExperiment`; `StepPanel` | T `test_step_experiment` |
| UI-9 step speed and acceleration selectable (user request 2026-12-05; was: fixed at MAX_SPEED), up to the firmware's step ceilings, shown with RPM and reachable peak speed | `StepPanel` (`v`, `acc`, `_show_profile`), remembered in QSettings | T `test_main_window_with_simulator` |
| UI-10 PO, ζ, tp, Td, ωd, ωn, k_eff, G, k1, k2 | `analysis/step_response.py` | T `test_step_response*` |
| UI-11 max amplitude shown and enforced as f changes | `SinePanel._update_amp_limit`, `FirmwareConfig.max_sine_amplitude` | T |
| UI-12 manual run-until-stopped switch | `SinePanel.manual`, `SineExperiment(manual=True)` | S |
| UI-13 steady-state sine fit, X/Xin and phase | `analysis/sine_response.py` (`SteadyStateDetector`, `analyze_sine`) | T `test_sine_*`, `test_steady_state_detector` |
| UI-14 phase correction with PHASE_DELAY_S, raw + corrected + model | `analyze_sine`, `SinePanel`, `BodePlot` | T `test_sine_fit_and_phase_correction`, `test_phase_delay_calibration` |

## Analysis, calibration, implementation notes, additions

| Item | Implementation | Verification |
|---|---|---|
| §6.1 Savitzky–Golay v, a, adjustable window | `analysis/derivatives.py`; window spin box on the Live tab | T |
| §6.2 log decrement | `analysis/free_response.py` | T |
| §6.3 percent overshoot, Td from peaks preferred, ideal-step flag, G, k1, k2 | `analysis/step_response.py` | T |
| Step damping by log decrement (selectable peak count) or viscous + Coulomb peak fit (X(i+1) = r·X(i) − 4Fc/k), peaks after the wall stops only; PO ≥ 100 % flagged instead of ζ < 0; re-analysis on change | `analysis/step_response.py` (`damping`, `decrement_peaks`), `StepExperiment.reanalyse`, `StepPanel` dropdowns | T `test_step_response_log_decrement_matches_viscous_model`, `test_step_response_po_over_100_is_not_negative_damping`, `test_step_damping_log_decrement_and_friction_fit` |
| §6.4 LSQ sine fit, phase correction, model phase, delay calibration | `analysis/sine_response.py`, `analysis/model.py` | T |
| §7 calibration procedures | `ui/panels.py` `CalibrationPanel`; `experiments.py` `ShuttleExperiment` | T `test_shuttle_returns_to_zero`, S |
| §8 hardware step generation | FastAccelStepper (MCPWM/PCNT) | C, H |
| §8 task split across cores | core 1 real-time / core 0 serial (see PROJECT_LOG decision 3) | H |
| §8 serial bandwidth | 921600 baud ASCII, ~45 kB/s | S |
| §8 PySide + pyqtgraph | `host/omtp/ui` | T |
| §8 suggested command set | `comms.cpp`, `docs/PROTOCOL.md` (superset) | T |
| §9 CSV export with configuration | `export.py`, Export buttons | T `test_csv_round_trip` |
| §9 stepped-sine sweep + Bode | `SweepExperiment`, `SweepPanel`, `BodePlot` | T `test_sweep_builds_bode_points` |
| §9 rise and 2 % settling time | `analysis/step_response.py` | T |
| §9 ideal-response playback | **not implemented yet** (see PROJECT_LOG open items) | – |

## v2 additions (user requests, 2026-12-02)

| Item | Implementation | Verification |
|---|---|---|
| ESP32-S3 + WiringDiagram_V3 pins (STEP 4, DIR 5, ENA 6, mouse on GPIO19/20) | `pins.h`, `mouse_host.cpp`, `tools/build_firmware.ps1` FQBN | C |
| Mouse on the ESP32 (USB host, HID report parsing, boot fallback, hot-plug) | `firmware/OMTP_Firmware/mouse_host.*` | C, H, independent review |
| Mouse on the PC (Raw Input, per `mouse_y_sensor.py`), toggle in the UI | `host/omtp/pcmouse.py`, `link.set_sensor_mode`, toolbar row 2 | T `test_pcmouse.py`, `test_ui_smoke` |
| ESP32 drives only the stepper in PC-mouse mode; PC mouse put on the ESP32 clock | `pcmouse.ClockMapper`, `PcMouseMerger` | T `test_pc_mouse_mode_end_to_end_with_simulated_esp32` |
| No-ESP32 mode ("PC MOUSE ONLY") | `simulator.RigSimulator(motor_present=False)` | T `test_mouse_only_device_has_no_motor` |
| Moving average 1–10 samples for position, velocity, acceleration (+ optional for analysis) | `analysis/smoothing.py`, `LivePlots`, `Experiment.smooth_samples` | T `test_moving_average_*`, `test_ui_smoke` |
| Graphs movable like `mouse_y_sensor.py` | `ui/navigation.py` (`NavViewBox`, `YRangeBar`), `LivePlots` follow/browse + scroll slider | T `test_ui_smoke`, S (screenshots) |
| Continuous frequency ramp at a selectable Hz/s (user request 2026-12-03) | firmware `motion.cpp` `cmdChirp`, `chirpAmp`, `chirpFreqPhase` (protocol v3); host `chirp.py`, `analysis/chirp_response.py`, `ChirpExperiment`, `ChirpPanel` ("Ramp" tab), Bode ramp curves | T `test_chirp_analysis_matches_model_for_a_slow_ramp`, `test_chirp_ramp_end_to_end`, `test_chirp_stop_midway_keeps_partial_result`, `test_chirp_rejects_bad_requests`; C; numeric limit check |
| Third sensor mode: VL6180X ToF on the ESP32 (no contact), pins GPIO8/9 (user request 2026-12-03) | firmware `tof_sensor.*` (Pololu VL6180X library for set-up, own non-blocking polling on core 0), `SENSOR MOUSE|TOF` in `comms.cpp`, per-source x in `sensor.cpp` (protocol v4); host sensor mode "tof", Sensor chip, calibration TOF_GAIN / TOF_PHASE_DELAY_S | T `test_tof_sensor_mode`, `test_mouse_only_device_has_no_motor`, `test_ui_smoke`; C; H pending |
| Defaults read from config.h (single source even without firmware) | `config.read_config_h`, `FirmwareConfig.defaults()` | T `test_config_h_is_the_source_of_defaults` |

## Digital twin (OMTP-TWIN-REQ Rev. 1.0) — `docs/TWIN.md`

| Requirement | Where | Verified |
|---|---|---|
| TW-G1/G2 one headless core, three front ends; numpy + scipy only | `host/omtp/twin/`, `host/omtp_twin.py`, `ui/twin_panel.py` | T `test_T6_twin_imports_without_qt_or_serial` |
| TW-G3 same analysis for rig and model | `twin/compare.py`, `twin/predict.py` use `omtp/analysis` | T `test_T2…`, `test_T3…` |
| TW-G4 constants from the run's `cfg.*` / FirmwareConfig | `twin/runs.py config_of`, `HOME_OFFSET_MM` in config.h | review |
| TW-G5/T8 deterministic (emulator step-locked: `RigSimulator.advance_synced`) | `simulator.py`, `rig.py tick` | T `test_T8_deterministic` |
| TW-G6 provenance (inputs SHA-256, params hash, blocks, solver, git) | `twin/io.py provenance`, `provenance.py` | T `test_T7…` |
| TW-G7/G8 units in keys; not_identifiable with reasons | `twin/*` | T `test_T11…`, review |
| TW-M1/M2 model ladder M0–M3, block switches, ablation table | `twin/blocks.py`, `twin/replay.py`, `twin/compare.py` | T `test_T3…`, `test_T7…` |
| TW-M3–M7 plant: masses, friction none/coulomb/smooth/equivalent viscous, hidden mass, cubic, damper configs | `twin/params.py`, `twin/plant.py`, `twin/frf.py` | T `test_T1…`, `test_T5…` |
| TW-M8 ideal prescribed displacement; TW-M9 wall force / torque margin | `twin/plant.py simulate, torque_check` | T `test_T9…` (preflight) |
| TW-M13–M16 sensor delay, quantisation, polling, direction bias, ToF | `twin/sensors.py` | T `test_T3…` |
| TW-M17–M20 true / differentiated / virtual-accelerometer / filtered acceleration | `twin/sensors.py`, `twin/replay.py --accel` | T `test_twin_tab` |
| TW-M21–M24 shared filters and differentiators (UI uses them) | `omtp/filters.py`, `analysis/smoothing.py`, `analysis/derivatives.py` | T `test_T10_first_order_lowpass` |
| TW-M25–M28 own RK4, exact ZOH, step size, stick-slip (stop located inside the sub-step, also in ExactStepper) | `twin/solvers.py`, `analysis/model.py` | T `test_T1…` |
| TW-F1 replay; TW-F2/F3 predict (emulator trajectory), free by x0/v0 and step tail | `twin/replay.py`, `twin/predict.py` | T `test_T2…`, `test_T7…` |
| TW-F4 damping demonstration | `twin/demo.py` | CLI `damping` |
| TW-F5–F9 identification: free (log dec, viscous + Coulomb fit, straightness), step, FRF fit with CI, mass scaling, output error | `twin/identify.py` | T `test_T4_identification_recovers_emulator_parameters` |
| TW-F10–F13 theoretical FRF and poles, pointwise ζ/ωn, order note, describing function and Fc from phase | `twin/frf.py` | T `test_T5…`, `test_T11…` |
| TW-F14–F18 metrics, frequency metrics, cross-validation, validation table, bookend drift | `twin/compare.py`, `twin/validate.py` | CLI checks (session dry run) |
| TW-F19 report figures (PNG 300 dpi + SVG) | `twin/figures.py` | T `test_twin_tab` |
| TW-D1 run tags (UI box, CLI `tag`/`--tag`); TW-D2 `x_raw_mm`; TW-D3 host provenance | `export.py`, `buffer.py`, `link.py`, `ui/panels.py RunTagsPanel`, `rig.py`, `plan.py` | T `test_rig.py`, review |
| TW-D4 sweep segment table; TW-D5 ramp table times | `experiments.py sweep_table`, `analysis/chirp_response.py` | T `test_cli_plan_json` |
| TW-A1–A6 non-interactive CLI, JSON envelope, exit codes, selectors, speed, schema doc | `omtp_twin.py`, `twin/io.py`, `docs/TWIN.md` | T `test_T7…`, `test_T12…` |
| TW-A7–A10 `tag`, `--plan` (JSON Lines), `sim_load`, `--dry-run` | `omtp_cli.py`, `omtp/plan.py`, `rig.py sim_load` | T `test_rig.py`, session dry run |
| TW-A12/A13 preflight (mandatory before real scripted runs, exit 4) | `twin/preflight.py`, `omtp_cli.py` | T `test_T9…` |
| TW-U1–U8 Twin tab: parameters, model controls, time / frequency / s-plane / virtual sensors / animation, export | `ui/twin_panel.py` | T `test_twin_tab`, S (screenshots) |
| Not implemented (P3): TW-M10 rotor model, TW-M11 DC-motor block, TW-M12 belt compliance, TW-A11 constant-response sweep, TW-U9 trajectory upload | — | — |

## Web digital twin (OMTP-WEBTWIN-REQ Rev. 1.0) — `OMTP Digital Twin/README.md`

All paths relative to `OMTP Digital Twin/`. T = `tests/tests.html` / `tests/run_browser_tests.py` (Playwright, Chrome), S = screenshots (`tests/screenshots/`), C = `tests/UI_CHECKLIST.md`.

| Requirement | Where | Verified |
|---|---|---|
| W-G1/G2/G9 one file, file://, no network, < 10 MB, interactive < 2 s | `build/build.py` (inlines, checks), `OMTP_Digital_Twin.html` (1.35 MB) | T W-T7, W-G9 |
| W-G3 no machine control | no serial / network code (build check) | T W-T7 |
| W-G4/G5 readable maths, own RK4, exact ZOH as a check only | `src/model/*.js` (equation headers), `solvers.js` | T W-T1, W-T2 |
| W-G6 Python twin is the reference | `build/export_golden.py`, `tests/golden/` | T W-T1, W-T3, W-T4, W-T6 |
| W-G7/G8 units, simulated / measured / estimate styling, "not reliably identifiable" | `ui/plot.js` (series kinds), tabs | S, C |
| W-B1–B4 build, pack with provenance, hand-written canvas plots, MathML | `build/`, `ui/plot.js`, `ui/tabs/tab6_equations.js` | T |
| W-U1–U9 layout, themes, plots (crosshair, zoom, legend, PNG/CSV), parameter rows with badges, tour, scenarios, keyboard, inline notes | `ui/app.js`, `ui/widgets.js`, `ui/plot.js`, `ui/tour.js`, `styles.css` | T (scenarios, tour, keys, export), C |
| W-A1–A7 to-scale animation, live RK4 in requestAnimationFrame, engaged/disengaged, ghost cart, stuck / end-stop / proof-mass cues, exaggeration, readouts | `ui/anim.js`, `ui/app.js`, `model/sim.js` | T W-A2 (live = compute), W-T8 |
| W-M1–M4 cart, presets (OMTP ±100 g, damper, OSCAR ID 1), damping cases, friction off / equivalent viscous / Coulomb + stiction / smooth, initial conditions | `model/params.js`, `cart.js`, `solvers.js`, tab 1 | T W-T1 |
| W-M5–M7 actuator selector, step / sine / chirp / replay inputs with firmware limits, rotor model, torque check | `model/actuator_stepper.js`, `sim.js`, tab 2 | T (trapezoid golden), S |
| W-M8–M10 DC motor alone (1st order, full) and connected (open loop, load feedback, end stop) | `model/actuator_dcmotor.js`, `sim.js`, tab 2 | T W-M8, W-M9 |
| W-M11–M16 FRFs, pointwise readout + table, likely order, s-plane, describing function, simulated sweep | `model/frf.js`, tab 3 | T W-T3, W-T4 |
| W-M17–M21 virtual accelerometer, RC filter, measured acceleration + noise floor, real vs reported demo, friction studies | `model/sensors.js`, `identify.js`, tab 4 | T W-T5, W-M17, W-M21 |
| W-D1–D8 embedded runs, CSV import, overlay / residual / metrics, ladder (Python + live), validation table, cross-validation, mass scaling, estimation table | `build/pack_data.py`, tab 5 | T W-T6, W-D2, W-D7 |
| W-E1–E4 equations, SVG FBDs, mapping, assumptions | tab 6 | S |
| W-N1–N4 h ≤ 1/(50 f_max), stick-slip as Python, deterministic, 10 s record < 100 ms | `model/solvers.js`, `sim.js` | T W-N3, W-N4 |
| W-R1–R3 README + About, old-browser line, export view | `README.md`, `src/index.html`, `ui/app.js` | T W-R3 |
| W-T8 ≥ 50 fps for 60 s | `tests/run_browser_tests.py --fps-seconds 60 --headed` | headless 165 fps (not vsync-limited); headed run pending |
