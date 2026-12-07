# Run log — paper tests (one test at a time, reviewed by the user)

Note: the 27 rejected or superseded files named below as discarded were deleted on 2026-12-07 after the paper data was
fixed; the accepted files are the ones in `INDEX.md`. The review plots and command logs mentioned here were local only.

Procedure (user, 2026-12-06; recorded with the session's helper scripts, since removed): home, then zero the sensor before and after every test (the mouse drifts); run → plot
(`review/`) → the user accepts or asks for a redo; every test twice (rep1, rep2). Files in `data/runs/` are renamed
`omtp_<kind>_<session>-<config>_<label>_<rep>_<stamp>.csv`; command logs in `logs/`.

| Time | Session | Test | Rep | Exit | File(s) | Review |
|---|---|---|---|---|---|---|
| 2026-12-06 18:52:09 | P2 (was logged P1: 100 g was on) | step_p30 (0→+30 mm, 1000 mm/s, 10000 mm/s²) | rep1 | 0 | omtp_step_P2-plus100_step_p30_rep1_20261206_185209.csv | accepted |
| 2026-12-06 18:55:03 | P2 (was logged P1: 100 g was on) | step_p30 | rep2 | 0 | omtp_step_P2-plus100_step_p30_rep2_20261206_185500.csv | accepted |
| 2026-12-06 18:59:50 | P2 | bookend_start | rep1 | 0 | omtp_step_P2-plus100_bookend_start_rep1_20261206_185947.csv | accepted; fn 5.98 Hz (step +30: 5.50) - user confirms the 100 g is on and rigid; small mass effect to be explained in analysis |
| 2026-12-06 19:01:39 | P2 | step_m30 | rep1 | 0 | omtp_step_P2-plus100_step_m30_rep1_20261206_190136.csv | accepted |
| 2026-12-06 19:02:25 | P2 | step_m30 | rep2 | 0 | omtp_step_P2-plus100_step_m30_rep2_20261206_190222.csv | accepted (step block reviewed together: review/P2_steps_overview.png) |
| 2026-12-06 19:06:39 | P2 | sine_3Hz_1p1mm | rep1 | 0 | omtp_sine_P2-plus100_sine_3Hz_1p1mm_rep1_20261206_190636.csv | REDO: mouse in hard contact (high friction), cart barely moved; moved to discarded/. User lowered the mouse after this run. |
| 2026-12-06 19:09:26 | P2 | sine_3Hz_1p1mm | rep1 | 0 | omtp_sine_P2-plus100_sine_3Hz_1p1mm_rep1_20261206_190923.csv | accepted (first run after lowering the mouse) |
| 2026-12-06 19:10:41 | P2 | sine_3Hz_1p1mm | rep2 | 0 | omtp_sine_P2-plus100_sine_3Hz_1p1mm_rep2_20261206_191038.csv | accepted (centre wander to be removed in analysis) |
| 2026-12-06 19:12:09 | P2 | sine_3Hz_3mm | rep1 | 0 | omtp_sine_P2-plus100_sine_3Hz_3mm_rep1_20261206_191206.csv | REDO (user); moved to discarded/ |
| 2026-12-06 19:13:16 | P2 | sine_3Hz_3mm | rep1 | 0 | omtp_sine_P2-plus100_sine_3Hz_3mm_rep1_20261206_191313.csv | accepted |
| 2026-12-06 19:14:02 | P2 | sine_3Hz_3mm | rep2 | 0 | omtp_sine_P2-plus100_sine_3Hz_3mm_rep2_20261206_191359.csv | accepted |
| 2026-12-06 19:14:43 | P2 | sine_8Hz_2p5mm | rep1 | 0 | omtp_sine_P2-plus100_sine_8Hz_2p5mm_rep1_20261206_191440.csv | REDO (user); moved to discarded/ |
| 2026-12-06 19:15:25 | P2 | sine_8Hz_2p5mm | rep1 | 0 | omtp_sine_P2-plus100_sine_8Hz_2p5mm_rep1_20261206_191523.csv | accepted |
| 2026-12-06 19:16:07 | P2 | sine_8Hz_2p5mm | rep2 | 0 | omtp_sine_P2-plus100_sine_8Hz_2p5mm_rep2_20261206_191605.csv | accepted |
| 2026-12-06 19:19:28 | P2 | sweep_coarse_3-8Hz | rep1 | 0 | omtp_sweep_P2-plus100_sweep_coarse_3-8Hz_rep1_20261206_191925.csv, omtp_sweep_table_P2-plus100_sweep_coarse_3-8Hz_rep1_20261206_191925.csv | REDO: friction too high (peak 0.89); user re-adjusted the mouse; moved to discarded/ |
| 2026-12-06 19:24:24 | P2 | sweep_coarse_3-8Hz | rep1 | 0 | omtp_sweep_P2-plus100_sweep_coarse_3-8Hz_rep1_20261206_192421.csv, omtp_sweep_table_P2-plus100_sweep_coarse_3-8Hz_rep1_20261206_192422.csv | REDO (user; peak 7.06 at 5.5 Hz, still growing there); moved to discarded/ |
| 2026-12-06 19:28:27 | P2 | sweep_coarse_3-8Hz | rep1 | 0 | omtp_sweep_P2-plus100_sweep_coarse_3-8Hz_rep1_20261206_192824.csv, omtp_sweep_table_P2-plus100_sweep_coarse_3-8Hz_rep1_20261206_192825.csv | REDO: mouse lost tracking at 5.5 Hz (reading ran to +105 mm with the wall back at 0); moved to discarded/ |
| 2026-12-06 19:35:02 | P2 | sweep_coarse_3-8Hz | rep1 | 0 | omtp_sweep_P2-plus100_sweep_coarse_3-8Hz_rep1_20261206_193459.csv, omtp_sweep_table_P2-plus100_sweep_coarse_3-8Hz_rep1_20261206_193459.csv | DISCARDED unreviewed (user: friction too high; mouse height being adjusted); moved to discarded/ |
| 2026-12-06 19:39:23 | P2 | sweep_coarse_3-8Hz_1p2mm | rep1 | 0 | omtp_sweep_P2-plus100_sweep_coarse_3-8Hz_1p2mm_rep1_20261206_193920.csv, omtp_sweep_table_P2-plus100_sweep_coarse_3-8Hz_1p2mm_rep1_20261206_193921.csv | accepted (peak 9.75 at 5.5 Hz, still growing there; centre drift to -4 mm) |
| 2026-12-06 19:42:30 | P2 | sweep_coarse_3-8Hz_1p2mm | rep2 | 0 | omtp_sweep_P2-plus100_sweep_coarse_3-8Hz_1p2mm_rep2_20261206_194227.csv, omtp_sweep_table_P2-plus100_sweep_coarse_3-8Hz_1p2mm_rep2_20261206_194228.csv | accepted (peak 7.89 at 5.5 Hz) |
| 2026-12-06 19:46:28 | P2 | sweep_fine_4p1-6p5Hz_1p2mm | rep1 | 0 | omtp_sweep_P2-plus100_sweep_fine_4p1-6p5Hz_1p2mm_rep1_20261206_194625.csv, omtp_sweep_table_P2-plus100_sweep_fine_4p1-6p5Hz_1p2mm_rep1_20261206_194626.csv | accepted (peak 7.11 at 5.6 Hz) |
| 2026-12-06 19:52:02 | P2 | sweep_fine_4p1-6p5Hz_1p2mm | rep2 | 0 | omtp_sweep_P2-plus100_sweep_fine_4p1-6p5Hz_1p2mm_rep2_20261206_195159.csv, omtp_sweep_table_P2-plus100_sweep_fine_4p1-6p5Hz_1p2mm_rep2_20261206_195159.csv | accepted; NOTE mouse slip: x jumps about +15 mm at t = 102 s (start of the 5.6 Hz point, in its settling time) and stays offset; per-point fits unaffected |
| 2026-12-06 19:56:49 | P2 | ramp_slow_0p025Hzps_1p2mm | rep1 | 0 | omtp_chirp_P2-plus100_ramp_slow_0p025Hzps_1p2mm_rep1_20261206_195646.csv, omtp_ramp_table_P2-plus100_ramp_slow_0p025Hzps_1p2mm_rep1_20261206_195647.csv | accepted (peak 6.71 at 5.66 Hz); NOTE mouse slip about -10 mm at t = 108 s; drop table outliers at 3.08 Hz and 9.03 Hz in analysis |
| 2026-12-06 20:01:34 | P2 | ramp_slow_0p025Hzps_1p2mm | rep2 | 0 | omtp_chirp_P2-plus100_ramp_slow_0p025Hzps_1p2mm_rep2_20261206_200131.csv, omtp_ramp_table_P2-plus100_ramp_slow_0p025Hzps_1p2mm_rep2_20261206_200131.csv | accepted (peak 6.13 at 5.64 Hz; edge outliers at 3.08 and 9.05 Hz) |
| 2026-12-06 20:03:19 | P2 | ramp_fast_0p1Hzps_1p2mm | rep1 | 0 | omtp_chirp_P2-plus100_ramp_fast_0p1Hzps_1p2mm_rep1_20261206_200317.csv, omtp_ramp_table_P2-plus100_ramp_fast_0p1Hzps_1p2mm_rep1_20261206_200317.csv | accepted (peak 4.97 at 5.75 Hz) |
| 2026-12-06 20:04:51 | P2 | ramp_fast_0p1Hzps_1p2mm | rep2 | 0 | omtp_chirp_P2-plus100_ramp_fast_0p1Hzps_1p2mm_rep2_20261206_200448.csv, omtp_ramp_table_P2-plus100_ramp_fast_0p1Hzps_1p2mm_rep2_20261206_200448.csv | accepted (peak 4.43 at 5.74 Hz) |
| 2026-12-06 20:05:38 | P2 | bookend_end | rep1 | 0 | omtp_step_P2-plus100_bookend_end_rep1_20261206_200535.csv | accepted (matches start bookend: review/P2_bookends.png) |
| 2026-12-06 20:12:10 | P2 | free (UI, by hand, ~30 mm toward +x) | rep1 | - | omtp_free_P2-plus100_free_rep1_20261206_201210.csv | accepted (release 30.7 mm, 14 peaks, fd 5.59 Hz; review/P2_free_ui.png) |
| 2026-12-06 20:13:05 | P2 | free (UI, by hand, ~30 mm toward +x) | rep2 | - | omtp_free_P2-plus100_free_rep2_20261206_201305.csv | accepted (release 30.5 mm, 14 peaks, fd 5.58 Hz) |
| 2026-12-06 20:16:23 | P1 | bookend_start | rep1 | 0 | omtp_step_P1-nominal_bookend_start_rep1_20261206_201620.csv | accepted (fd 6.63 Hz) |
| 2026-12-06 20:17:49 | P1 | step_p30 | rep1 | 0 | omtp_step_P1-nominal_step_p30_rep1_20261206_201746.csv | accepted |
| 2026-12-06 20:19:13 | P1 | step_p30 | rep2 | 0 | omtp_step_P1-nominal_step_p30_rep2_20261206_201910.csv | accepted |
| 2026-12-06 20:19:57 | P1 | step_m30 | rep1 | 0 | omtp_step_P1-nominal_step_m30_rep1_20261206_201954.csv | accepted |
| 2026-12-06 20:22:00 | P1 | step_m30 | rep2 | 0 | omtp_step_P1-nominal_step_m30_rep2_20261206_202157.csv | accepted (CLI PO -22.8 % is a sign slip; trace overshoot ~64 %) |
| 2026-12-06 20:23:00 | P1 | sine_3Hz_1p1mm | rep1 | 0 | omtp_sine_P1-nominal_sine_3Hz_1p1mm_rep1_20261206_202257.csv | REDO (user); moved to discarded/ |
| 2026-12-06 20:24:29 | P1 | sine_3Hz_1p1mm | rep1 | 0 | omtp_sine_P1-nominal_sine_3Hz_1p1mm_rep1_20261206_202427.csv | accepted |
| 2026-12-06 20:25:18 | P1 | sine_3Hz_1p1mm | rep2 | 0 | omtp_sine_P1-nominal_sine_3Hz_1p1mm_rep2_20261206_202516.csv | accepted |
| 2026-12-06 20:26:10 | P1 | sine_3Hz_3mm | rep1 | 0 | omtp_sine_P1-nominal_sine_3Hz_3mm_rep1_20261206_202607.csv | accepted |
| 2026-12-06 20:26:52 | P1 | sine_3Hz_3mm | rep2 | 0 | omtp_sine_P1-nominal_sine_3Hz_3mm_rep2_20261206_202650.csv | accepted |
| 2026-12-06 20:27:41 | P1 | sine_8Hz_2p5mm | rep1 | 0 | omtp_sine_P1-nominal_sine_8Hz_2p5mm_rep1_20261206_202739.csv | accepted |
| 2026-12-06 20:28:39 | P1 | sine_8Hz_2p5mm | rep2 | 0 | omtp_sine_P1-nominal_sine_8Hz_2p5mm_rep2_20261206_202836.csv | accepted |
| 2026-12-06 20:31:46 | P1 | sweep_coarse_3-8Hz_1p2mm | rep1 | 0 | omtp_sweep_P1-nominal_sweep_coarse_3-8Hz_1p2mm_rep1_20261206_203143.csv, omtp_sweep_table_P1-nominal_sweep_coarse_3-8Hz_1p2mm_rep1_20261206_203143.csv | accepted (peak 7.28 at 6.75 Hz) |
| 2026-12-06 20:34:45 | P1 | sweep_coarse_3-8Hz_1p2mm | rep2 | 0 | omtp_sweep_P1-nominal_sweep_coarse_3-8Hz_1p2mm_rep2_20261206_203442.csv, omtp_sweep_table_P1-nominal_sweep_coarse_3-8Hz_1p2mm_rep2_20261206_203443.csv | accepted (peak 5.87 at 6.75 Hz) |
| 2026-12-06 20:38:41 | P1 | sweep_fine_5p0-7p4Hz_1p2mm | rep1 | 0 | omtp_sweep_P1-nominal_sweep_fine_5p0-7p4Hz_1p2mm_rep1_20261206_203838.csv, omtp_sweep_table_P1-nominal_sweep_fine_5p0-7p4Hz_1p2mm_rep1_20261206_203839.csv | accepted (peak 6.25 at 6.6 Hz); NOTE brief dip to -5 mm at t = 105 s (settling of the 6.4-6.5 Hz point) |
| 2026-12-06 20:42:48 | P1 | sweep_fine_5p0-7p4Hz_1p2mm | rep2 | 0 | omtp_sweep_P1-nominal_sweep_fine_5p0-7p4Hz_1p2mm_rep2_20261206_204244.csv, omtp_sweep_table_P1-nominal_sweep_fine_5p0-7p4Hz_1p2mm_rep2_20261206_204246.csv | accepted (peak 5.73 at 6.7 Hz) |
| 2026-12-06 20:46:54 | P1 | ramp_slow_0p025Hzps_1p2mm | rep1 | 0 | omtp_chirp_P1-nominal_ramp_slow_0p025Hzps_1p2mm_rep1_20261206_204651.csv, omtp_ramp_table_P1-nominal_ramp_slow_0p025Hzps_1p2mm_rep1_20261206_204652.csv | REDO (user; friction-limited at 3-4 Hz); moved to discarded/ |
| 2026-12-06 20:54:40 | P1 | ramp_slow_0p025Hzps_1p2mm | rep1 | 0 | omtp_chirp_P1-nominal_ramp_slow_0p025Hzps_1p2mm_rep1_20261206_205437.csv, omtp_ramp_table_P1-nominal_ramp_slow_0p025Hzps_1p2mm_rep1_20261206_205437.csv | REDO: mouse lost tracking near resonance (reading ran to -190 mm); moved to discarded/ |
| 2026-12-06 20:59 | P1 | ramp_slow_0p025Hzps_1p1mm | rep1 | aborted | - (nothing saved) | ABORTED by the user mid-ramp (mouse raised too far); rig stopped by host timeout, idle at 0 |
| 2026-12-06 21:02:33 | P1 | ramp_slow_0p025Hzps_1p1mm | rep1 | 0 | omtp_chirp_P1-nominal_ramp_slow_0p025Hzps_1p1mm_rep1_20261206_210230.csv, omtp_ramp_table_P1-nominal_ramp_slow_0p025Hzps_1p1mm_rep1_20261206_210231.csv | KEPT as evidence (user): with low friction the mouse drifts one way (reading creeps to -100 mm through resonance); peak 12.3 at 6.66 Hz likely biased. Explains the switch to 1.7 mm with higher mouse contact |
| 2026-12-06 21:04:29 | P1 | ramp_slow_0p025Hzps_1p7mm | rep1 | 4 | - | preflight refused (exit 4); nothing recorded (duplicate of the row below) |
| 2026-12-06 21:06 | P1 | ramp_slow_0p025Hzps_1p7mm | rep1 | 4 | - (nothing sent) | preflight REFUSED (predicted cart 34.3 mm > 90 % of 35 mm); user chose 1.5 mm |
| 2026-12-06 21:08 | P1 | ramp_slow_0p025Hzps_1p5mm | rep1 | aborted | - (nothing saved) | ABORTED by the user (friction too high); rig stopped |
| 2026-12-06 21:10:58 | P1 | ramp_slow_0p025Hzps_1p5mm | rep1 | 0 | omtp_chirp_P1-nominal_ramp_slow_0p025Hzps_1p5mm_rep1_20261206_211055.csv, omtp_ramp_table_P1-nominal_ramp_slow_0p025Hzps_1p5mm_rep1_20261206_211056.csv | accepted (peak 7.59 at 6.75 Hz); NOTE mouse glitch at t = 150 s (spike to -20 mm, recovers) |
| 2026-12-06 21:17:37 | P1 | ramp_slow_0p025Hzps_3-10Hz_1p5mm | rep2 | 0 | omtp_chirp_P1-nominal_ramp_slow_0p025Hzps_3-10Hz_1p5mm_rep2_20261206_211734.csv, omtp_ramp_table_P1-nominal_ramp_slow_0p025Hzps_3-10Hz_1p5mm_rep2_20261206_211735.csv | accepted (peak 4.99 at 6.74 Hz); NOTE mouse slip at t = 152 s (centre -6 mm after); outlier at 5.03 Hz; amp trimmed to 1.45 mm near 10 Hz |
| 2026-12-06 21:19:39 | P1 | ramp_fast_0p1Hzps_3-10Hz_1p5mm | rep1 | 0 | omtp_chirp_P1-nominal_ramp_fast_0p1Hzps_3-10Hz_1p5mm_rep1_20261206_211937.csv, omtp_ramp_table_P1-nominal_ramp_fast_0p1Hzps_3-10Hz_1p5mm_rep1_20261206_211937.csv | accepted (peak 3.42 at 6.81 Hz) |
| 2026-12-06 21:21:27 | P1 | ramp_fast_0p1Hzps_3-10Hz_1p5mm | rep2 | 0 | omtp_chirp_P1-nominal_ramp_fast_0p1Hzps_3-10Hz_1p5mm_rep2_20261206_212124.csv, omtp_ramp_table_P1-nominal_ramp_fast_0p1Hzps_3-10Hz_1p5mm_rep2_20261206_212124.csv | accepted (peak 3.44 at 6.78 Hz) |
| 2026-12-06 21:22:14 | P1 | bookend_end | rep1 | 0 | omtp_step_P1-nominal_bookend_end_rep1_20261206_212211.csv | accepted (higher friction than start: mouse raised for the ramps, as intended by the user; review/P1_bookends.png) |
| 2026-12-06 21:30:29 | P1 | free (UI, by hand, 30mm) | rep1 | - | omtp_free_P1-nominal_free_30mm_rep1_20261206_213029.csv | accepted as recorded; pull ~30 mm by hand (user: not so clean); first swing reaches -31.4 mm and the cart comes to rest about -6.5 mm off zero (review/P1_free_ui.png) |
| 2026-12-06 21:31:13 | P1 | free (UI, by hand, 20mm) | rep2 | - | omtp_free_P1-nominal_free_20mm_rep2_20261206_213113.csv | accepted as recorded; pull ~20 mm by hand (user: clean); release 21.5 mm, 7 peaks, rests at -0.2 mm (review/P1_free_ui.png) |
| 2026-12-06 21:31:42 | P1 | free (UI, by hand, 30mm) | rep3 | - | omtp_free_P1-nominal_free_30mm_rep3_20261206_213142.csv | accepted as recorded; pull ~30 mm by hand (user: semi-clean); release 31.3 mm, 11 peaks, rests at -1.9 mm (review/P1_free_ui.png) |
| 2026-12-06 21:40:29 | P3 | bookend_start | rep1 | 0 | omtp_step_P3-damper_on_bookend_start_rep1_20261206_214027.csv | accepted (fd 5.80 Hz; magnets add ~70 g if springs unchanged) |
| 2026-12-06 21:41:43 | P3 | step_p30 | rep1 | 0 | omtp_step_P3-damper_on_step_p30_rep1_20261206_214139.csv | accepted |
| 2026-12-06 21:42:30 | P3 | step_p30 | rep2 | 0 | omtp_step_P3-damper_on_step_p30_rep2_20261206_214227.csv | accepted |
| 2026-12-06 21:43:24 | P3 | step_m30 | rep1 | 0 | omtp_step_P3-damper_on_step_m30_rep1_20261206_214321.csv | accepted |
| 2026-12-06 21:44:04 | P3 | step_m30 | rep2 | 0 | omtp_step_P3-damper_on_step_m30_rep2_20261206_214401.csv | accepted |
| 2026-12-06 21:44:49 | P3 | sine_3Hz_1p1mm | rep1 | 0 | omtp_sine_P3-damper_on_sine_3Hz_1p1mm_rep1_20261206_214447.csv | REDO (user: friction too high; X/Xin 0.07); moved to discarded/ |
| 2026-12-06 21:48:03 | P3 | sine_3Hz_1p1mm | rep1 | 0 | omtp_sine_P3-damper_on_sine_3Hz_1p1mm_rep1_20261206_214800.csv | not used: X/Xin 0.13, the cart barely reached the mouse; user switched P3 to damper + 100 g; moved to discarded/ |
| 2026-12-06 21:52:35 | P3 | bookend_start | rep1 | 0 | omtp_step_P3-damper_on_plus100_bookend_start_rep1_20261206_215232.csv | accepted (fd 5.02 Hz) |
| 2026-12-06 21:53:37 | P3 | step_p30 | rep1 | 0 | omtp_step_P3-damper_on_plus100_step_p30_rep1_20261206_215334.csv | SUPERSEDED (user): taken before the mouse check, suspected direction bias (G 0.42 vs 0.51 for -30); moved to discarded/ |
| 2026-12-06 21:54:33 | P3 | step_p30 | rep2 | 0 | omtp_step_P3-damper_on_plus100_step_p30_rep2_20261206_215430.csv | SUPERSEDED (user): taken before the mouse check, suspected direction bias (G 0.42 vs 0.51 for -30); moved to discarded/ |
| 2026-12-06 21:55:45 | P3 | step_m30 | rep1 | 0 | omtp_step_P3-damper_on_plus100_step_m30_rep1_20261206_215542.csv | REDO: suspected direction-dependent mouse slip (settled -22.3 mm vs +12.5 for +30; centre walks while ringing); moved to discarded/ |
| 2026-12-06 21:58:11 | P3 | step_m30 | rep1 | 0 | omtp_step_P3-damper_on_plus100_step_m30_rep1_20261206_215808.csv | accepted (after mouse check) |
| 2026-12-06 21:59:05 | P3 | step_m30 | rep2 | 0 | omtp_step_P3-damper_on_plus100_step_m30_rep2_20261206_215902.csv | accepted |
| 2026-12-06 21:59:46 | P3 | step_p30 | rep1 | 0 | omtp_step_P3-damper_on_plus100_step_p30_rep1_20261206_215943.csv | accepted (after mouse check) |
| 2026-12-06 22:01:14 | P3 | step_p30 | rep2 | 0 | omtp_step_P3-damper_on_plus100_step_p30_rep2_20261206_220111.csv | accepted |
| 2026-12-06 22:01:57 | P3 | sine_3Hz_1p1mm | rep1 | 0 | omtp_sine_P3-damper_on_plus100_sine_3Hz_1p1mm_rep1_20261206_220155.csv | REDO (user: friction too high; X/Xin 0.025, cart essentially stuck); moved to discarded/ |
| 2026-12-06 22:02:47 | P3 | sine_3Hz_1p2mm | rep1 | 0 | omtp_sine_P3-damper_on_plus100_sine_3Hz_1p2mm_rep1_20261206_220245.csv | accepted |
| 2026-12-06 22:03:29 | P3 | sine_3Hz_1p2mm | rep2 | 0 | omtp_sine_P3-damper_on_plus100_sine_3Hz_1p2mm_rep2_20261206_220326.csv | REDO (user; mouse slip at 7 s); moved to discarded/ |
| 2026-12-06 22:04:27 | P3 | sine_3Hz_1p2mm | rep2 | 0 | omtp_sine_P3-damper_on_plus100_sine_3Hz_1p2mm_rep2_20261206_220424.csv | accepted |
| 2026-12-06 22:05:13 | P3 | sine_3Hz_3mm | rep1 | 0 | omtp_sine_P3-damper_on_plus100_sine_3Hz_3mm_rep1_20261206_220511.csv | accepted |
| 2026-12-06 22:05:57 | P3 | sine_3Hz_3mm | rep2 | 0 | omtp_sine_P3-damper_on_plus100_sine_3Hz_3mm_rep2_20261206_220554.csv | SUPERSEDED (user redo): mouse slip at t = 5 s; moved to discarded/ |
| 2026-12-06 22:06:47 | P3 | sine_8Hz_2p5mm | rep1 | 0 | omtp_sine_P3-damper_on_plus100_sine_8Hz_2p5mm_rep1_20261206_220644.csv | SUPERSEDED (user redo): mouse drift about 2x the 0.84 mm motion; moved to discarded/ |
| 2026-12-06 22:08:53 | P3 | sine_8Hz_2p5mm | rep2 | 0 | omtp_sine_P3-damper_on_plus100_sine_8Hz_2p5mm_rep2_20261206_220851.csv | SUPERSEDED (user redo): mouse drift about 2x the 0.84 mm motion; moved to discarded/ |
| 2026-12-06 21:30:10 | P1 | free (UI auto-save) | - | - | omtp_free_20261206_213010.csv | DUPLICATE of P1 free rep1 (identical samples; the UI also saved it to data/runs); moved to discarded/ |
| 2026-12-06 23:53:37 | P3 | sine_8Hz_2p5mm | rep1 | 0 | omtp_sine_P3-damper_on_plus100_sine_8Hz_2p5mm_rep1_20261206_235335.csv | accepted (redo; drift -0.03 mm over 9 s) |
| 2026-12-06 23:54:26 | P3 | sine_8Hz_2p5mm | rep2 | 0 | omtp_sine_P3-damper_on_plus100_sine_8Hz_2p5mm_rep2_20261206_235423.csv | accepted (redo; drift +0.2 mm over 9 s) |
| 2026-12-06 23:55:44 | P3 | sine_3Hz_3mm | rep2 | 0 | omtp_sine_P3-damper_on_plus100_sine_3Hz_3mm_rep2_20261206_235540.csv | accepted (redo, clean) |
| 2026-12-06 23:58:39 | P3 | sweep_coarse_3-8Hz_1p2mm | rep1 | 0 | omtp_sweep_P3-damper_on_plus100_sweep_coarse_3-8Hz_1p2mm_rep1_20261206_235836.csv, omtp_sweep_table_P3-damper_on_plus100_sweep_coarse_3-8Hz_1p2mm_rep1_20261206_235836.csv | accepted (peak 2.50 at 5.0 Hz); NOTE small mouse wobble at 125-130 s |
| 2026-12-07 00:01:37 | P3 | sweep_coarse_3-8Hz_1p2mm | rep2 | 0 | omtp_sweep_P3-damper_on_plus100_sweep_coarse_3-8Hz_1p2mm_rep2_20261207_000134.csv, omtp_sweep_table_P3-damper_on_plus100_sweep_coarse_3-8Hz_1p2mm_rep2_20261207_000134.csv | accepted (peak 2.50 at 5.0 Hz) |
| 2026-12-07 00:05:22 | P3 | sweep_fine_3p8-6p2Hz_1p2mm | rep1 | 0 | omtp_sweep_P3-damper_on_plus100_sweep_fine_3p8-6p2Hz_1p2mm_rep1_20261207_000519.csv, omtp_sweep_table_P3-damper_on_plus100_sweep_fine_3p8-6p2Hz_1p2mm_rep1_20261207_000519.csv | accepted (peak 2.50 at 5.1 Hz) |
| 2026-12-07 00:09:19 | P3 | sweep_fine_3p8-6p2Hz_1p2mm | rep2 | 0 | omtp_sweep_P3-damper_on_plus100_sweep_fine_3p8-6p2Hz_1p2mm_rep2_20261207_000916.csv, omtp_sweep_table_P3-damper_on_plus100_sweep_fine_3p8-6p2Hz_1p2mm_rep2_20261207_000917.csv | accepted (peak 2.77 at 5.1 Hz); NOTE gradual centre drift to -5 mm |
| 2026-12-07 00:14:52 | P3 | ramp_slow_0p025Hzps_3-10Hz_1p5mm | rep1 | 0 | omtp_chirp_P3-damper_on_plus100_ramp_slow_0p025Hzps_3-10Hz_1p5mm_rep1_20261207_001449.csv, omtp_ramp_table_P3-damper_on_plus100_ramp_slow_0p025Hzps_3-10Hz_1p5mm_rep1_20261207_001449.csv | accepted (peak 6.62 at 5.22 Hz); outliers at 5.05 Hz and end point; mouse wobble 230-260 s |
| 2026-12-07 00:20:23 | P3 | ramp_slow_0p025Hzps_3-8Hz_1p5mm | rep2 | 0 | omtp_chirp_P3-damper_on_plus100_ramp_slow_0p025Hzps_3-8Hz_1p5mm_rep2_20261207_002020.csv, omtp_ramp_table_P3-damper_on_plus100_ramp_slow_0p025Hzps_3-8Hz_1p5mm_rep2_20261207_002021.csv | accepted (peak 7.07 at 5.22 Hz) |
| 2026-12-07 00:22:04 | P3 | ramp_fast_0p1Hzps_3-8Hz_1p5mm | rep1 | 0 | omtp_chirp_P3-damper_on_plus100_ramp_fast_0p1Hzps_3-8Hz_1p5mm_rep1_20261207_002202.csv, omtp_ramp_table_P3-damper_on_plus100_ramp_fast_0p1Hzps_3-8Hz_1p5mm_rep1_20261207_002202.csv | accepted (peak 5.06 at 5.29 Hz) |
| 2026-12-07 00:23:40 | P3 | ramp_fast_0p1Hzps_3-8Hz_1p5mm | rep2 | 0 | omtp_chirp_P3-damper_on_plus100_ramp_fast_0p1Hzps_3-8Hz_1p5mm_rep2_20261207_002337.csv, omtp_ramp_table_P3-damper_on_plus100_ramp_fast_0p1Hzps_3-8Hz_1p5mm_rep2_20261207_002338.csv | accepted (peak 4.96 at 5.32 Hz) |
| 2026-12-07 00:24:53 | P3 | bookend_end | rep1 | 0 | omtp_step_P3-damper_on_plus100_bookend_end_rep1_20261207_002450.csv | accepted (higher friction than start: mouse re-set during P3; review/P3_bookends.png) |
| 2026-12-07 00:29:10 | P3 | sweep_fine_3p8-6p2Hz_1p5mm | rep1 | 0 | omtp_sweep_P3-damper_on_plus100_sweep_fine_3p8-6p2Hz_1p5mm_rep1_20261207_002907.csv, omtp_sweep_table_P3-damper_on_plus100_sweep_fine_3p8-6p2Hz_1p5mm_rep1_20261207_002908.csv | accepted (peak 6.80 at 5.1 Hz); NOTE mouse slip +15 mm at t = 98 s (settling of the 5.2 Hz point) |
| 2026-12-07 00:35:45 | P3 | free (UI, by hand, ~30 mm) | rep1 | - | omtp_free_P3-damper_on_plus100_free_30mm_rep1_20261207_003545.csv | accepted; release 32.2 mm, 13 peaks, rests at +0.6 mm (review/P3_free_ui.png) |
| 2026-12-07 00:36:08 | P3 | free (UI, by hand, ~30 mm) | rep2 | - | omtp_free_P3-damper_on_plus100_free_30mm_rep2_20261207_003608.csv | accepted; release 30.7 mm, 13 peaks, rests at 0.0 mm (review/P3_free_ui.png) |
