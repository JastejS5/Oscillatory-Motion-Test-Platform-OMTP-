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
| FW-6 step A→B (default max speed/accel; v5: chosen speed/accel up to STEP_MAX_*) | `motion.cpp` `cmdStep`, `cmdStart(c)`, `armStep`; config.h `STEP_MAX_SPEED_MM_S` / `STEP_MAX_ACCEL_MM_S2` | T `test_step_experiment`, `test_step_speed_and_accel_chosen_up_to_step_ceilings` |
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
