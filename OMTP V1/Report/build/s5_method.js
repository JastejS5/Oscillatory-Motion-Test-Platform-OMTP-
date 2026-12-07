const C = require('./common');
const { R, fx, pm, F, T, E, P, PL, H1, H2, H3, bullet, newList, FIG, TAB } = C;

module.exports = () => {
  const b = [];
  const cnt = R.counts;
  const nc = c => Object.values(cnt[c]).reduce((a, x) => a + x, 0);
  b.push(H1('5. Experimental method'));
  b.push(H2('5.1 Configurations'));
  b.push(P('The paper data were recorded on 2026-12-06 and 07 in three sessions, P1 to P3, each with the hardware held fixed (' + T('configs') + '). The plan was nominal cart, cart + 100 g, and cart + magnets. During P3 the cart with magnets alone barely tracked the mouse (a 3 Hz, 1.1 mm sine gave X/X_{in} of only 0.07–0.13), so the operator added the 100 g back. P3 is therefore compared with P2, which has the same ballast without magnets. The magnets-only runs recorded before the change (one bookend and four ±30 mm steps) are kept as a fourth, partial configuration, which turns out to be useful for mass scaling.'));
  b.push(...TAB('configs', 'Test configurations of the paper data (files in `data/runs/`, tag `config`).', [
    ['Session', 'Configuration (tag)', 'Hardware', 'Files'],
    ['P1', 'Nominal (`nominal`)', 'Cart only, no magnets', String(nc('nominal'))],
    ['P2', '+100 g (`plus100`)', 'Cart + 100 g ballast', String(nc('plus100'))],
    ['P3', '+100 g + magnets (`damper_on_plus100`)', 'Cart + 100 g + one N52 magnet per side (1 + 1)', String(nc('damper_on_plus100'))],
    ['P3 (partial)', 'Magnets only (`damper_on`)', 'Cart + one magnet per side, no ballast; steps only', String(nc('damper_on'))],
  ], [1300, 3100, 3700, 1260], { size: 18 }));
  b.push(H2('5.2 Test sequence'));
  b.push(P('Each session ran the same sequence twice (repetitions rep1 and rep2), in the order step → sine → stepped sweep → frequency ramp → free response, as plain-text plans executed by `omtp_cli.py` (Section 4.3). ' + T('tests') + ' lists the tests. The wall amplitude near resonance was limited to about 1.1–1.5 mm: with magnification near 7, larger amplitudes would drive the cart beyond the safe travel. Before each session the rig was homed with `home relax=5`, which sets the spring preload identically every time. A *bookend* step (0 → 20 mm) at the start and end of each session checks for drift in the rig during the session.'));
  b.push(...TAB('tests', 'Test sequence of each repetition (values as finally run; changes from the plan are in ' + T('deviations') + ').', [
    ['Test', 'Parameters', 'Purpose'],
    ['Bookend step', '0 → 20 mm, 1000 mm/s, 10 000 mm/s², 7 s record', 'Drift check; decay, G, f_{d}'],
    ['Steps', '0 → +30 mm ×2 and 0 → −30 mm ×2, same speed and acceleration', 'Decay (f_{d}, ζ, F_{c}), G, PO; direction symmetry'],
    ['Sines', '3 Hz at 1.1–1.2 mm and 3 mm; 8 Hz at 2.5 mm; 10 s each after 30 s settling', 'Amplitude dependence of gain and phase'],
    ['Coarse stepped sweep', '3–8 Hz, 21 points, 1.2 mm, settling criterion per point', 'FRF magnitude and phase'],
    ['Fine stepped sweep', '25 points at 0.1 Hz around resonance, 1.2 mm (P3 also 1.5 mm)', 'Resonance detail, −90° crossing'],
    ['Slow ramp', '3 → 8 or 10 Hz at 0.025 Hz/s, 1.2–1.5 mm', 'Continuous FRF'],
    ['Fast ramp', '3 → 8 or 10 Hz at 0.1 Hz/s', 'Effect of sweep rate'],
    ['Free response', 'Hand pull of 20–30 mm toward +x, release, 120 s timeout', 'Disengaged decay (wall fixed)'],
  ], [1900, 4300, 3160], { size: 18 }));
  b.push(H2('5.3 Deviations from the plan'));
  b.push(P('Several plan values had to change on the rig; each change was decided by the operator at the time and logged with its reason in the session\'s `STATUS.md` (' + T('deviations') + '). The plan files themselves were never edited.'));
  b.push(...TAB('deviations', 'Changes from the test plan made during the sessions.', [
    ['Change', 'Reason', 'Effect on the analysis'],
    ['Sweep amplitude 1.1 → 1.2 mm; P1/P3 ramps 1.5 mm', 'At 1.1 mm the cart stuck (static friction) at many points', 'Amplitudes differ between some tests; comparisons are made at matched amplitude'],
    ['Fine-sweep ranges re-centred (P1 5.0–7.4, P2 4.1–6.5, P3 3.8–6.2 Hz)', 'Resonances were higher than the plan assumed (Section 6.2)', 'None; denser points around each resonance'],
    ['P3 became magnets + 100 g', 'Magnets-only cart barely tracked the mouse', 'P3 compared with P2; magnets-only steps kept as a partial configuration'],
    ['Magnets 1 + 1 only', 'One of the four magnets broke', 'High-damping (2 + 2) case not tested'],
    ['Extra P3 fine sweep at 1.5 mm', 'Friction hid the resonance at 1.2 mm', 'Direct test of amplitude dependence (Section 6.6)'],
    ['Mouse height re-adjusted between most runs', 'Vibration moved the mouse; some tests needed more or less contact', 'Friction varies from run to run (Section 7.2)'],
    ['P2 steps recorded with the mouse in hard contact', 'Mouse lowered only after the step block', 'P2 −30 mm steps rejected by the residual criterion'],
    ['Free responses recorded by hand in the UI; three in P1', 'The free action timed out; P1 releases were hard to make clean', 'Release position read from the data, not assumed'],
  ], [3200, 3100, 3060], { size: 17 }));
  b.push(P('In total 127 files were recorded; 27 were rejected at the time (mouse slips, a stuck cart, a wrong configuration, aborted runs, duplicates from the UI) and are kept in the hand-off folder\'s `discarded/`. The remaining ' + R.n_runs + ' files (runs plus sweep and ramp tables) are in `data/runs/` and are listed in Appendix A.'));

  b.push(H2('5.4 Data processing and cleaning'));
  b.push(P('The raw files were never edited. All cleaning is done in the analysis, and its scripts and output tables are in `OMTP V1/Report/analysis/`.'));
  b.push(bullet('**Sample-and-hold removal.** The telemetry is sampled at 1 kHz, but the mouse reports only when it moves, at the PC\'s polling interval (median ' + fx(R.report_interval_ms.median, 1) + ' ms, 10th–90th percentile ' + fx(R.report_interval_ms.p10, 0) + '–' + fx(R.report_interval_ms.p90, 0) + ' ms; ' + F('sensor') + '). The 1 kHz record is therefore a staircase. For the decay analysis, only the samples where a new report changed x are kept, the signal is interpolated linearly between them, and a fourth-order Butterworth low-pass filter at 25 Hz is applied forwards and backwards (zero phase). The cut-off is more than three times the highest natural frequency, so the filter does not change the extrema timing used for f_{d}.'));
  b.push(bullet('**Segmentation.** For steps, the decay starts at the end of the wall move; for free responses, at the moment the cart leaves the operator\'s hand (the held position is read from the data, not assumed).'));
  b.push(bullet('**Outlier and slip rejection.** A decay is accepted for identification if the RMS residual of the half-cycle regression ' + E('regress') + ' is below 4 % of its first amplitude. This rejected three of the 30 decays: the P2 free response rep1 (a mouse slip of several millimetres) and both P2 −30 mm steps (mouse in hard contact). Including them would change k by 0.7 % (to 397 N/m).'));
  b.push(bullet('**Drift.** Long sweeps and ramps contain slow drift and occasional slips, caused by the mouse\'s direction-dependent bias. The CLI\'s sine fit includes a linear drift term, so per-point gain and phase are unaffected when a slip falls in a settling interval. Time-domain comparisons of long records are reported only alongside frequency-domain metrics for this reason (Section 6.8).'));
  b.push(bullet('**Ramp-table edges.** The first and last two analysis windows of every ramp table are dropped; they contain known edge artefacts of the windowed estimator.'));
  b.push(bullet('**Delay correction.** The run files give phases with the firmware\'s 3 ms PC-mouse delay removed. The residual delay is identified as a parameter in Section 6.5 rather than removed by assumption.'));
  b.push(bullet('**Not used.** The k_{eff}, c and F_{c} values printed by the CLI and UI during the sessions assume a mass of 4.5 kg left in the UI settings, and the CLI\'s percent-overshoot sign is wrong for −30 mm steps; all values in this report are recomputed from the raw x(t).'));
  b.push(...FIG('sensor', 'fig/fig_sensor.png', '(a) A quarter-second of a 3 Hz, 3 mm sine on the nominal cart: the raw 1 kHz record is a staircase of mouse reports; the cleaned signal interpolates between report instants and is low-pass filtered at 25 Hz. (b) Interval between successive position reports over all 18 sine runs: the PC polled the mouse at about 125 Hz, not the 1000 Hz the mouse supports.'));
  return b;
};
