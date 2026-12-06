# OMTP digital twin — reference (schema `omtp.twin/1`)

Implements OMTP-TWIN-REQ Rev. 1.0 (`docs/reference` copy of the PDF, if filed). The twin is an
offline engine: it takes a recorded run (or a test plan), feeds the **same wall motion** through a
chosen model, and reports where model and rig disagree. One headless core, three front ends
(TW-G1):

| Front end | Use |
|---|---|
| `host/omtp_twin.py` | offline command line (this document), `--json` for scripts |
| `host/omtp/twin/` | Python API (`from omtp.twin.replay import replay` …), numpy + scipy only (TW-G2) |
| UI **Twin** tab | the same functions behind buttons (`host/omtp/ui/twin_panel.py`) |
| `host/omtp_cli.py` | real runs: `tag`, `--plan`, `sim_load`, `--dry-run`, mandatory preflight |

Two simulators, two jobs: the **device emulator** (`omtp/simulator.py`, pretends to be the ESP32)
and the **digital twin** (`omtp/twin/`). The twin uses the emulator only to generate
firmware-identical wall trajectories for predicted runs (TW-F2); the emulator loads a twin
parameter set with `sim_load` (TW-A9).

Units (TW-G7): SI inside (m, kg, N, s); files keep the run-CSV convention (mm, s, Hz, degrees).
Every JSON key that carries a number has its unit in its name (`k1_N_m`, `t_s`, `fn_Hz`,
`gain_err_rms_dB`); dimensionless keys have none (`zeta`, `G0`, `r2`, `ratio`).

## 1. Model

    m_tot x'' + c x' + Ff(x', F_net) + (k1 + k2) x + k3 x^3 = k1 x_w(t)
    m_tot = m_cart + m_added + m_damper + m_hidden,   x_w = x_cmd (ideal actuator)

### Model ladder and blocks (§5.1, TW-M1)

| Level | Blocks on | Parameter values |
|---|---|---|
| `M0` | linear plant, hidden mass, ideal actuator and sensor | each parameter's `bench` value (else `value`) |
| `M1` | as M0 | identified `value` |
| `M2` | M1 + `friction` (Coulomb with stiction, Fs = Fs_over_Fc · Fc) | identified |
| `M3` | M2 + `delay` + `quant` + `poll` + `bias` + `torque` | identified + run configuration |

Any block can be added or removed: `M1+delay`, `M2-friction`, `M3+cubic`, `M2+smooth`.
Blocks: `friction`, `smooth` (Fc·tanh(v/vs), vs = 1 mm/s), `hidden_mass`, `cubic` (k3 x³),
`torque` (wall force / torque margin, TW-M9), `delay` (PHASE_DELAY_S or PC_MOUSE_PHASE_DELAY_S
by the run's sensor mode, TW-M13), `quant` (25.4/MOUSE_CPI, TW-M14), `poll` (sample and hold at
`sensor.poll_s`), `bias` (mouse direction bias, TW-M15), `tof` (VL6180X stand-in, TW-M16),
`accel` (virtual accelerometer, TW-M19).

### Solvers (§5.7)

`exact`: zero-order-hold matrix exponential (as `analysis.model.ExactStepper`), the reference for
the linear and Coulomb plant. `rk4`: own fixed-step 4th-order Runge-Kutta (the brief's
student-built integrator), default for nonlinear blocks. `auto` picks `exact` unless `cubic`
(k3 ≠ 0) or `smooth` is on. Step: 4 sub-steps per sample, never more than 1/(50 f_max) (TW-M27).
Stick-slip (TW-M28), the same in both and in the emulator: friction constant over a sub-step;
when v changes sign the cart stops **at the instant v reaches 0** (located inside the sub-step),
static friction holds it while |k1 u − k x − k3 x³| ≤ Fs, otherwise it moves off the other way.

### Initial state (TW-F1)

`x0 = mean(x)` over the pre-trigger window (before x_cmd first moves, ≤ 0.5 s), `v0 = 0`.
`--x0 equilibrium` starts at G0·x_cmd(0); a number starts there (mm). Replay warns when the cart
was moving in the pre-trigger window.

## 2. Parameter sets (`host/params/<name>.json`, §7.1)

```json
{"name": "rig_id1", "schema": "omtp.twin.params/1", "created": "...",
 "configs": {"nominal": {"added_mass_g": 0, "damper": "off"}, "plus100": {"added_mass_g": 100}},
 "params": {
   "m_cart_kg":   {"value": 0.600, "sigma": 0.001, "source": "scale"},
   "m_hidden_kg": {"value": 0.021, "sigma": 0.004, "source": "identified", "method": "mass_scaling",
                   "runs": ["omtp_free_....csv"], "bench": 0.015},
   "k1_N_m": {...}, "k2_N_m": {...}, "c_N_s_m": {...}, "Fc_N": {...},
   "Fs_over_Fc": {"value": 1.0, "source": "assumed"}, "k3_N_m3": {"value": 0, "source": "assumed"},
   "cart_travel_limit_mm": {"value": 0, "source": "assumed"},
   "damper":   {"off": {"c_N_s_m": 0, "mass_g": 0}, "1+1": {"c_N_s_m": 0.9, "mass_g": 38}},
   "sensor":   {"delay_s": "from_run_cfg", "cpi": "from_run_cfg", "mouse_bias": 0.0, "poll_s": 0.001},
   "actuator": {"m_wall_kg": 0.25, "pullout_torque_Nm_vs_rpm": [[0, 3.0], [300, 2.6], [600, 1.9]]}},
 "evidence": {"measured_peak_ratio": 24.1, "measured_peak_f_Hz": 5.6},
 "notes": "..."}
```

`source` ∈ `scale, bench, datasheet, identified, assumed, manual, emulator`. `sigma` is one
standard deviation. `bench` (optional) is the M0 value. `cart_travel_limit_mm` 0 = use the
firmware's `TRAVEL_LIMIT_MM`. A run's configuration comes from its tags (`config`, `added_mass_g`,
`damper`, `damper_mass_g`) unless `--config` is given. The firmware constants (CPI, delays, limits,
mm/rev) are never copied here: they come from the run CSV's `cfg.*` lines or `FirmwareConfig`
(TW-G4). `evidence.measured_peak_ratio` (written by `identify frf`) lets preflight use M2 near
resonance (see preflight).

## 3. Commands

Common: `--json` (envelope on stdout, messages on stderr), `--runs-dir DIR` (where selectors look;
default `data/runs`). Run arguments accept **paths, globs and selectors** (TW-A4):
`kind:key=value,key=value` (`kind` may be `*`; `kind:*` = all runs of that kind), e.g.
`free:session=S1,config=nominal_nodamper`. `--session S1 S2` adds `*:session=S1` …

### params
`params list | show NAME | new NAME [--from-emulator] | set NAME key=value ... [--source S] [--sigma X] [--bench X] | validate NAME`
Keys for `set`: the scalars (`m_cart_kg`, `m_hidden_kg`, `k1_N_m`, `k2_N_m`, `c_N_s_m`, `Fc_N`,
`Fs_over_Fc`, `k3_N_m3`, `cart_travel_limit_mm`), `sensor.delay_s|cpi|mouse_bias|poll_s`,
`actuator.m_wall_kg`, `actuator.pullout_torque_Nm_vs_rpm` (JSON list), `damper.NAME.c_N_s_m|mass_g`,
`config.NAME.added_mass_g|damper`. Summary: the set, `hash_sha256`, and `derived` per configuration
(`m_total_kg, k_N_m, G0, wn_rad_s, fn_Hz, zeta, c_cr_N_s_m, wd_rad_s, Fc_N, dead_band_mm, m_*_kg`).

### runs
`runs [SELECTORS...]` — lists runs: `run, kind, samples, tags, sensor_mode, x_raw`.

### replay
`replay RUNS --params P [--levels M0,M1,M2,M3] [--solver auto|rk4|exact] [--substeps N] [--compare corrected|raw] [--x0 pre|equilibrium|MM] [--config C] [--sensor-mode esp|pc|tof] [--window T0:T1] [--accel --fa HZ --zeta-a Z --diff savgol|central --filter JSON] [--include-unsettled] [--figures] [--out DIR]` (TW-F1, TW-M2)
Writes `data/twin/<job_id>/`: `manifest.json`, `<run>__twin.csv`, `metrics.json`, `frf.csv`
(sweeps), `figures/`. Summary: `runs`, `levels`, `ablation` (rows below).

### predict
`predict "ACTION" --params P [--level M2] [--tag k=v ...] [--config C] [--sensor-mode esp|pc|tof] [--seed N] [--out DIR]` (TW-F2, TW-F3)
ACTION is any `omtp_cli` action or plan (`;`). The wall trajectory comes from the emulator (fast,
simulated time, the set's physics); the cart from the chosen level. Writes run CSVs (real format,
`tag.source=twin`, `param.twin_level`, `param.twin_params`, `param.twin_params_sha256`) and tables
(sweep, ramp) to `data/twin/<job_id>/`. Free responses: `free x0=MM [v0=MM_S] [duration=S]`
(initial condition) or `free method=step_tail a=0 b=20 speed= accel=` (decay after a fast step).
Summary: `records[] {kind, summary, warnings, samples, path, table_path}`, `derived`.

### identify
`identify free|step|frf|mass|oe RUNS [--params P] [--mass KG] [--save-params NAME] ...`
- `free` (TW-F5): `--threshold MM`, `--cycles N`, `--no-step-tail`. Per run: `Td_s, fd_Hz, wd_rad_s,
  peaks, negative_peaks, delta_per_cycle[], delta_over_N, N_cycles, zeta_logdec, fn_Hz_logdec,
  r2_exponential, r2_linear, dominant, r_per_cycle, drop_per_cycle_mm, drop_half_cycle_mm,
  zeta_viscous (+ zeta_viscous_note), fn_Hz, wn_rad_s, k_N_m, c_N_s_m, Fc_N` (with the mass).
  Summary: means and `_sigma`. Fewer than 4 peaks: `not_identifiable`. Saved keys: `c_N_s_m, Fc_N`.
- `step` (TW-F6): `G0, PO_pct, tp_s, ts_2pct_s, rise_time_s, Td_s, wall_move_s, ideal_step, x0_mm,
  xf_mm, zeta_logdec, zeta_viscous, zeta_PO` (or not_identifiable), `fn_Hz, k_N_m, k1_N_m, k2_N_m,
  Fc_N, dead_band_mm, G0_uncertainty_from_friction, c_N_s_m`. Saved: `k1_N_m, k2_N_m, c_N_s_m, Fc_N`.
- `frf` (TW-F7): sweep tables or sweep runs; `--fit-delay`, `--weighting relative|none`,
  `--include-unsettled`. Summary: `G0, fn_Hz, zeta, delay_s, ci95{...}, points_used, rms_gain_err_dB,
  rms_phase_err_deg, measured_peak_ratio, measured_peak_f_Hz` (+ `k*_N_m, c_N_s_m` with a mass).
- `mass` (TW-F8): ≥ 3 masses (tags + set, or `--masses g1,g2,...`), `--figures`. Summary:
  `k_N_m, m_hidden_kg, *_ci95, *_sigma, slope_s2_per_kg, intercept_s2, r2, points`; `regression{}`.
- `oe` (TW-F9): `--names m_hidden_kg,c_N_s_m,Fc_N --level M2`; reports the `fit_set`.

### frf
`frf --params P [--config C] [--f F0:F1:STEP] [--select F] [--friction-df X=MM|XTARGET=MM] [--fc-from-phase F,PHASE_DEG,X_MM] [--delay S] [--table SWEEP_TABLE] [--g0 G] [--figures]`
`theoretical` (TW-F10): `f_Hz[], ratio[], gain_dB[], phase_deg[], poles[{re_rad_s, im_rad_s}],
wn_rad_s, fn_Hz, zeta, wd_rad_s, G0, f_resonance_Hz, peak_ratio`. `selected.pointwise` (TW-F11):
`M_normalised, a, r, wn_rad_s, fn_Hz, zeta, status, validity`. `describing_function` (TW-F13):
`points[{f_Hz, X_mm, ratio, phase_deg, stuck, c_eq_N_s_m}]`. `fc_from_phase`: `c_eq_N_s_m, Fc_N`.
`order` (TW-F12, with `--table`): `note, phase_change_deg, min_phase_deg, hf_slope_dB_per_decade,
warning`.

### crossval
`crossval --fit SEL --predict SEL --params P [--levels M1,M2] [--session S..] [--mass KG] [--update-k]`
(TW-F16). Selectors separated by `,` (a new `kind:` starts a new selector) or `;`. Identifies on the
fit set (free/step decays → c, Fc; sweep tables → FRF), replays the predict set. Summary:
`fit_set[], predict_set[], identified{}, params_used{}, ablation[]`.

### table
`table RUNS|--session S.. [--params P] [--mass KG]` (TW-F17). Writes `validation.csv` and
`validation.md`: `configuration, method, omega_n_rad_s, fn_Hz, zeta, evidence, limitations`
("not reliably identifiable" where a method's assumptions fail).

### bookend
`bookend --session S [--params P] [--tol-fn PCT] [--tol-zeta PCT] [--tol-fc PCT]` (TW-F18). Runs
tagged `role=bookend_start` / `bookend_end`. Summary: `start{}, end{}, changes{*_change_pct},
flags[], status (ok|drift)`.

### figures
`figures JOB_FOLDER [--style report]` (TW-F19): overlay + residual per run, Bode (settled filled,
unsettled hollow), ablation bars, virtual sensors; PNG 300 dpi + SVG in `JOB_FOLDER/figures/`.
`identify mass --figures` adds the regression plot; `frf --figures` the s-plane.

### preflight
`preflight "PLAN" [--params P] [--config C]` (TW-A12). Per action: `verdict` (pass|warn|refuse),
`reasons[{level, text}]`, `predicted{cart_peak_mm, cart_peak_M1_mm, cart_peak_M2_mm,
cart_travel_limit_mm, wall_speed_peak_mm_s, wall_accel_mm_s2, move_time_s, F_wall_max_N,
torque_max_Nm, torque_margin_min, points[{f_Hz, amp_mm, cart_amp_mm, dwell_needed_s, settle_s,
may_not_settle, torque_margin, ...}]}`, `duration_s`; overall `verdict`, `duration_s_total`.
Refuse above 90 % of the cart travel limit or a torque margin < 1; warn above 75 %, margin < 1.5,
firmware clamps, or sweep points that need more than `settle` (2 % settling ≈ 4/(ζωn)).
Amplitudes: steps simulated on the firmware's trapezoid; sines/sweeps/ramps from |H|·A (M1) and the
describing function (M2), the larger (+10 % for the ramp-up) — TW-A13. *Note:* the requirement
text says to use M2 "only if M1 under-predicts the measured amplitude"; since M2 is never above M1,
that is read as "when a measured sweep shows M1 over-predicting the peak": with
`evidence.measured_peak_ratio` in the set, M2 is used near resonance. Exit code 4 on refuse.

### damping
`damping --params P [--factors 0.1,1,3] [--no-figures]` (TW-F4): free and step responses with
c = factor · c_cr. Summary: `c_cr_N_s_m, cases[{factor_of_c_cr, case, c_N_s_m, zeta,
step_overshoot_pct, free_min_mm}]`.

## 4. JSON envelope (TW-A2)

```json
{"ok": true, "schema": "omtp.twin/1", "command": "replay", "version": "1.0.0", "job_id": "...",
 "outputs": {"folder": "...", "metrics": "...", ...}, "summary": {...}, "warnings": [...],
 "provenance": {...}}
{"ok": false, "schema": "omtp.twin/1", "command": "...", "version": "...",
 "error": {"code": "INPUT_NOT_FOUND", "message": "...", "hint": "..."}}
```
Error codes: `USAGE, INPUT_NOT_FOUND, INPUT_ERROR, MISSING_INPUT, MISSING_PARAMS, PARAMS_INVALID,
BAD_SELECTOR, MODEL_ERROR, NUMERICAL_FAILURE, EMULATOR_REFUSED, NOTHING_TO_FIT, PREFLIGHT_REFUSED`.
`provenance` (TW-G6): `schema, command, created, host_version, git_commit, git_dirty, python,
numpy, scipy, inputs[{path, sha256}], params{name, sha256, path}, levels{name: switches},
solver, substeps_per_sample, seed`. `NaN` and infinities are written as `null`.

**Exit codes (TW-A3):** 0 success, 1 usage, 2 input or file error, 3 numerical failure,
4 preflight refused, 5 rig or port refused.

## 5. Files

### Twin output folder `data/twin/<job_id>/` (§7.2)
| File | Contents |
|---|---|
| `manifest.json` | provenance + options |
| `<run>__twin.csv` | `#` metadata (`twin.*`, `run.*`, `tag.*`, `cfg.*`), then the columns below |
| `metrics.json` | `runs[{run, path, kind, tags, levels{LABEL: {level, blocks, solver, substeps, x0_mm, pre_window_s, derived, sensor, time{...}, response{measured, model, errors}, torque{...}}}, frf_metrics, segments, twin_csv}]`, `ablation[]` |
| `frf.csv` | per sweep point: `run, f_Hz, settled, t_meas_start_s, t_meas_end_s, xin_amp_mm, meas_ratio, meas_gain_dB, meas_phase_raw_deg, meas_phase_corrected_deg, delay_phase_deg, fit_resid_pct, <L>_ratio, <L>_gain_dB, <L>_phase_deg, <L>_gain_err_dB, <L>_phase_err_deg` |
| `figures/*.png, *.svg` | report figures |

Twin CSV columns (present when the block is on): `t_s, xcmd_mm, x_meas_mm, x_raw_mm,
x_<L>_mm, res_<L>_mm (model − measured), v_<L>_mm_s, a_true_<L>_mm_s2, stuck_<L> (0/1),
torque_margin, a_meas_fd_mm_s2, a_virtual_mm_s2, a_filtered_mm_s2`. `<L>` is the level label
with non-alphanumerics replaced by `_` (`M1+delay` → `M1_delay`).

Metrics (TW-F14/F15): `time{window_s, n_samples, rms_residual_mm, max_residual_mm,
mean_residual_mm, nrmse_pct (of the measured range), r2}`; `response{measured, model,
errors{fd_Hz_error, fd_Hz_error_pct, zeta_error, zeta_error_pct, PO_pct_error, tp_s_error,
final_value_mm_error, ...}}` (same analysis on both, TW-G3); `frf_metrics{<L>: {points,
gain_err_rms_dB, gain_err_max_dB, phase_err_rms_deg, phase_err_max_deg, peak_f_err_Hz,
peak_height_err_dB}, excluded_unsettled_points}`. Phase (TW-M13): the sensor-delay phase
(−360·f·τ) is reported separately (`delay_phase_deg`); levels without the `delay` block are
compared with the delay-corrected measured phase, levels with it with the raw phase.

Ablation row: `run, kind, level, rms_residual_mm, max_residual_mm, nrmse_pct, r2,
gain_err_rms_dB, phase_err_rms_deg, fd_error_pct, zeta_error_pct`.

### Run CSV additions (host only, §7.3)
`# tag.<key>=<value>` for `config, added_mass_g, damper, damper_mass_g, spring_set, session, role
(bookend_start|test|bookend_end), source (rig|twin|emulator), note` (TW-D1; `param.mass_kg` is
filled from a `mass_kg` tag when empty); `# host.version`, `# host.git_commit`, `# host.git_dirty`
(TW-D3); `param.sensor_mode`, `param.mouse_bias`; column `x_raw_mm` (TW-D2) — the mouse position
before the host's bias correction and filtering, written when it differs from `x_mm`.

### Sweep table (TW-D4) and ramp table (TW-D5)
Sweep: `f_hz, amp_mm, ratio, ratio_db, phase_raw_deg, phase_corrected_deg, phase_model_deg,
t_start_s, t_settled_s, t_meas_start_s, t_meas_end_s, settled (1/0), n_cycles, fit_resid_pct`;
metadata `run_csv=<the continuous recording>`. Times on the ESP32 clock (the run's `t_s`).
Ramp: `f_hz, ratio, ratio_db, phase_raw_deg, phase_corrected_deg, model_ratio, model_phase_deg,
t_s`. Older sweeps without the table: segments are rebuilt from the `state` column (last
max(3, ⌈2f⌉) cycles of each SINE_STEADY stretch; settled unknown).

## 6. Real runs from scripts (`omtp_cli.py`, §8.2)

- `tag key=value …` action and `--tag key=value` option (TW-A7); a tag with an empty value is
  removed, `tag clear` removes all.
- `--plan session.json` (TW-A8): `{"session": "S1", "tags": {...}, "actions": [{"do": "...",
  "tags": {...}}, ...]}`; per-action tags apply to that action only. With `--json`, JSON Lines:
  `{"type": "preflight", ...}`, one `{"type": "action", "index", "action", "ok", "duration_s",
  ...}` per action as it completes, then `{"type": "report", ...}`.
- `sim_load NAME [config=C]` (TW-A9): the emulator takes the set's physics.
- `--dry-run` (TW-A10): the whole plan on SIMULATOR with `--params` physics; reports simulated
  durations, `predicted[{cart_peak_mm, cart_peak_from_start_mm, wall_range_mm, ...}]` and the
  preflight, never touching the port.
- Preflight is mandatory before a real run (exit 4, nothing sent, on refuse).

**Safety rules (§8.3):** no real motion unless the user asked for it in the current conversation;
preflight before any scripted real run; dry run first for every new plan; the first run of a new
test type is supervised at the rig; one program per port (the CLI says so if the UI holds it).

## 7. Shared filters (`omtp/filters.py`, §5.6)

`lowpass1, highpass1` (RC form α = Ts/(RC+Ts), by `fc_hz` or `R_ohm`+`C_F`; `discretization:
"tustin"` is exact at fc), `bandpass1` (high-pass then low-pass), `butter2` (low/high/band),
`moving_average`, `central_difference`, `savgol_derivative`, `accel_noise_floor`
(σa ≈ √6·(q/√12)/Ts²). Modes: `causal` (real time, phase lag) and `zero_phase` (forward-backward,
magnitude applied twice). `filters.apply(x, fs, spec)` returns the output and `filter.*` metadata
(TW-M23). The UI's moving average and Savitzky-Golay derivatives use the same code (TW-M24).
