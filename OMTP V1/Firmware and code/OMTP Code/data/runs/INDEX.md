# Run index — paper tests (2026-12-06/07)

Configurations: P1 nominal; P2 plus100 (+100 g); P3 damper_on_plus100 (magnets 1+1 + 100 g); `P3-damper_on` = partial extra config (magnets 1+1, no added mass, steps only). The full review history, including the rejected attempts, is in `RUNLOG.md` in this folder.

100 files.

| File | Session | Config | Test | Rep | Recorded | Review / notes |
|---|---|---|---|---|---|---|
| omtp_step_P1-nominal_bookend_start_rep1_20261206_201620.csv | P1 | nominal | bookend_start | rep1 | 2026-12-06 20:16:20 | accepted (fd 6.63 Hz) |
| omtp_step_P1-nominal_step_p30_rep1_20261206_201746.csv | P1 | nominal | step_p30 | rep1 | 2026-12-06 20:17:46 | accepted |
| omtp_step_P1-nominal_step_p30_rep2_20261206_201910.csv | P1 | nominal | step_p30 | rep2 | 2026-12-06 20:19:10 | accepted |
| omtp_step_P1-nominal_step_m30_rep1_20261206_201954.csv | P1 | nominal | step_m30 | rep1 | 2026-12-06 20:19:54 | accepted |
| omtp_step_P1-nominal_step_m30_rep2_20261206_202157.csv | P1 | nominal | step_m30 | rep2 | 2026-12-06 20:21:57 | accepted (CLI PO -22.8 % is a sign slip; trace overshoot ~64 %) |
| omtp_sine_P1-nominal_sine_3Hz_1p1mm_rep1_20261206_202427.csv | P1 | nominal | sine_3Hz_1p1mm | rep1 | 2026-12-06 20:24:27 | accepted |
| omtp_sine_P1-nominal_sine_3Hz_1p1mm_rep2_20261206_202516.csv | P1 | nominal | sine_3Hz_1p1mm | rep2 | 2026-12-06 20:25:16 | accepted |
| omtp_sine_P1-nominal_sine_3Hz_3mm_rep1_20261206_202607.csv | P1 | nominal | sine_3Hz_3mm | rep1 | 2026-12-06 20:26:07 | accepted |
| omtp_sine_P1-nominal_sine_3Hz_3mm_rep2_20261206_202650.csv | P1 | nominal | sine_3Hz_3mm | rep2 | 2026-12-06 20:26:50 | accepted |
| omtp_sine_P1-nominal_sine_8Hz_2p5mm_rep1_20261206_202739.csv | P1 | nominal | sine_8Hz_2p5mm | rep1 | 2026-12-06 20:27:39 | accepted |
| omtp_sine_P1-nominal_sine_8Hz_2p5mm_rep2_20261206_202836.csv | P1 | nominal | sine_8Hz_2p5mm | rep2 | 2026-12-06 20:28:36 | accepted |
| omtp_sweep_P1-nominal_sweep_coarse_3-8Hz_1p2mm_rep1_20261206_203143.csv | P1 | nominal | sweep_coarse_3-8Hz_1p2mm | rep1 | 2026-12-06 20:31:43 | accepted (peak 7.28 at 6.75 Hz) |
| omtp_sweep_table_P1-nominal_sweep_coarse_3-8Hz_1p2mm_rep1_20261206_203143.csv | P1 | nominal | sweep_coarse_3-8Hz_1p2mm (table) | rep1 | 2026-12-06 20:31:43 | accepted (peak 7.28 at 6.75 Hz) |
| omtp_sweep_P1-nominal_sweep_coarse_3-8Hz_1p2mm_rep2_20261206_203442.csv | P1 | nominal | sweep_coarse_3-8Hz_1p2mm | rep2 | 2026-12-06 20:34:42 | accepted (peak 5.87 at 6.75 Hz) |
| omtp_sweep_table_P1-nominal_sweep_coarse_3-8Hz_1p2mm_rep2_20261206_203443.csv | P1 | nominal | sweep_coarse_3-8Hz_1p2mm (table) | rep2 | 2026-12-06 20:34:43 | accepted (peak 5.87 at 6.75 Hz) |
| omtp_sweep_P1-nominal_sweep_fine_5p0-7p4Hz_1p2mm_rep1_20261206_203838.csv | P1 | nominal | sweep_fine_5p0-7p4Hz_1p2mm | rep1 | 2026-12-06 20:38:38 | accepted (peak 6.25 at 6.6 Hz); NOTE brief dip to -5 mm at t = 105 s (settling of the 6.4-6.5 Hz point) |
| omtp_sweep_table_P1-nominal_sweep_fine_5p0-7p4Hz_1p2mm_rep1_20261206_203839.csv | P1 | nominal | sweep_fine_5p0-7p4Hz_1p2mm (table) | rep1 | 2026-12-06 20:38:39 | accepted (peak 6.25 at 6.6 Hz); NOTE brief dip to -5 mm at t = 105 s (settling of the 6.4-6.5 Hz point) |
| omtp_sweep_P1-nominal_sweep_fine_5p0-7p4Hz_1p2mm_rep2_20261206_204244.csv | P1 | nominal | sweep_fine_5p0-7p4Hz_1p2mm | rep2 | 2026-12-06 20:42:44 | accepted (peak 5.73 at 6.7 Hz) |
| omtp_sweep_table_P1-nominal_sweep_fine_5p0-7p4Hz_1p2mm_rep2_20261206_204246.csv | P1 | nominal | sweep_fine_5p0-7p4Hz_1p2mm (table) | rep2 | 2026-12-06 20:42:46 | accepted (peak 5.73 at 6.7 Hz) |
| omtp_chirp_P1-nominal_ramp_slow_0p025Hzps_1p1mm_rep1_20261206_210230.csv | P1 | nominal | ramp_slow_0p025Hzps_1p1mm | rep1 | 2026-12-06 21:02:30 | KEPT as evidence (user): with low friction the mouse drifts one way (reading creeps to -100 mm through resonance); peak 12.3 at 6.66 Hz likely biased. Explains the switch to 1.7 mm with higher mouse contact |
| omtp_ramp_table_P1-nominal_ramp_slow_0p025Hzps_1p1mm_rep1_20261206_210231.csv | P1 | nominal | ramp_slow_0p025Hzps_1p1mm (table) | rep1 | 2026-12-06 21:02:31 | KEPT as evidence (user): with low friction the mouse drifts one way (reading creeps to -100 mm through resonance); peak 12.3 at 6.66 Hz likely biased. Explains the switch to 1.7 mm with higher mouse contact |
| omtp_chirp_P1-nominal_ramp_slow_0p025Hzps_1p5mm_rep1_20261206_211055.csv | P1 | nominal | ramp_slow_0p025Hzps_1p5mm | rep1 | 2026-12-06 21:10:55 | accepted (peak 7.59 at 6.75 Hz); NOTE mouse glitch at t = 150 s (spike to -20 mm, recovers) |
| omtp_ramp_table_P1-nominal_ramp_slow_0p025Hzps_1p5mm_rep1_20261206_211056.csv | P1 | nominal | ramp_slow_0p025Hzps_1p5mm (table) | rep1 | 2026-12-06 21:10:56 | accepted (peak 7.59 at 6.75 Hz); NOTE mouse glitch at t = 150 s (spike to -20 mm, recovers) |
| omtp_chirp_P1-nominal_ramp_slow_0p025Hzps_3-10Hz_1p5mm_rep2_20261206_211734.csv | P1 | nominal | ramp_slow_0p025Hzps_3-10Hz_1p5mm | rep2 | 2026-12-06 21:17:34 | accepted (peak 4.99 at 6.74 Hz); NOTE mouse slip at t = 152 s (centre -6 mm after); outlier at 5.03 Hz; amp trimmed to 1.45 mm near 10 Hz |
| omtp_ramp_table_P1-nominal_ramp_slow_0p025Hzps_3-10Hz_1p5mm_rep2_20261206_211735.csv | P1 | nominal | ramp_slow_0p025Hzps_3-10Hz_1p5mm (table) | rep2 | 2026-12-06 21:17:35 | accepted (peak 4.99 at 6.74 Hz); NOTE mouse slip at t = 152 s (centre -6 mm after); outlier at 5.03 Hz; amp trimmed to 1.45 mm near 10 Hz |
| omtp_chirp_P1-nominal_ramp_fast_0p1Hzps_3-10Hz_1p5mm_rep1_20261206_211937.csv | P1 | nominal | ramp_fast_0p1Hzps_3-10Hz_1p5mm | rep1 | 2026-12-06 21:19:37 | accepted (peak 3.42 at 6.81 Hz) |
| omtp_ramp_table_P1-nominal_ramp_fast_0p1Hzps_3-10Hz_1p5mm_rep1_20261206_211937.csv | P1 | nominal | ramp_fast_0p1Hzps_3-10Hz_1p5mm (table) | rep1 | 2026-12-06 21:19:37 | accepted (peak 3.42 at 6.81 Hz) |
| omtp_chirp_P1-nominal_ramp_fast_0p1Hzps_3-10Hz_1p5mm_rep2_20261206_212124.csv | P1 | nominal | ramp_fast_0p1Hzps_3-10Hz_1p5mm | rep2 | 2026-12-06 21:21:24 | accepted (peak 3.44 at 6.78 Hz) |
| omtp_ramp_table_P1-nominal_ramp_fast_0p1Hzps_3-10Hz_1p5mm_rep2_20261206_212124.csv | P1 | nominal | ramp_fast_0p1Hzps_3-10Hz_1p5mm (table) | rep2 | 2026-12-06 21:21:24 | accepted (peak 3.44 at 6.78 Hz) |
| omtp_step_P1-nominal_bookend_end_rep1_20261206_212211.csv | P1 | nominal | bookend_end | rep1 | 2026-12-06 21:22:11 | accepted (higher friction than start: mouse raised for the ramps, as intended by the user) |
| omtp_free_P1-nominal_free_30mm_rep1_20261206_213029.csv | P1 | nominal | free_30mm | rep1 | 2026-12-06 21:30:29 | accepted as recorded; pull ~30 mm by hand (user: not so clean); first swing reaches -31.4 mm and the cart comes to rest about -6.5 mm off zero |
| omtp_free_P1-nominal_free_20mm_rep2_20261206_213113.csv | P1 | nominal | free_20mm | rep2 | 2026-12-06 21:31:13 | accepted as recorded; pull ~20 mm by hand (user: clean); release 21.5 mm, 7 peaks, rests at -0.2 mm |
| omtp_free_P1-nominal_free_30mm_rep3_20261206_213142.csv | P1 | nominal | free_30mm | rep3 | 2026-12-06 21:31:42 | accepted as recorded; pull ~30 mm by hand (user: semi-clean); release 31.3 mm, 11 peaks, rests at -1.9 mm |
| omtp_step_P2-plus100_step_p30_rep1_20261206_185209.csv | P2 | plus100 | step_p30 | rep1 | 2026-12-06 18:52:09 | accepted |
| omtp_step_P2-plus100_step_p30_rep2_20261206_185500.csv | P2 | plus100 | step_p30 | rep2 | 2026-12-06 18:55:00 | accepted |
| omtp_step_P2-plus100_bookend_start_rep1_20261206_185947.csv | P2 | plus100 | bookend_start | rep1 | 2026-12-06 18:59:47 | accepted; fn 5.98 Hz (step +30: 5.50) - user confirms the 100 g is on and rigid; small mass effect to be explained in analysis |
| omtp_step_P2-plus100_step_m30_rep1_20261206_190136.csv | P2 | plus100 | step_m30 | rep1 | 2026-12-06 19:01:36 | accepted |
| omtp_step_P2-plus100_step_m30_rep2_20261206_190222.csv | P2 | plus100 | step_m30 | rep2 | 2026-12-06 19:02:22 | accepted (step block reviewed together: |
| omtp_sine_P2-plus100_sine_3Hz_1p1mm_rep1_20261206_190923.csv | P2 | plus100 | sine_3Hz_1p1mm | rep1 | 2026-12-06 19:09:23 | accepted (first run after lowering the mouse) |
| omtp_sine_P2-plus100_sine_3Hz_1p1mm_rep2_20261206_191038.csv | P2 | plus100 | sine_3Hz_1p1mm | rep2 | 2026-12-06 19:10:38 | accepted (centre wander to be removed in analysis) |
| omtp_sine_P2-plus100_sine_3Hz_3mm_rep1_20261206_191313.csv | P2 | plus100 | sine_3Hz_3mm | rep1 | 2026-12-06 19:13:13 | accepted |
| omtp_sine_P2-plus100_sine_3Hz_3mm_rep2_20261206_191359.csv | P2 | plus100 | sine_3Hz_3mm | rep2 | 2026-12-06 19:13:59 | accepted |
| omtp_sine_P2-plus100_sine_8Hz_2p5mm_rep1_20261206_191523.csv | P2 | plus100 | sine_8Hz_2p5mm | rep1 | 2026-12-06 19:15:23 | accepted |
| omtp_sine_P2-plus100_sine_8Hz_2p5mm_rep2_20261206_191605.csv | P2 | plus100 | sine_8Hz_2p5mm | rep2 | 2026-12-06 19:16:05 | accepted |
| omtp_sweep_P2-plus100_sweep_coarse_3-8Hz_1p2mm_rep1_20261206_193920.csv | P2 | plus100 | sweep_coarse_3-8Hz_1p2mm | rep1 | 2026-12-06 19:39:20 | accepted (peak 9.75 at 5.5 Hz, still growing there; centre drift to -4 mm) |
| omtp_sweep_table_P2-plus100_sweep_coarse_3-8Hz_1p2mm_rep1_20261206_193921.csv | P2 | plus100 | sweep_coarse_3-8Hz_1p2mm (table) | rep1 | 2026-12-06 19:39:21 | accepted (peak 9.75 at 5.5 Hz, still growing there; centre drift to -4 mm) |
| omtp_sweep_P2-plus100_sweep_coarse_3-8Hz_1p2mm_rep2_20261206_194227.csv | P2 | plus100 | sweep_coarse_3-8Hz_1p2mm | rep2 | 2026-12-06 19:42:27 | accepted (peak 7.89 at 5.5 Hz) |
| omtp_sweep_table_P2-plus100_sweep_coarse_3-8Hz_1p2mm_rep2_20261206_194228.csv | P2 | plus100 | sweep_coarse_3-8Hz_1p2mm (table) | rep2 | 2026-12-06 19:42:28 | accepted (peak 7.89 at 5.5 Hz) |
| omtp_sweep_P2-plus100_sweep_fine_4p1-6p5Hz_1p2mm_rep1_20261206_194625.csv | P2 | plus100 | sweep_fine_4p1-6p5Hz_1p2mm | rep1 | 2026-12-06 19:46:25 | accepted (peak 7.11 at 5.6 Hz) |
| omtp_sweep_table_P2-plus100_sweep_fine_4p1-6p5Hz_1p2mm_rep1_20261206_194626.csv | P2 | plus100 | sweep_fine_4p1-6p5Hz_1p2mm (table) | rep1 | 2026-12-06 19:46:26 | accepted (peak 7.11 at 5.6 Hz) |
| omtp_sweep_P2-plus100_sweep_fine_4p1-6p5Hz_1p2mm_rep2_20261206_195159.csv | P2 | plus100 | sweep_fine_4p1-6p5Hz_1p2mm | rep2 | 2026-12-06 19:51:59 | accepted; NOTE mouse slip: x jumps about +15 mm at t = 102 s (start of the 5.6 Hz point, in its settling time) and stays offset; per-point fits unaffected |
| omtp_sweep_table_P2-plus100_sweep_fine_4p1-6p5Hz_1p2mm_rep2_20261206_195159.csv | P2 | plus100 | sweep_fine_4p1-6p5Hz_1p2mm (table) | rep2 | 2026-12-06 19:51:59 | accepted; NOTE mouse slip: x jumps about +15 mm at t = 102 s (start of the 5.6 Hz point, in its settling time) and stays offset; per-point fits unaffected |
| omtp_chirp_P2-plus100_ramp_slow_0p025Hzps_1p2mm_rep1_20261206_195646.csv | P2 | plus100 | ramp_slow_0p025Hzps_1p2mm | rep1 | 2026-12-06 19:56:46 | accepted (peak 6.71 at 5.66 Hz); NOTE mouse slip about -10 mm at t = 108 s; drop table outliers at 3.08 Hz and 9.03 Hz in analysis |
| omtp_ramp_table_P2-plus100_ramp_slow_0p025Hzps_1p2mm_rep1_20261206_195647.csv | P2 | plus100 | ramp_slow_0p025Hzps_1p2mm (table) | rep1 | 2026-12-06 19:56:47 | accepted (peak 6.71 at 5.66 Hz); NOTE mouse slip about -10 mm at t = 108 s; drop table outliers at 3.08 Hz and 9.03 Hz in analysis |
| omtp_chirp_P2-plus100_ramp_slow_0p025Hzps_1p2mm_rep2_20261206_200131.csv | P2 | plus100 | ramp_slow_0p025Hzps_1p2mm | rep2 | 2026-12-06 20:01:31 | accepted (peak 6.13 at 5.64 Hz; edge outliers at 3.08 and 9.05 Hz) |
| omtp_ramp_table_P2-plus100_ramp_slow_0p025Hzps_1p2mm_rep2_20261206_200131.csv | P2 | plus100 | ramp_slow_0p025Hzps_1p2mm (table) | rep2 | 2026-12-06 20:01:31 | accepted (peak 6.13 at 5.64 Hz; edge outliers at 3.08 and 9.05 Hz) |
| omtp_chirp_P2-plus100_ramp_fast_0p1Hzps_1p2mm_rep1_20261206_200317.csv | P2 | plus100 | ramp_fast_0p1Hzps_1p2mm | rep1 | 2026-12-06 20:03:17 | accepted (peak 4.97 at 5.75 Hz) |
| omtp_ramp_table_P2-plus100_ramp_fast_0p1Hzps_1p2mm_rep1_20261206_200317.csv | P2 | plus100 | ramp_fast_0p1Hzps_1p2mm (table) | rep1 | 2026-12-06 20:03:17 | accepted (peak 4.97 at 5.75 Hz) |
| omtp_chirp_P2-plus100_ramp_fast_0p1Hzps_1p2mm_rep2_20261206_200448.csv | P2 | plus100 | ramp_fast_0p1Hzps_1p2mm | rep2 | 2026-12-06 20:04:48 | accepted (peak 4.43 at 5.74 Hz) |
| omtp_ramp_table_P2-plus100_ramp_fast_0p1Hzps_1p2mm_rep2_20261206_200448.csv | P2 | plus100 | ramp_fast_0p1Hzps_1p2mm (table) | rep2 | 2026-12-06 20:04:48 | accepted (peak 4.43 at 5.74 Hz) |
| omtp_step_P2-plus100_bookend_end_rep1_20261206_200535.csv | P2 | plus100 | bookend_end | rep1 | 2026-12-06 20:05:35 | accepted (matches start bookend) |
| omtp_free_P2-plus100_free_rep1_20261206_201210.csv | P2 | plus100 | free | rep1 | 2026-12-06 20:12:10 | accepted (release 30.7 mm, 14 peaks, fd 5.59 Hz) |
| omtp_free_P2-plus100_free_rep2_20261206_201305.csv | P2 | plus100 | free | rep2 | 2026-12-06 20:13:05 | accepted (release 30.5 mm, 14 peaks, fd 5.58 Hz) |
| omtp_step_P3-damper_on_bookend_start_rep1_20261206_214027.csv | P3 | damper | on_bookend_start | rep1 | 2026-12-06 21:40:27 | accepted (fd 5.80 Hz; magnets add ~70 g if springs unchanged) |
| omtp_step_P3-damper_on_step_p30_rep1_20261206_214139.csv | P3 | damper | on_step_p30 | rep1 | 2026-12-06 21:41:39 | accepted |
| omtp_step_P3-damper_on_step_p30_rep2_20261206_214227.csv | P3 | damper | on_step_p30 | rep2 | 2026-12-06 21:42:27 | accepted |
| omtp_step_P3-damper_on_step_m30_rep1_20261206_214321.csv | P3 | damper | on_step_m30 | rep1 | 2026-12-06 21:43:21 | accepted |
| omtp_step_P3-damper_on_step_m30_rep2_20261206_214401.csv | P3 | damper | on_step_m30 | rep2 | 2026-12-06 21:44:01 | accepted |
| omtp_step_P3-damper_on_plus100_bookend_start_rep1_20261206_215232.csv | P3 | damper | on_plus100_bookend_start | rep1 | 2026-12-06 21:52:32 | accepted (fd 5.02 Hz) |
| omtp_step_P3-damper_on_plus100_step_m30_rep1_20261206_215808.csv | P3 | damper | on_plus100_step_m30 | rep1 | 2026-12-06 21:58:08 | accepted (after mouse check) |
| omtp_step_P3-damper_on_plus100_step_m30_rep2_20261206_215902.csv | P3 | damper | on_plus100_step_m30 | rep2 | 2026-12-06 21:59:02 | accepted |
| omtp_step_P3-damper_on_plus100_step_p30_rep1_20261206_215943.csv | P3 | damper | on_plus100_step_p30 | rep1 | 2026-12-06 21:59:43 | accepted (after mouse check) |
| omtp_step_P3-damper_on_plus100_step_p30_rep2_20261206_220111.csv | P3 | damper | on_plus100_step_p30 | rep2 | 2026-12-06 22:01:11 | accepted |
| omtp_sine_P3-damper_on_plus100_sine_3Hz_1p2mm_rep1_20261206_220245.csv | P3 | damper | on_plus100_sine_3Hz_1p2mm | rep1 | 2026-12-06 22:02:45 | accepted |
| omtp_sine_P3-damper_on_plus100_sine_3Hz_1p2mm_rep2_20261206_220424.csv | P3 | damper | on_plus100_sine_3Hz_1p2mm | rep2 | 2026-12-06 22:04:24 | accepted |
| omtp_sine_P3-damper_on_plus100_sine_3Hz_3mm_rep1_20261206_220511.csv | P3 | damper | on_plus100_sine_3Hz_3mm | rep1 | 2026-12-06 22:05:11 | accepted |
| omtp_sine_P3-damper_on_plus100_sine_8Hz_2p5mm_rep1_20261206_235335.csv | P3 | damper | on_plus100_sine_8Hz_2p5mm | rep1 | 2026-12-06 23:53:35 | accepted (redo; drift -0.03 mm over 9 s) |
| omtp_sine_P3-damper_on_plus100_sine_8Hz_2p5mm_rep2_20261206_235423.csv | P3 | damper | on_plus100_sine_8Hz_2p5mm | rep2 | 2026-12-06 23:54:23 | accepted (redo; drift +0.2 mm over 9 s) |
| omtp_sine_P3-damper_on_plus100_sine_3Hz_3mm_rep2_20261206_235540.csv | P3 | damper | on_plus100_sine_3Hz_3mm | rep2 | 2026-12-06 23:55:40 | accepted (redo, clean) |
| omtp_sweep_P3-damper_on_plus100_sweep_coarse_3-8Hz_1p2mm_rep1_20261206_235836.csv | P3 | damper | on_plus100_sweep_coarse_3-8Hz_1p2mm | rep1 | 2026-12-06 23:58:36 | accepted (peak 2.50 at 5.0 Hz); NOTE small mouse wobble at 125-130 s |
| omtp_sweep_table_P3-damper_on_plus100_sweep_coarse_3-8Hz_1p2mm_rep1_20261206_235836.csv | P3 | damper | on_plus100_sweep_coarse_3-8Hz_1p2mm (table) | rep1 | 2026-12-06 23:58:36 | accepted (peak 2.50 at 5.0 Hz); NOTE small mouse wobble at 125-130 s |
| omtp_sweep_P3-damper_on_plus100_sweep_coarse_3-8Hz_1p2mm_rep2_20261207_000134.csv | P3 | damper | on_plus100_sweep_coarse_3-8Hz_1p2mm | rep2 | 2026-12-07 00:01:34 | accepted (peak 2.50 at 5.0 Hz) |
| omtp_sweep_table_P3-damper_on_plus100_sweep_coarse_3-8Hz_1p2mm_rep2_20261207_000134.csv | P3 | damper | on_plus100_sweep_coarse_3-8Hz_1p2mm (table) | rep2 | 2026-12-07 00:01:34 | accepted (peak 2.50 at 5.0 Hz) |
| omtp_sweep_P3-damper_on_plus100_sweep_fine_3p8-6p2Hz_1p2mm_rep1_20261207_000519.csv | P3 | damper | on_plus100_sweep_fine_3p8-6p2Hz_1p2mm | rep1 | 2026-12-07 00:05:19 | accepted (peak 2.50 at 5.1 Hz) |
| omtp_sweep_table_P3-damper_on_plus100_sweep_fine_3p8-6p2Hz_1p2mm_rep1_20261207_000519.csv | P3 | damper | on_plus100_sweep_fine_3p8-6p2Hz_1p2mm (table) | rep1 | 2026-12-07 00:05:19 | accepted (peak 2.50 at 5.1 Hz) |
| omtp_sweep_P3-damper_on_plus100_sweep_fine_3p8-6p2Hz_1p2mm_rep2_20261207_000916.csv | P3 | damper | on_plus100_sweep_fine_3p8-6p2Hz_1p2mm | rep2 | 2026-12-07 00:09:16 | accepted (peak 2.77 at 5.1 Hz); NOTE gradual centre drift to -5 mm |
| omtp_sweep_table_P3-damper_on_plus100_sweep_fine_3p8-6p2Hz_1p2mm_rep2_20261207_000917.csv | P3 | damper | on_plus100_sweep_fine_3p8-6p2Hz_1p2mm (table) | rep2 | 2026-12-07 00:09:17 | accepted (peak 2.77 at 5.1 Hz); NOTE gradual centre drift to -5 mm |
| omtp_chirp_P3-damper_on_plus100_ramp_slow_0p025Hzps_3-10Hz_1p5mm_rep1_20261207_001449.csv | P3 | damper | on_plus100_ramp_slow_0p025Hzps_3-10Hz_1p5mm | rep1 | 2026-12-07 00:14:49 | accepted (peak 6.62 at 5.22 Hz); outliers at 5.05 Hz and end point; mouse wobble 230-260 s |
| omtp_ramp_table_P3-damper_on_plus100_ramp_slow_0p025Hzps_3-10Hz_1p5mm_rep1_20261207_001449.csv | P3 | damper | on_plus100_ramp_slow_0p025Hzps_3-10Hz_1p5mm (table) | rep1 | 2026-12-07 00:14:49 | accepted (peak 6.62 at 5.22 Hz); outliers at 5.05 Hz and end point; mouse wobble 230-260 s |
| omtp_chirp_P3-damper_on_plus100_ramp_slow_0p025Hzps_3-8Hz_1p5mm_rep2_20261207_002020.csv | P3 | damper | on_plus100_ramp_slow_0p025Hzps_3-8Hz_1p5mm | rep2 | 2026-12-07 00:20:20 | accepted (peak 7.07 at 5.22 Hz) |
| omtp_ramp_table_P3-damper_on_plus100_ramp_slow_0p025Hzps_3-8Hz_1p5mm_rep2_20261207_002021.csv | P3 | damper | on_plus100_ramp_slow_0p025Hzps_3-8Hz_1p5mm (table) | rep2 | 2026-12-07 00:20:21 | accepted (peak 7.07 at 5.22 Hz) |
| omtp_chirp_P3-damper_on_plus100_ramp_fast_0p1Hzps_3-8Hz_1p5mm_rep1_20261207_002202.csv | P3 | damper | on_plus100_ramp_fast_0p1Hzps_3-8Hz_1p5mm | rep1 | 2026-12-07 00:22:02 | accepted (peak 5.06 at 5.29 Hz) |
| omtp_ramp_table_P3-damper_on_plus100_ramp_fast_0p1Hzps_3-8Hz_1p5mm_rep1_20261207_002202.csv | P3 | damper | on_plus100_ramp_fast_0p1Hzps_3-8Hz_1p5mm (table) | rep1 | 2026-12-07 00:22:02 | accepted (peak 5.06 at 5.29 Hz) |
| omtp_chirp_P3-damper_on_plus100_ramp_fast_0p1Hzps_3-8Hz_1p5mm_rep2_20261207_002337.csv | P3 | damper | on_plus100_ramp_fast_0p1Hzps_3-8Hz_1p5mm | rep2 | 2026-12-07 00:23:37 | accepted (peak 4.96 at 5.32 Hz) |
| omtp_ramp_table_P3-damper_on_plus100_ramp_fast_0p1Hzps_3-8Hz_1p5mm_rep2_20261207_002338.csv | P3 | damper | on_plus100_ramp_fast_0p1Hzps_3-8Hz_1p5mm (table) | rep2 | 2026-12-07 00:23:38 | accepted (peak 4.96 at 5.32 Hz) |
| omtp_step_P3-damper_on_plus100_bookend_end_rep1_20261207_002450.csv | P3 | damper | on_plus100_bookend_end | rep1 | 2026-12-07 00:24:50 | accepted (higher friction than start: mouse re-set during P3) |
| omtp_sweep_P3-damper_on_plus100_sweep_fine_3p8-6p2Hz_1p5mm_rep1_20261207_002907.csv | P3 | damper | on_plus100_sweep_fine_3p8-6p2Hz_1p5mm | rep1 | 2026-12-07 00:29:07 | accepted (peak 6.80 at 5.1 Hz); NOTE mouse slip +15 mm at t = 98 s (settling of the 5.2 Hz point) |
| omtp_sweep_table_P3-damper_on_plus100_sweep_fine_3p8-6p2Hz_1p5mm_rep1_20261207_002908.csv | P3 | damper | on_plus100_sweep_fine_3p8-6p2Hz_1p5mm (table) | rep1 | 2026-12-07 00:29:08 | accepted (peak 6.80 at 5.1 Hz); NOTE mouse slip +15 mm at t = 98 s (settling of the 5.2 Hz point) |
| omtp_free_P3-damper_on_plus100_free_30mm_rep1_20261207_003545.csv | P3 | damper | on_plus100_free_30mm | rep1 | 2026-12-07 00:35:45 | accepted; release 32.2 mm, 13 peaks, rests at +0.6 mm |
| omtp_free_P3-damper_on_plus100_free_30mm_rep2_20261207_003608.csv | P3 | damper | on_plus100_free_30mm | rep2 | 2026-12-07 00:36:08 | accepted; release 30.7 mm, 13 peaks, rests at 0.0 mm |
