/* =============================================================================
 * ui/tabs/tab5_rigdata.js - rig data and validation (brief §5, §9, Appendix A).
 * Embedded runs and CSV import (W-D1, W-D2); overlay, residual and metrics per model
 * level (W-D3); the model ladder with the Python twin's precomputed values (W-D4);
 * the validation table (W-D5); cross-validation (W-D6); mass scaling (W-D7); the
 * parameter-estimation table (W-D8).
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.ui = OMTP.ui || {};
  var defs = OMTP.ui.tabDefs = OMTP.ui.tabDefs || [];
  var M = OMTP.model, W = OMTP.ui.w, el = W.el;
  function sc(a, f) { var o = new Float64Array(a.length); for (var i = 0; i < a.length; i++) o[i] = a[i] * f; return o; }
  var LEVELS = [['M0', 'M0 bench values'], ['M1', 'M1 identified linear'], ['M2', 'M2 + Coulomb friction'], ['M3', 'M3 + sensor model (delay, quantisation)']];

  var T = { key: 'rigdata', label: '5 Rig data & validation', title: 'Rig runs, overlay, model ladder, validation table' };
  var st = { level: 'M2', fit: null, pred: null, mass: { m100: '', m0: '', p100: '' }, massSim: false };
  var listEl, Po, Pr, metEl, Pl, valEl, cvEl, Pcv, Pms, msEl, estEl, cache = {};

  T.build = function (pane, app) {
    pane.appendChild(el('div', { class: 'card intro', html:
      '<h2>5 · Rig data and validation</h2><p>The team\'s own rig runs are embedded (with their provenance). <b>Select a run</b>: its recorded x<sub>cmd</sub> is replayed through the model, ' +
      'the plots overlay model and measurement, and the ghost cart in the animation replays the measured position. Use one set of observations to adjust the model and evaluate it against another (cross-validation below).</p>' }));
    var c1 = el('div', { class: 'card', id: 't5-runs' }); pane.appendChild(c1);
    var bar = el('div', { class: 'cardbar' }, [el('h3', { text: 'Rig runs' })]);
    var imp = el('input', { type: 'file', accept: '.csv,text/csv', id: 'import-csv', style: 'display:none' });
    imp.addEventListener('change', function () { importCSV(app, imp.files[0]); imp.value = ''; });
    bar.appendChild(imp);
    bar.appendChild(el('button', { class: 'btn small', id: 'btn-import', text: 'Import CSV…', title: 'An OMTP run export, or a simple t_s, xcmd_mm, x_mm CSV (read locally with FileReader)', onclick: function () { imp.click(); } }));
    c1.appendChild(bar);
    listEl = el('div', { class: 'scrollx' }); c1.appendChild(listEl);

    var c2 = el('div', { class: 'card', id: 't5-overlay' }); pane.appendChild(c2);
    var bar2 = el('div', { class: 'cardbar' }, [el('h3', { text: 'Overlay and residual' })]);
    W.selectRow(bar2, { label: 'Model level', options: LEVELS, get: function () { return st.level; }, set: function (v) { st.level = v; T.update(app); } });
    c2.appendChild(bar2);
    Po = new OMTP.ui.Plot(c2, { title: 'Measured vs model', xlabel: 't [s]', ylabel: 'x [mm]', xname: 't', xunit: 's', yunit: 'mm', height: 250 });
    Pr = new OMTP.ui.Plot(c2, { title: 'Residual (model − measured)', xlabel: 't [s]', ylabel: 'residual [mm]', xname: 't', xunit: 's', yunit: 'mm', height: 150 });
    app.timePlots.push(Po, Pr);
    metEl = el('div', {}); c2.appendChild(metEl);
    Pl = new OMTP.ui.Plot(c2, { title: 'Model ladder: R² per level (Python twin filled, this page hollow)', xlabel: 'model level', ylabel: 'R²', xname: 'level', height: 190, yzero: true,
      xrange: [-0.6, 3.6], xticks: [0, 1, 2, 3], xfmt: function (v) { return Math.abs(v - Math.round(v)) < 1e-6 && v >= 0 && v <= 3 ? 'M' + Math.round(v) : ''; } });

    var c3 = el('div', { class: 'card', id: 't5-validation' }); pane.appendChild(c3);
    c3.appendChild(el('h3', { text: 'Validation table (brief §9)' }));
    valEl = el('div', {}); c3.appendChild(valEl);

    var c4 = el('div', { class: 'card', id: 't5-crossval' }); pane.appendChild(c4);
    var bar4 = el('div', { class: 'cardbar' }, [el('h3', { text: 'Cross-validation: identify from one run, predict another' })]);
    var stepOpts = function () { return app.allRuns().filter(function (r) { return r.kind === 'step'; }).map(function (r) { return [r.id, app.runLabel(r)]; }); };
    W.selectRow(bar4, { label: 'Identify from', options: stepOpts, get: function () { return st.fit; }, set: function (v) { st.fit = v; T.update(app); } });
    W.selectRow(bar4, { label: 'Predict', options: function () { return app.allRuns().map(function (r) { return [r.id, app.runLabel(r)]; }); }, get: function () { return st.pred; }, set: function (v) { st.pred = v; T.update(app); } });
    c4.appendChild(bar4);
    Pcv = new OMTP.ui.Plot(c4, { title: 'Prediction of the second run with parameters identified from the first', xlabel: 't [s]', ylabel: 'x [mm]', xname: 't', xunit: 's', yunit: 'mm', height: 220 });
    cvEl = el('div', {}); c4.appendChild(cvEl);

    var c5 = el('div', { class: 'card', id: 't5-mass' }); pane.appendChild(c5);
    c5.appendChild(el('h3', { text: 'Mass scaling: k and the moving mass without a scale' }));
    var g = el('div', { class: 'grid2' }); c5.appendChild(g);
    var l = el('div'), r = el('div'); g.appendChild(l); g.appendChild(r);
    l.appendChild(el('p', { class: 'dim', html: 'Measure f<sub>n</sub> (free decay or step tail) at three added masses. 1/ω<sub>n</sub>² = (m<sub>eff</sub> + Δm)/k: the slope against Δm is 1/k and the intercept × k is the moving mass m<sub>eff</sub>.' }));
    [['m100', '−100 g'], ['m0', '0 g'], ['p100', '+100 g']].forEach(function (q) {
      var inp = el('input', { type: 'number', step: 'any', class: 'num', id: 'ms-' + q[0], placeholder: 'f_n [Hz]' });
      inp.addEventListener('change', function () { st.mass[q[0]] = inp.value; st.massSim = false; T.update(app); });
      l.appendChild(el('div', { class: 'prow inline' }, [el('label', { class: 'plabel', text: 'f_n at ' + q[1] }), inp, el('span', { class: 'unit', text: 'Hz' })]));
    });
    l.appendChild(el('div', { class: 'btnrow' }, [el('button', { class: 'btn small', text: 'Fill with model values (simulated)', onclick: function () {
      var d0 = M.params.derived(app.S.p);
      [['m100', -0.1], ['m0', 0], ['p100', 0.1]].forEach(function (q) { var m = d0.m + q[1]; st.mass[q[0]] = (Math.sqrt(d0.k / m) / (2 * Math.PI)).toFixed(4); document.getElementById('ms-' + q[0]).value = st.mass[q[0]]; });
      st.massSim = true; T.update(app);
    } }), el('button', { class: 'btn small ghost', text: 'Clear', onclick: function () { st.mass = { m100: '', m0: '', p100: '' }; ['m100', 'm0', 'p100'].forEach(function (k) { document.getElementById('ms-' + k).value = ''; }); T.update(app); } })]));
    msEl = el('div', {}); l.appendChild(msEl);
    Pms = new OMTP.ui.Plot(r, { title: '1/ωn² against added mass', xlabel: 'added mass Δm [kg]', ylabel: '1/ωn² [s²]', xname: 'Δm', xunit: 'kg', yunit: 's²', height: 220 });

    var c6 = el('div', { class: 'card', id: 't5-estimation' }); pane.appendChild(c6);
    c6.appendChild(el('h3', { text: 'Parameter estimation by method (brief Appendix A)' }));
    estEl = el('div', {}); c6.appendChild(estEl);
    app.validationCSV = function () { return T.validationCSV(app); };
  };

  /* ---------------------------------------------------------------- import (W-D2) */
  function importCSV(app, file) {
    if (!file) return;
    var rd = new FileReader();
    rd.onload = function () {
      try {
        var run = parseRunCSV(String(rd.result), file.name);
        app.imported.push(run);
        app.S.subsystem = 'cart'; app.S.engaged = true; if (/^dc/.test(app.S.actuator)) app.S.actuator = 'stepper';
        app.S.input.type = 'replay'; app.S.input.runId = run.id;
        app.notes.unshift({ kind: 'ok', html: 'Imported <b>' + OMTP.ui.plots.esc(file.name) + '</b>: ' + run.t.length + ' samples, kind ' + run.kind + ', CPI ' + run.cpi + ', delay ' + (run.phase_delay_s * 1e3).toFixed(1) + ' ms (units t [s], x [mm]).' });
        app.changed();
      } catch (e) {
        app.notes.unshift({ kind: 'warn', html: 'Could not import ' + OMTP.ui.plots.esc(file.name) + ': ' + OMTP.ui.plots.esc(e.message) }); app.renderNotes();
      }
    };
    rd.readAsText(file);
  }

  function parseRunCSV(text, name) {
    var lines = text.split(/\r?\n/), meta = { kind: '', tags: {}, params: {}, cfg: {}, created: '' }, head = null, rows = [];
    lines.forEach(function (ln) {
      if (!ln.trim()) return;
      if (ln[0] === '#') {
        var b = ln.slice(1).trim(), k = b.indexOf('=');
        if (k < 0) return;
        var key = b.slice(0, k), v = b.slice(k + 1);
        if (key === 'kind') meta.kind = v; else if (key === 'created') meta.created = v;
        else if (key.indexOf('tag.') === 0) meta.tags[key.slice(4)] = v;
        else if (key.indexOf('param.') === 0) meta.params[key.slice(6)] = v;
        else if (key.indexOf('cfg.') === 0) meta.cfg[key.slice(4)] = v;
        return;
      }
      var cells = ln.split(',');
      if (!head) { head = cells.map(function (c) { return c.trim(); }); return; }
      rows.push(cells);
    });
    if (!head) throw new Error('no header row');
    var it = head.indexOf('t_s'), ic = head.indexOf('xcmd_mm'), ix = head.indexOf('x_mm');
    if (it < 0 || ix < 0) throw new Error('need columns t_s and x_mm (and xcmd_mm)');
    var n = rows.length, t = new Float64Array(n), xc = new Float64Array(n), x = new Float64Array(n), t0 = parseFloat(rows[0][it]);
    for (var i = 0; i < n; i++) { t[i] = parseFloat(rows[i][it]) - t0; xc[i] = ic >= 0 ? parseFloat(rows[i][ic]) : 0; x[i] = parseFloat(rows[i][ix]); }
    if (n < 10) throw new Error('fewer than 10 samples');
    var mode = meta.params.sensor_mode || 'esp', cpi = parseFloat(meta.cfg.MOUSE_CPI) || 800;
    var delay = mode === 'pc' ? parseFloat(meta.cfg.PC_MOUSE_PHASE_DELAY_S || '0.003') : parseFloat(meta.cfg.PHASE_DELAY_S || '0.0015');
    var kind = meta.kind || (ic >= 0 ? 'step' : 'free');
    var id = 'import:' + name;
    return { id: id, kind: kind, session: meta.tags.session || 'imported', cpi: cpi, phase_delay_s: delay, packed: false, t: t, xcmd: xc, x: x,
             meta: { id: id, file: name, created: meta.created || '', kind: kind, session: meta.tags.session || 'imported', tags: meta.tags, params: meta.params, sensor_mode: mode,
                     cfg: { FW_VERSION: meta.cfg.FW_VERSION || '?' }, cpi: cpi, phase_delay_s: delay, fs_hz: n / (t[n - 1] || 1), units: 't [s] (from 0), xcmd and x [mm], as imported' } };
  }
  OMTP.ui.parseRunCSV = parseRunCSV;

  /* ---------------------------------------------------------------- helpers */
  function stepFrom(run, mass) {
    var key = run.id + '|' + mass.toFixed(5);
    if (cache[key]) return cache[key];
    var r = M.identify.step(run.t, sc(run.x, 1e-3), sc(run.xcmd, 1e-3), { mass: mass });
    cache[key] = r;
    return r;
  }

  /* parameters identified from one step run (gain -> k1/k2, tail -> wn, zeta, Fc) at the current mass */
  function identifyRun(run, S) {
    var m = M.params.totalMass(S.p), r = stepFrom(run, m);
    if (r.status !== 'ok' || !r.decay.fit || r.decay.fit.wn === undefined) return { status: W.NI, reason: r.reason || 'no friction fit on the tail' };
    var f = r.decay.fit, k = m * f.wn * f.wn;
    var p = Object.assign({}, S.p, { k1: r.G * k, k2: (1 - r.G) * k, c: 2 * f.zeta * m * f.wn, Fc: Math.max(0, f.dropPerCycle) * k / 4 });
    return { status: 'ok', p: p, wn: f.wn, zeta: f.zeta, G: r.G, k: k };
  }

  /* ---------------------------------------------------------------- update */
  T.update = function (app) {
    var S = app.S, sel = app.replayRun(), runs = app.allRuns();
    // run list
    listEl.innerHTML = '';
    var rows = runs.map(function (r) {
      var m = r.meta || {}, p = m.params || {}, tags = m.tags || {};
      var what = r.kind === 'step' ? (p.A_mm || 0) + ' → ' + (p.B_mm || '?') + ' mm, ' + (p.speed_mm_s || '?') + ' mm/s, ' + (p.accel_mm_s2 || '?') + ' mm/s²' : (r.kind === 'sweep' ? (p.amp_mm || '?') + ' mm, ' + String(p.f_list || '').split(',').length + ' freqs' : '');
      var row = [(m.created || '').replace('T', ' '), r.kind, r.session, what, Object.keys(tags).filter(function (k) { return k !== 'session' && k !== 'note'; }).map(function (k) { return k + '=' + tags[k]; }).join(' ') + (tags.note ? '<br><span class="dim">' + OMTP.ui.plots.esc(tags.note) + '</span>' : ''),
        m.sensor_mode === 'pc' ? 'mouse on PC' : (m.sensor_mode || '?'), (m.cfg || {}).FW_VERSION || '?', r.cpi, (r.phase_delay_s * 1e3).toFixed(1) + ' ms', (m.fs_hz || 0).toFixed(0) + ' Hz · ' + (m.n || r.t.length)];
      row._cls = sel && sel.id === r.id ? 'selrow' : '';
      row._onclick = function () { S.subsystem = 'cart'; S.engaged = true; if (/^dc/.test(S.actuator)) S.actuator = 'stepper'; S.input.type = 'replay'; S.input.runId = r.id; app.changed(); };
      return row;
    });
    listEl.appendChild(W.table(['Created', 'Kind', 'Session', 'Input', 'Tags', 'Sensor', 'FW', 'CPI', 'Delay', 'Samples'], rows, 'runs compact'));
    listEl.appendChild(el('div', { class: 'dim', html: 'Units: t [s] from the start of the run; x<sub>cmd</sub> and x [mm] (packed as integer µm, resampled to a uniform grid: steps 1 kHz, sweep 500 Hz). Source: <code>data/runs/</code> via <code>build/pack_data.py</code>. Click a row to select it.' }));
    // overlay
    var run = sel || app.runById(st.pred) || s4Runs(app)[0] || runs[0];
    var lvl = st.level, res = run ? M.sim.replayRun(run, S.p, lvl === 'M0' ? 'M1' : lvl) : null;
    if (run && res) {
      var t = run.t, resid = new Float64Array(t.length);
      for (var i = 0; i < t.length; i++) resid[i] = res.x[i] - run.x[i];
      Po.setTitle('Measured vs model: ' + run.id + ' (' + lvl + ')');
      Po.setData([{ name: 'x measured (rig)', x: t, y: run.x, kind: 'meas' }, { name: 'x model ' + lvl + ' (simulated)', x: t, y: res.x, kind: 'sim' }, { name: 'x_cmd (wall)', x: t, y: run.xcmd, kind: 'aux' }]);
      Pr.setData([{ name: 'residual ' + lvl, x: t, y: resid, kind: 'sim' }]);
      Po.setNote(sel ? 'The live animation replays this run: the dashed outline is the measured cart.' : 'Click a run in the table to replay it in the animation as well.');
      var mt = M.identify.metrics(run.x, res.x), py = (OMTP.data && OMTP.data.python && OMTP.data.python.replay[run.id]) || null;
      var pyl = py && py.levels[lvl] && py.levels[lvl].time;
      var mrows = [['RMS residual', W.num(mt.rms, 4, 'mm'), pyl ? W.num(pyl.rms_residual_mm, 4, 'mm') : '–'], ['Max residual', W.num(mt.max, 3, 'mm'), pyl ? W.num(pyl.max_residual_mm, 3, 'mm') : '–'],
                   ['NRMSE', W.num(mt.nrmse, 2, '%'), pyl ? W.num(pyl.nrmse_pct, 2, '%') : '–'], ['R²', W.num(mt.r2, 4), pyl ? W.num(pyl.r2, 4) : '–']];
      if (run.kind === 'step') {
        var mm = stepFrom(run, M.params.totalMass(S.p)), ms = M.identify.step(t, sc(res.x, 1e-3), sc(run.xcmd, 1e-3), {});
        var fdm = mm.decay && mm.decay.fd, fds = ms.decay && ms.decay.fd, zm = mm.decay && mm.decay.logdec && mm.decay.logdec.zeta, zs = ms.decay && ms.decay.logdec && ms.decay.logdec.zeta;
        mrows.push(['f<sub>d</sub> measured / model', W.num(fdm, 3, 'Hz') + ' / ' + W.num(fds, 3, 'Hz'), fdm && fds ? 'error ' + W.num(100 * (fds - fdm) / fdm, 2, '%') : '–']);
        mrows.push(['ζ (log dec) measured / model', W.num(zm, 4) + ' / ' + W.num(zs, 4), zm && zs ? 'error ' + W.num(100 * (zs - zm) / zm, 1, '%') : '–']);
      }
      metEl.innerHTML = '';
      var edited = S.preset.indexOf('omtp:') !== 0 || Object.keys(S.p.sources || {}).some(function (k) { return S.p.sources[k] === 'manual'; });
      metEl.appendChild(W.table(['Metric (whole run)', 'This page (' + lvl + ', current parameters)', 'Python twin (' + lvl + ', ' + ((OMTP.data.param_set || {}).name || '') + ')'], mrows, 'compact'));
      metEl.appendChild(el('div', { class: 'dim', html: (lvl === 'M0' ? 'M0 uses bench values; this parameter set has none besides the mass, so M0 equals M1 here. ' : '') +
        (edited ? '<b>Parameters edited or another preset selected</b>: the Python column is for the packed set only. ' : '') +
        'x<sub>0</sub> = mean of the pre-trigger window (' + res.x0_mm.toFixed(3) + ' mm); RK4 with ' + res.nsub + ' sub-steps per sample.' }));
      // ladder
      var pyR2 = [], jsR2 = [];
      LEVELS.forEach(function (L, k) {
        pyR2.push(py && py.levels[L[0]] && py.levels[L[0]].time ? py.levels[L[0]].time.r2 : NaN);
        var rr = M.sim.replayRun(run, S.p, L[0] === 'M0' ? 'M1' : L[0]);
        jsR2.push(M.identify.metrics(run.x, rr.x).r2);
      });
      Pl.setData([{ name: 'Python twin', x: [0, 1, 2, 3], y: pyR2, kind: 'meas', bars: true, barOffset: -0.55, labels: ['M0', 'M1', 'M2', 'M3'] },
                  { name: 'this page (live)', x: [0, 1, 2, 3], y: jsR2, kind: 'sim', bars: true, hollow: true, barOffset: 0.55, labels: ['M0', 'M1', 'M2', 'M3'] }]);
      Pl.setNote('R² over the whole run (1 = perfect). Negative values mean the model does worse than the mean of the measurement (e.g. the sweep without friction).');
    }
    renderValidation(app);
    renderCrossval(app);
    renderMass(app);
    renderEstimation(app);
  };

  /* ---------------------------------------------------------------- validation (W-D5) */
  function s4Runs(app) { return app.runs.filter(function (r) { return r.session === 'S4' && r.kind === 'step'; }); }
  function sweepRun(app) { return app.runs.filter(function (r) { return r.kind === 'sweep' && r.meta.sweep_table; })[0]; }
  function mean(a) { var s = 0, n = 0; a.forEach(function (v) { if (isFinite(v)) { s += v; n++; } }); return n ? s / n : NaN; }

  function validationRows(app) {
    var S = app.S, m = M.params.totalMass(S.p), d = M.params.derived(S.p), rows = [];
    var dec = s4Runs(app).map(function (r) { return stepFrom(r, m); }).filter(function (r) { return r.status === 'ok' && r.decay.logdec; });
    var wnF = mean(dec.map(function (r) { return r.decay.fit && r.decay.fit.wn; })), zL = mean(dec.map(function (r) { return r.decay.logdec.zeta; })), zF = mean(dec.map(function (r) { return r.decay.fit && r.decay.fit.zeta; }));
    var dom = dec.length ? dec[0].decay.envelope && dec[0].decay.envelope.dominant : '';
    rows.push({ name: 'Free response (rig): S4 step tails, viscous + friction fit', wn: wnF, zeta: zF, ev: dec.length + ' decays; dominant: ' + (dom || '–') + '; ζ log decrement = ' + W.num(zL, 4), lim: 'ζ viscous is small: friction does most of the damping; log-decrement ζ depends on the peaks used' });
    var po = s4Runs(app).map(function (r) { return stepFrom(r, m); }).filter(function (r) { return r.status === 'ok'; });
    var poOk = po.filter(function (r) { return r.po.status === 'ok'; });
    rows.push({ name: 'Step (rig): percent overshoot', wn: poOk.length ? NaN : null, zeta: poOk.length ? mean(poOk.map(function (r) { return r.po.zeta; })) : null, ni: poOk.length ? null : (po[0] ? po[0].po.reason : 'no step'),
      ev: po.length + ' steps, PO = ' + (po[0] ? W.num(po[0].po.PO, 1, '%') : '–') + ', G = ' + W.num(mean(po.map(function (r) { return r.G; })), 4), lim: 'textbook PO formula needs an ideal step (wall move < T<sub>n</sub>/10)' });
    var sys = M.frf.subsystem('cart', S.p), fpt = [0.7 * d.fn, d.fn, 1.3 * d.fn], b = M.frf.bode(sys, fpt), pw = fpt.map(function (f, i) { return M.frf.pointwise(f, b.mag[i], b.phaseDeg[i], sys.G0, 0); });
    rows.push({ name: 'Ideal normalised second-order FRF (pointwise on the model)', wn: mean(pw.map(function (q) { return q.wn; })), zeta: mean(pw.map(function (q) { return q.zeta; })), ev: '3 points at 0.7, 1.0, 1.3 f<sub>n</sub>: identical values', lim: M.frf.VALIDITY });
    var sw = sweepRun(app);
    if (sw) {
      var pts = sw.meta.sweep_table.filter(function (r) { return r.settled && r.ratio; }).map(function (r) { return { f: r.f, mag: r.ratio, phaseDeg: r.phase_corr_deg }; });
      var ff = M.identify.frfFit(pts);
      rows.push({ name: 'Rig FRF x/x_w (' + sw.session + ' sweep, ' + (sw.meta.params.amp_mm || '') + ' mm): 2nd-order fit', wn: ff.status === 'ok' ? 2 * Math.PI * ff.fn : null, zeta: ff.status === 'ok' ? ff.zeta : null, ni: ff.status === 'ok' ? null : ff.reason,
        ev: pts.length + ' settled points; G₀ = ' + W.num(ff.G0, 3) + '; peak ratio ' + W.num(Math.max.apply(null, pts.map(function (q) { return q.mag; })), 3), lim: 'ζ includes friction as equivalent viscous damping (amplitude dependent)' });
    }
    rows.push({ name: 'Selected digital-twin model (' + S.preset + (S.friction.on ? ', friction ' + S.friction.mode : '') + ')', wn: d.wn, zeta: d.zeta, ev: 'k₁, k₂, c, F<sub>c</sub> ' + ((S.p.sources || {}).k1 || '') + '; m = ' + d.m.toFixed(3) + ' kg (' + ((S.p.sources || {}).m_cart === 'bench' ? 'estimate' : (S.p.sources || {}).m_cart) + ')', lim: 'plus F<sub>c</sub> = ' + S.p.Fc.toFixed(3) + ' N Coulomb friction; mass not yet measured (mass scaling pending)' });
    return rows;
  }

  function renderValidation(app) {
    var rows = validationRows(app), S = app.S, d = M.params.derived(S.p);
    valEl.innerHTML = '';
    valEl.appendChild(W.table(['Row', 'ω<sub>n</sub> [rad/s]', 'f<sub>n</sub> [Hz]', 'ζ', 'Evidence', 'Limitations'], rows.map(function (r) {
      var ni = r.ni || (r.zeta === null && r.wn === null);
      return [r.name, isFinite(r.wn) && r.wn !== null ? W.num(r.wn, 2) : (ni ? W.niCell(r.ni) : '–'), isFinite(r.wn) && r.wn !== null ? W.num(r.wn / (2 * Math.PI), 3) : '–',
        r.zeta !== null && isFinite(r.zeta) ? W.num(r.zeta, 4) : W.niCell(r.ni), r.ev, r.lim];
    })));
    var py = (OMTP.data.python || {}).validation_table || [];
    if (py.length) {
      valEl.appendChild(el('h4', { text: 'The same table from the Python twin (host/omtp/twin validate, for reference)' }));
      valEl.appendChild(W.table(['Method', 'ω<sub>n</sub> [rad/s]', 'ζ', 'Evidence', 'Limitations'], py.map(function (r) {
        return [r.method, typeof r.omega_n_rad_s === 'number' ? W.num(r.omega_n_rad_s, 2) : (r.omega_n_rad_s ? W.niCell() : '–'), typeof r.zeta === 'number' ? W.num(r.zeta, 4) : W.niCell(r.limitations), OMTP.ui.plots.esc(r.evidence || ''), OMTP.ui.plots.esc(r.limitations || '')];
      }), 'compact'));
    }
    // two discrepancies explained (brief §9)
    var sw = sweepRun(app), fr = rows.filter(function (r) { return /Rig FRF/.test(r.name); })[0], fd = rows[0];
    var Xpk = sw ? 1.1e-3 * Math.max.apply(null, sw.meta.sweep_table.map(function (q) { return q.ratio || 0; })) : 3e-3;
    var ceq = M.cart.cEq(S.p.c, S.p.Fc, d.wn, Xpk), zeq = ceq / d.c_cr;
    valEl.appendChild(el('h4', { text: 'Two discrepancies explained' }));
    valEl.appendChild(el('ol', { class: 'expl', html:
      '<li><b>ζ from the rig FRF (' + W.num(fr && fr.zeta, 3) + ') is far larger than the viscous ζ from the free decays (' + W.num(fd.zeta, 4) + ').</b> At the sweep amplitude the cart moves only about ' + (Xpk * 1e3).toFixed(1) + ' mm, so Coulomb friction acts as an equivalent viscous damping c<sub>eq</sub> = c + 4F<sub>c</sub>/(πωX) = ' + ceq.toFixed(3) + ' N·s/m, i.e. ζ<sub>eq</sub> ≈ ' + zeq.toFixed(3) + '. The FRF fit absorbs friction into ζ; the decay fit separates it (F<sub>c</sub>). Friction, not viscous damping, dominates this rig.</li>' +
      '<li><b>f<sub>n</sub> from the rig FRF (' + W.num(fr && fr.wn / (2 * Math.PI), 3) + ' Hz) is below f<sub>n</sub> from the decays (' + W.num(fd.wn / (2 * Math.PI), 3) + ' Hz).</b> With friction the response is amplitude dependent (describing function, tab 3): the friction force lags and is not a linear stiffness/damping, so the best linear 2nd-order fit to a 1.1 mm sweep shifts its resonance; the phase near 4 Hz already lags about −75° on the rig, which a ζ ≈ 0.005 linear model cannot produce. A sensor delay error would also bias the phase, but 3 ms is removed.</li>' +
      '<li class="dim">Real vs reported parameter (brief §9): see tab 4, "Required demonstration".</li>' }));
  }

  T.validationCSV = function (app) {
    var rows = validationRows(app);
    function q(s) { return '"' + String(s === null || s === undefined ? '' : s).replace(/<[^>]+>/g, '').replace(/"/g, "'") + '"'; }
    var out = ['row,omega_n_rad_s,fn_Hz,zeta,evidence,limitations'];
    rows.forEach(function (r) {
      var wn = r.wn !== null && isFinite(r.wn) ? r.wn : null;
      out.push([q(r.name), wn !== null ? wn.toFixed(4) : q(W.NI), wn !== null ? (wn / (2 * Math.PI)).toFixed(4) : '', r.zeta !== null && isFinite(r.zeta) ? r.zeta.toFixed(5) : q(W.NI), q(r.ev), q(r.lim)].join(','));
    });
    return '# OMTP validation table - exported from OMTP_Digital_Twin.html (' + new Date().toISOString() + ')\n' + out.join('\n') + '\n';
  };

  /* ---------------------------------------------------------------- cross-validation (W-D6) */
  function renderCrossval(app) {
    var S = app.S, s4 = s4Runs(app);
    if (!st.fit && s4.length) st.fit = s4[0].id;
    if (!st.pred) { var sw = sweepRun(app); st.pred = s4.length > 1 ? s4[s4.length - 1].id : (sw ? sw.id : null); }
    var fr = app.runById(st.fit), pr = app.runById(st.pred);
    cvEl.innerHTML = '';
    if (!fr || !pr) { cvEl.appendChild(W.note('info', 'Select two runs.')); return; }
    var id = identifyRun(fr, S);
    if (id.status !== 'ok') { cvEl.appendChild(W.note('warn', 'Identification from ' + fr.id + ': ' + W.NI + ' (' + id.reason + ').')); Pcv.setData([]); return; }
    var self = M.sim.replayRun(fr, id.p, 'M2'), pred = M.sim.replayRun(pr, id.p, 'M2'), cur = M.sim.replayRun(pr, S.p, 'M2');
    var m1 = M.identify.metrics(fr.x, self.x), m2 = M.identify.metrics(pr.x, pred.x), m3 = M.identify.metrics(pr.x, cur.x);
    Pcv.setData([{ name: 'measured ' + pr.id, x: pr.t, y: pr.x, kind: 'meas' }, { name: 'predicted (parameters from ' + fr.id + ')', x: pr.t, y: pred.x, kind: 'sim' }, { name: 'current model', x: pr.t, y: cur.x, kind: 'theory' }]);
    cvEl.appendChild(W.table(['', 'Identified from', 'Evaluated on', 'R²', 'RMS [mm]'], [
      ['Fit (same run)', fr.id, fr.id, W.num(m1.r2, 4), W.num(m1.rms, 4)],
      ['<b>Prediction</b>', fr.id, pr.id, '<b>' + W.num(m2.r2, 4) + '</b>', W.num(m2.rms, 4)],
      ['Current model (for comparison)', S.preset, pr.id, W.num(m3.r2, 4), W.num(m3.rms, 4)]], 'compact'));
    cvEl.appendChild(el('div', { class: 'dim', html: 'Identified from the step gain and the tail\'s viscous + friction fit, with m = ' + M.params.totalMass(S.p).toFixed(3) + ' kg: ω<sub>n</sub> = ' + id.wn.toFixed(2) + ' rad/s, ζ = ' + id.zeta.toFixed(4) +
      ', k₁ = ' + id.p.k1.toFixed(1) + ', k₂ = ' + id.p.k2.toFixed(1) + ' N/m, c = ' + id.p.c.toFixed(4) + ' N·s/m, F<sub>c</sub> = ' + id.p.Fc.toFixed(4) + ' N (model M2).' }));
  }

  /* ---------------------------------------------------------------- mass scaling (W-D7) */
  function renderMass(app) {
    var pts = [['m100', -0.1], ['m0', 0], ['p100', 0.1]].filter(function (q) { return parseFloat(st.mass[q[0]]) > 0; });
    var dm = pts.map(function (q) { return q[1]; }), wn = pts.map(function (q) { return 2 * Math.PI * parseFloat(st.mass[q[0]]); });
    var r = M.identify.massScaling(dm, wn);
    msEl.innerHTML = '';
    if (r.status !== 'ok') { msEl.appendChild(W.note('info', W.NI + ': ' + r.reason + '. The mass-scaling runs (−100, 0, +100 g) have not been recorded yet; "Fill with model values" shows the method with simulated numbers.')); Pms.setData([]); return; }
    var xs = [-0.12, 0.12];
    Pms.setData([{ name: st.massSim ? '1/ωn² (simulated values)' : '1/ωn² (entered)', x: dm, y: r.y, kind: st.massSim ? 'sim' : 'meas', marker: 'o', unit: 's²' },
                 { name: 'least-squares line', x: xs, y: xs.map(function (x) { return r.intercept + r.slope * x; }), kind: 'theory', unit: 's²' }]);
    msEl.appendChild(W.table(['Result', 'Value'], [['k = 1/slope', W.num(r.k, 2, 'N/m')], ['m<sub>eff</sub> = intercept × k', W.num(r.mHidden, 4, 'kg')], ['R² of the line', W.num(r.r2, 5)]], 'compact'));
    if (st.massSim) msEl.appendChild(W.note('info', '<b>Simulated</b> f<sub>n</sub> values from the current model: they recover its k and m exactly. Enter the rig\'s measured values to identify the real ones.'));
  }

  /* ---------------------------------------------------------------- estimation table (W-D8) */
  function renderEstimation(app) {
    var S = app.S, m = M.params.totalMass(S.p), rows = [];
    var dec = s4Runs(app).map(function (r) { return stepFrom(r, m); }).filter(function (r) { return r.status === 'ok'; });
    var fit = dec.filter(function (r) { return r.decay.fit && r.decay.fit.wn; });
    rows.push(['Free decay: log decrement', W.num(mean(dec.map(function (r) { return r.decay.logdec && r.decay.logdec.wn / (2 * Math.PI); })), 3, 'Hz'), W.num(mean(dec.map(function (r) { return r.decay.logdec && r.decay.logdec.zeta; })), 4), '–', 'viscous decay only; biased by friction']);
    rows.push(['Free decay: viscous + friction fit', W.num(mean(fit.map(function (r) { return r.decay.fit.wn / (2 * Math.PI); })), 3, 'Hz'), W.num(mean(fit.map(function (r) { return r.decay.fit.zeta; })), 4),
      'F<sub>c</sub> = ' + W.num(mean(fit.map(function (r) { return r.decay.fit.Fc; })), 4, 'N') + ', c = ' + W.num(mean(fit.map(function (r) { return r.decay.fit.c; })), 4, 'N·s/m'), 'applies (friction-dominated decay); c, F<sub>c</sub> scale with the assumed mass']);
    var pr = dec[0] ? dec[0].po : null;
    rows.push(['Step: percent overshoot', '–', pr && pr.status === 'ok' ? W.num(pr.zeta, 4) : W.niCell(pr && pr.reason), 'PO = ' + (pr ? W.num(pr.PO, 1, '%') : '–'), pr && pr.status === 'ok' ? 'applies' : 'does not apply: ' + (pr ? pr.reason : '')]);
    rows.push(['Step: static gain', '–', '–', 'G = ' + W.num(mean(dec.map(function (r) { return r.G; })), 4) + ' → k₁/k', 'applies; friction dead band ±F<sub>s</sub>/k adds uncertainty']);
    var sw = sweepRun(app), d = M.params.derived(S.p);
    if (sw) {
      var near = sw.meta.sweep_table.reduce(function (a, r) { return Math.abs(r.f - d.fn) < Math.abs(a.f - d.fn) ? r : a; });
      var pw = M.frf.pointwise(near.f, near.ratio, near.phase_corr_deg, d.G0, 0);
      rows.push(['FRF pointwise (rig point ' + near.f + ' Hz)', pw.status === 'ok' ? W.num(pw.fn, 3, 'Hz') : W.niCell(pw.reason), pw.status === 'ok' ? W.num(pw.zeta, 4) : '–', 'M = ' + W.num(pw.M, 3) + ', φ = ' + W.num(pw.phaseDeg, 1, '°'), 'ideal 2nd-order model only: not valid for this friction-dominated rig']);
      var pts = sw.meta.sweep_table.filter(function (r) { return r.settled && r.ratio; }).map(function (r) { return { f: r.f, mag: r.ratio, phaseDeg: r.phase_corr_deg }; });
      var ff = M.identify.frfFit(pts);
      rows.push(['FRF fit (rig sweep)', ff.status === 'ok' ? W.num(ff.fn, 3, 'Hz') : W.niCell(ff.reason), ff.status === 'ok' ? W.num(ff.zeta, 4) : '–', 'G₀ = ' + W.num(ff.G0, 3), 'applies as an equivalent linear model at 1.1 mm only']);
    }
    var pm = [['m100', -0.1], ['m0', 0], ['p100', 0.1]].filter(function (q) { return parseFloat(st.mass[q[0]]) > 0; });
    var msr = M.identify.massScaling(pm.map(function (q) { return q[1]; }), pm.map(function (q) { return 2 * Math.PI * parseFloat(st.mass[q[0]]); }));
    rows.push(['Mass scaling', '–', '–', msr.status === 'ok' ? 'k = ' + W.num(msr.k, 1, 'N/m') + ', m<sub>eff</sub> = ' + W.num(msr.mHidden, 4, 'kg') + (st.massSim ? ' (simulated)' : '') : W.niCell(msr.reason).html, msr.status === 'ok' ? 'applies' : 'needs runs at three masses (pending)']);
    var py = OMTP.data.python && OMTP.data.python.identify;
    estEl.innerHTML = '';
    estEl.appendChild(W.table(['Method', 'f<sub>n</sub>', 'ζ', 'Other estimates', 'Applicability'], rows));
    if (py && py.free_S4) {
      var s = py.free_S4.summary || {};
      estEl.appendChild(el('div', { class: 'dim', html: 'Python twin on the same S4 runs (reference): f<sub>n</sub> = ' + W.num(s.fn_Hz, 3, 'Hz') + ', ζ viscous = ' + W.num(s.zeta_viscous, 4) + ', ζ log dec = ' + W.num(s.zeta_logdec, 4) + ', F<sub>c</sub> = ' + W.num(s.Fc_N, 4, 'N') + '.' }));
    }
  }

  defs.push(T);
})();
