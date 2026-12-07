# Commissioning data, 2026-12-05 and 2026-12-06 (reference only, not the paper's data set)

These runs were recorded while the rig, the firmware limits, the homing procedure and the digital twins
were being set up. They are kept for reference and provenance but are **not** the paper's test data.
They were moved here on 2026-12-06, before the real tests for the paper. New runs go to `data/runs/` as
before.

Do not mix these runs with paper runs.
* Several were taken under firmware 2.3.0, with different travel and acceleration clamps and different
  homing offsets.
* Friction changed between days: F_c ≈ 0.12 N on 12-05 and ≈ 0.25 N on 12-06, with m assumed 0.5 kg.

| Files (`runs/`) | Session | What | Notes |
|---|---|---|---|
| `omtp_step_20261205_031929_run1`, `_031940_run2` | 2026-12-05 | step 0→20 mm, 1000 mm/s, 15000 mm/s² | sensor mode not recorded (ESP assumed); first scripted runs |
| `omtp_step_20261205_032224_run1`, `_032236_run2` | 2026-12-05 | step 0→30 mm | as above |
| `omtp_step_20261206_020401` | S2 | step 0→30 mm | homed with 80 mm (too far); PC mouse |
| `omtp_step_20261206_020545` | S3 | step 0→30 mm | home offset 60 mm |
| `omtp_sweep_20261206_020740` + `omtp_sweep_table_20261206_020741` | S3 | stepped sine 4–7.5 Hz, 1.1 mm, 15 points (all settled) | peak 2.84 at 5.5 Hz; TRAJ_UNDERRUN at the start |
| `omtp_step_20261206_021245` … `_021434` (10 runs) | S4 | 10 × step 0→30 mm | home offset 53 mm; **source of `host/params/omtp_nominal.json`** (k₁, k₂, c, F_c) |
| `omtp_step_20261206_022505`, `_022514` | S5 | step 0→+35 mm at 15000, 0→−35 mm at 10000 mm/s² | home offset 43 mm; basis of the ±35 mm / −x 10000 mm/s² clamps |

`twin/replay_20261206_202339_07b8a5/` holds a Python-twin replay of the two S5 runs (M1–M3): metrics,
twin CSVs and figures.

## Still in use
* `host/params/omtp_nominal.json` was identified from the S4 runs and the S3 sweep. Its provenance lists
  those file names, which are unchanged.
* The web twin (`OMTP Digital Twin/OMTP_Digital_Twin.html`) still embeds these runs until it is re-packed
  with the paper runs. To re-pack these runs on purpose:
  `py -3.14 "OMTP Digital Twin/build/pack_data.py" --runs-dir data/reference/2026-12-05_06_commissioning/runs`.
* The Python twin can still read them by path, for example
  `py -3.14 host/omtp_twin.py --json replay data/reference/2026-12-05_06_commissioning/runs/omtp_step_20261206_021245.csv --params omtp_nominal`.

The CSVs are git-ignored (unlike the paper runs in `data/runs/`), so they exist only on the machine that recorded them. Back
them up, or remove the `data/reference/*/runs/*.csv` line from `.gitignore` to commit them.
