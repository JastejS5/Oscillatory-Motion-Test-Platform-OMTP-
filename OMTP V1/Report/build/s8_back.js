const C = require('./common');
const fs = require('fs');
const { R, fx, pm, F, T, E, P, PL, H1, H2, H3, bullet, FIG, TAB, d } = C;
const { Paragraph, TextRun, AlignmentType } = d;
const p = R.par;

module.exports = () => {
  const b = [];
  b.push(H1('References'));
  const refs = [
    'M. F. Golnaraghi and B. C. Kuo, *Automatic Control Systems*, 10th ed. New York: McGraw-Hill, 2017.',
    'F. Golnaraghi, "OSCAR Digital Twin: From physical modelling to experimental system identification," MSE 281 student project handout, School of Mechatronic Systems Engineering, Simon Fraser University, Fall 2026.',
    'F. Golnaraghi, "OSCAR Analog Twin: Design and construction of an analog computer for a mechatronic system," MSE 281 alternative project brief, Simon Fraser University, Fall 2026.',
    'F. Golnaraghi, "OSCAR V2: From Coulomb friction to an equivalent viscous model," MSE 281 lecture notes for Lab 1, Simon Fraser University, 2026.',
    'F. Golnaraghi, "Friction," MSE 281 Week 3 supplemental lecture, Simon Fraser University, 2026.',
    'R. C. Kluever, *Dynamic Systems: Modeling, Simulation, and Control*, ch. 9, "Frequency-response analysis." Hoboken, NJ: Wiley (course excerpt, MSE 281 Week 8).',
    'MSE 281, "Numerical simulation of the simple harmonic oscillator," Lectures 20–22, Simon Fraser University, 2026.',
    'MSE 281, "Step response of a mass–spring–damper system," Week 5 notes, Simon Fraser University, 2026.',
    'MSE 281, "Lab 2: OSCAR," laboratory handout (2026 revision), Simon Fraser University.',
    'J. P. Den Hartog, *Mechanical Vibrations*, 4th ed. New York: McGraw-Hill, 1956 (Dover reprint, 1985), sections on Coulomb damping.',
    'OMTP team, "Oscillatory Motion Test Platform: concept overview," Rev. 3 and Rev. 4, and "OMTP software requirements," Rev. 1.1, repository `OMTP V1/`, 2026.',
    'gin66, "FastAccelStepper," Arduino library for hardware-generated stepper pulses on ESP32, v2.0.1.',
  ];
  refs.forEach((s, i) => b.push(new Paragraph({ children: [new TextRun({ text: `[${i + 1}]\t` }), ...C.runs(s)], tabStops: [{ type: 'left', position: 560 }], indent: { left: 560, hanging: 560 }, spacing: { after: 100, line: 264 } })));

  b.push(H1('Appendix A. Run index'));
  b.push(P('All files in `OMTP V1/Firmware and code/OMTP Code/data/runs/` used in this report. Run files (`omtp_<kind>_…`) hold the 1 kHz record; sweep and ramp tables (`…_table_…`) hold the per-frequency results of the run with the same time stamp. The column "Used" marks the decays accepted for identification (✓) or rejected by the residual criterion (✗); "—" means the file was used in the frequency-domain or replay analyses only. The full log of every attempt, including the 27 discarded files, is in the hand-off folder `data/handoff/2026-12-06_paper_tests/RUNLOG.md`.'));
  const ring = {}; R.ringing.forEach(rr => { ring[rr.config + '|' + rr.test + '|' + rr.rep] = rr; });
  const files = fs.readFileSync(__dirname + '/runlist.txt', 'utf8').trim().split('\n').filter(f => f.endsWith('.csv'));
  const rows = [['#', 'File (in data/runs/)', 'Used']];
  files.forEach((f, i) => {
    const m = f.match(/omtp_(step|free)_P\d-([a-z0-9_]+?)_(.+)_(rep\d)_\d{8}_\d{6}\.csv/);
    let used = '—';
    if (m) { for (const c of ['damper_on_plus100', 'damper_on', 'plus100', 'nominal']) { if (m[2] === c || f.includes('-' + c + '_')) {
      const test = f.split('-' + c + '_')[1].replace(/_(rep\d)_\d{8}_\d{6}\.csv/, ''); const rr = ring[c + '|' + test + '|' + m[4]]; if (rr) used = rr.ok ? '✓' : '✗'; break; } } }
    rows.push([String(i + 1), f, used]);
  });
  b.push(...TAB('runindex', 'Files of the paper data set.', rows, [500, 8160, 700], { size: 14, left: true }));

  b.push(H1('Appendix B. Identified parameter set'));
  b.push(P('The parameter set `omtp_paper_20261207.json` (in `OMTP Code/host/params/` and `OMTP V1/Report/analysis/`) used for the replays of Section 6.9. "Bench" values are the pre-test (M0) values.'));
  b.push(...TAB('paramset', 'Parameter set omtp_paper_20261207.', [
    ['Parameter', 'Value', 'σ', 'Source / method', 'Bench (M0)'],
    ['m_{cart} (effective moving mass)', fx(p.m0_kg, 4) + ' kg', fx(p.m0_sd, 4), 'Mass scaling, ' + p.n_mass + ' decays', '0.228 (parts estimate)'],
    ['k_{1}', fx(p.k1_N_m, 1) + ' N/m', '≈ 7', 'k (mass scaling) × G (steps)', '143.5'],
    ['k_{2}', fx(p.k2_N_m, 1) + ' N/m', '≈ 7', 'k (mass scaling) × (1 − G)', '132.3'],
    ['c (no magnets)', '0.17 N·s/m', '0.05', 'Describing-function fit of the +100 g sweeps', '0.106'],
    ['F_{c}', '0.14 N', '0.02', 'Sweep fits (0.137–0.145); decays 0.11–0.26', '0.101'],
    ['F_{s}/F_{c}', '1.0', '—', 'Assumed', '1.0'],
    ['Damper 1 + 1: c', '+0.42 N·s/m', '—', 'Sweep fit, P3 − P2 (decays suggest ≈ +0.06)', '0.9 (assumed)'],
    ['Damper 1 + 1: mass', fx(p.m_mag_kg * 1000, 1) + ' g', fx(p.m_mag_sd * 1000, 1), 'Mass scaling', '38 (assumed)'],
    ['Sensor delay (PC mouse)', '8.5 ms', '—', '3 ms firmware + 4.6–6.2 ms fitted residual', '3 ms (run configuration)'],
    ['Sensor polling interval', '8 ms', '—', 'Report-interval histogram', '1 ms'],
    ['Configurations', 'nominal; plus100; damper_on; damper_on_plus100', '', 'Tags of the run files', ''],
  ], [2300, 1500, 600, 3160, 1800], { size: 17 }));
  b.push(P(`Derived values: f_{n} = ${fx(R.cfg.nominal.fn_model, 3)} Hz (nominal), ${fx(R.cfg.plus100.fn_model, 3)} Hz (+100 g), ${fx(R.cfg.damper_on.fn_model, 3)} Hz (magnets), ${fx(R.cfg.damper_on_plus100.fn_model, 3)} Hz (+100 g + magnets); G = ${fx(p.G, 3)}; dead band F_{c}/k = ${fx(0.14 / p.k_N_m * 1000, 2)} mm; Coulomb threshold of ${E('resonance')}, X_{in}* = ${fx(R.thr_mm, 2)} mm.`));

  b.push(H1('Appendix C. Repository map'));
  const tree = [
    'Oscillatory-Motion-Test-Platform-OMTP-/',
    '├── README.md, LICENSE              (hardware CERN-OHL-P v2, software MIT, docs CC BY 4.0)',
    '├── docs/                           renders used by the README',
    '└── OMTP V1/',
    '    ├── CAD/                        SolidWorks: 00_Reference, 10_Frame, 20_Drive, 40_Cart, 50_Sensor,',
    '    │                               60_Damper, 70_Electronics, 90_Exports (STL/STEP/DXF), 100_Main_Assembly',
    '    ├── Concept, Parts, and Bill of Materials/   concept Rev. 3 (old) and Rev. 4 (present), OMTP_BOM.pdf',
    '    ├── Electrical/                 WiringDiagram_V2 (superseded; V3 is in OMTP Code/docs/reference/)',
    '    ├── Report/                     THIS REPORT: OMTP_Final_Report.docx, figures/, analysis/, build/',
    '    └── Firmware and code/',
    '        ├── OMTP_Software_Requirements updated.pdf/.docx',
    '        └── OMTP Code/',
    '            ├── OMTP Digital Twin/',
    '            │   ├── OMTP_Digital_Twin.html   ← WEB DIGITAL TWIN (double-click to open)',
    '            │   ├── README.md, src/ (model/, ui/, data/), build/, tests/',
    '            ├── firmware/OMTP_Firmware/      ESP32-S3 sketch (config.h = all rig constants)',
    '            ├── host/                        Python UI (run_omtp.py), omtp_cli.py, omtp_twin.py,',
    '            │   ├── omtp/                    protocol, simulator, analysis, ui, twin/ (Python digital twin)',
    '            │   └── params/                  parameter sets incl. omtp_paper_20261207.json',
    '            ├── data/runs/                   paper data (this report) + INDEX.md',
    '            ├── data/reference/              commissioning runs (2026-12-05/06)',
    '            ├── docs/                        PROTOCOL, SCRIPTING, TWIN, USER_GUIDE, REQUIREMENTS_TRACE, reference/',
    '            └── PROJECT_LOG.md               design decisions and session history',
  ];
  tree.forEach(l => b.push(new Paragraph({ children: [new TextRun({ text: l, font: 'Consolas', size: 15 })], spacing: { after: 0, line: 240 } })));

  b.push(H1('Appendix D. Reproducing the analysis'));
  b.push(P('The analysis in Sections 5.4 and 6 was run in Python (numpy, scipy, pandas, matplotlib) on copies of the files in `data/runs/`; the raw files were not modified. Its outputs are in `OMTP V1/Report/analysis/`:'));
  b.push(bullet('`ringing_table.csv`: every decay (f_{d}, ζ, F_{c}, G, envelope R², acceptance) and `ringing_summary_by_config.csv`.'));
  b.push(bullet('`params_identified.json`: mass-scaling and static-gain results; `omtp_paper_20261207.json`: the twin parameter set.'));
  b.push(bullet('`frf_fits.json`, `frf_minus90.csv`, `frf_pointwise.csv`: sweep fits, −90° crossings and pointwise estimates.'));
  b.push(bullet('`step_metrics.csv`, `twin_replay_ablation.csv`, `twin_ladder_medians.csv`, `free_sim.json`: step metrics, every replay metric of the model ladder, and the free-response simulations.'));
  b.push(bullet('`results.json`: every number quoted in this report, read directly by the script that builds the Word file (`OMTP V1/Report/build/`).'));
  b.push(P('The twin replays can be repeated with the team\'s own tools: `py -3.14 host/omtp_twin.py replay <runs> --params omtp_paper_20261207 --levels M0,M1,M2,M3` from the `OMTP Code` folder.'));
  return b;
};
