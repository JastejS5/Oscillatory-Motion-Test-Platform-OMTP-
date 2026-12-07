/* =============================================================================
 * ui/app.js - the application: state, presets, layout, controls, the live loop
 * (RK4 inside requestAnimationFrame, W-A2), readouts, keyboard, scenarios, tour,
 * About and export. The maths lives in model/; this file only wires it to the page.
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.ui = OMTP.ui || {};
  var M = OMTP.model, W = OMTP.ui.w, el = W.el, D = OMTP.data || { runs: [], param_set: null, firmware_config: {}, python: {} };
  var app = OMTP.ui.app = { tabs: OMTP.ui.tabDefs || [], timePlots: [], imported: [] };

  /* ---------------------------------------------------------------- data */
  function decodeDelta(a, n) {
    var out = new Float64Array(n), acc = 0;
    for (var i = 0; i < n; i++) { acc += a[i]; out[i] = acc / 1000; }   // um -> mm
    return out;
  }
  app.runs = (D.runs || []).map(function (r) {
    var run = { meta: r, id: r.id, kind: r.kind, session: r.session, cpi: r.cpi, phase_delay_s: r.phase_delay_s, packed: true };
    Object.defineProperty(run, 't', { get: function () { if (!run._t) { run._t = new Float64Array(r.n); for (var i = 0; i < r.n; i++) run._t[i] = i / r.fs_hz; } return run._t; } });
    Object.defineProperty(run, 'xcmd', { get: function () { return run._c || (run._c = decodeDelta(r.xcmd, r.n)); } });
    Object.defineProperty(run, 'x', { get: function () { return run._x || (run._x = decodeDelta(r.x, r.n)); } });
    return run;
  });
  app.allRuns = function () { return app.runs.concat(app.imported); };
  app.runById = function (id) { return app.allRuns().filter(function (r) { return r.id === id; })[0] || null; };
  app.L = M.stepper.limits(D.firmware_config || {});

  /* ------------------------------------------------------------- presets */
  app.presets = function () {
    var out = [];
    if (D.param_set) {
      var cfgs = Object.keys(D.param_set.configs || { nominal: {} });
      var names = { nominal: 'OMTP nominal', plus100: 'OMTP +100 g', minus100: 'OMTP −100 g', damper_on: 'OMTP damper on' };
      cfgs.forEach(function (c) { out.push(['omtp:' + c, names[c] || 'OMTP ' + c]); });
    }
    out.push(['oscar', 'OSCAR ID 1 (Lab 1)']);
    return out;
  };
  function presetParams(key) {
    if (key === 'oscar' || !D.param_set) return M.params.clone(M.params.OSCAR_ID1);
    return M.params.fromPythonSet(D.param_set, key.split(':')[1]);
  }
  app.presetParams = presetParams;

  /* --------------------------------------------------------------- state */
  function defaults() {
    return {
      preset: D.param_set ? 'omtp:nominal' : 'oscar', p: presetParams(D.param_set ? 'omtp:nominal' : 'oscar'),
      subsystem: 'cart', engaged: true, actuator: 'stepper',
      input: { type: 'step', A_mm: 0, B_mm: 30, v: 1000, a: 15000, ideal: false, t0: 0.5, amp_mm: 1.1, f: 5.5, envelope: true,
               f0: 3, f1: 9, rate: 0.5, runId: app.runs.length ? (app.runs.filter(function (r) { return r.session === 'S4'; })[0] || app.runs[0]).id : null },
      ic: { x0_mm: 10, v0_mm_s: 0 },
      friction: { on: true, mode: 'coulomb', XRef_mm: 5 },
      motor: Object.assign({}, M.dcmotor.DEFAULT), motorModel: 'first', voltage: { type: 'step', V0: 0.5, f: 2, t0: 0.2 },
      sens: Object.assign({}, M.sensors.DEFAULT), filterOn: true,
      rotor: Object.assign({ on: false }, M.stepper.ROTOR_DEFAULT),
      sensorInput: { A: 5, f: 5 },
      T: { auto: true, value: 6 },
      view: { speed: 0.25, exag: 1, forces: false, proof: true, loop: true },
      ghost: true, tab: 0, theme: 'auto'
    };
  }
  app.defaults = defaults;
  var S = app.S = defaults();

  app.frictionSpec = function (st) {
    st = st || S;
    var f = { mode: st.friction.on ? st.friction.mode : 'off', on: st.friction.on, XRef: st.friction.XRef_mm * 1e-3 };
    if (st.subsystem === 'cart' && st.engaged && st.input.type === 'sine' && !/^dc/.test(st.actuator)) f.wRef = 2 * Math.PI * st.input.f;
    return f;
  };
  app.replayRun = function (st) {
    st = st || S;
    if (st.subsystem !== 'cart' || !st.engaged || st.input.type !== 'replay' || /^dc/.test(st.actuator)) return null;
    return app.runById(st.input.runId);
  };
  app.simConfig = function (st, over) {
    st = st || S;
    var run = app.replayRun(st), ic = Object.assign({}, st.ic);
    if (run) ic.x0Override = M.sim.initialState(run.t, run.x, run.xcmd).x0;
    var c = { p: st.p, friction: app.frictionSpec(st), subsystem: st.subsystem, engaged: st.engaged, actuator: st.actuator,
              input: st.input, ic: ic, motor: st.motor, motorModel: st.motorModel, voltage: st.voltage, sens: st.sens,
              filterOn: st.filterOn, limits: app.L, rotor: st.rotor, run: run, sensorInput: st.sensorInput, dt: 1e-3 };
    return Object.assign(c, over || {});
  };
  app.autoT = function (st) {
    st = st || S;
    var I = st.input;
    if (st.subsystem === 'motor') return 2;
    if (st.subsystem === 'sensor') return 2;
    if (!st.engaged) return 6;
    if (/^dc/.test(st.actuator)) return 3;
    if (I.type === 'replay') { var r = app.runById(I.runId); return r ? Math.min(r.t[r.t.length - 1], 120) : 6; }
    if (I.type === 'sine') return Math.max(6, I.t0 + 22 / I.f);
    if (I.type === 'chirp') { try { return Math.min(120, I.t0 + M.stepper.chirpProfile(I.amp_mm * 1e-3, I.f0, I.f1, I.rate, app.L).duration + 1); } catch (e) { return 20; } }
    var tr = M.stepper.trapezoid(I.A_mm * 1e-3, I.B_mm * 1e-3, I.v * 1e-3, I.a * 1e-3, 0, app.L);
    return Math.max(4, I.t0 + tr.T + 5);
  };
  app.T = function () { return S.T.auto ? app.autoT() : S.T.value; };

  /* ------------------------------------------------------------- compute */
  app.notes = [];
  app.compute = function () {
    var t0 = performance.now(), T = app.T();
    var sim = new M.sim.Sim(app.simConfig());
    app.rec = sim.run(T);
    app.recSim = sim;
    app.computeMs = performance.now() - t0;
    var zm = 1e-12; for (var zi = 0; zi < app.rec.z.length; zi++) zm = Math.max(zm, Math.abs(app.rec.z[zi]));
    app.zGain = Math.max(1, Math.pow(10, Math.round(Math.log10(12 / (zm * 1e3 * 2.4)))));
    var notes = (sim.notes || []).map(function (n) { return { kind: 'warn', html: n }; });
    if (sim.hitLimitAt !== null) notes.push({ kind: 'warn', html: 'The wall hit its travel limit (±' + (app.L.travel * 1e3).toFixed(0) + ' mm) at t = ' + sim.hitLimitAt.toFixed(3) + ' s: a constant voltage drives a DC motor on and on - <b>a speed source is not a position source</b>.' });
    app.torque = null;
    if (S.subsystem === 'cart' && S.engaged && S.actuator === 'stepper' && S.input.type !== 'replay') {
      app.torque = M.stepper.torqueCheck(app.rec.t, app.rec.xcmd, app.rec.x, S.p, app.L);
      if (app.torque.missed > 0) notes.push({ kind: 'warn', html: 'Stepper torque exceeded (illustrative motor curve): predicted <b>missed steps</b> around t = ' + app.torque.atT.toFixed(3) + ' s (minimum margin ' + app.torque.minMargin.toFixed(2) + '). See tab 2.' });
    }
    if (S.p.sources && S.p.sources.m_cart === 'bench' && S.preset.indexOf('omtp') === 0) notes.push({ kind: 'info', html: 'OMTP preset: the moving mass (' + M.params.totalMass(S.p).toFixed(3) + ' kg) is an <b>estimate</b> from parts; k₁, k₂, c, F<sub>c</sub> were identified with it.' });
    if (S.friction.on && S.friction.mode === 'eqvisc') notes.push({ kind: 'info', html: 'Equivalent viscous friction: c<sub>eq</sub> = c + 4F<sub>c</sub>/(πωX) = ' + M.cart.constants(S.p, app.frictionSpec()).c.toFixed(4) + ' N·s/m at X = ' + S.friction.XRef_mm + ' mm.' });
    app.notes = notes;
    renderNotes();
    resetLive(true);
    updateDerived();
    app.tabs.forEach(function (t, i) { t.stale = true; });
    updateActiveTab();
  };
  var pending = false;
  app.changed = function () {
    if (pending) return;
    pending = true;
    requestAnimationFrame(function () { pending = false; refreshControls(); app.compute(); });
  };
  function updateActiveTab() {
    var t = app.tabs[S.tab];
    if (t && t.stale) {
      t.stale = false;
      try { t.update(app); } catch (e) { console.error(e); }
      Array.prototype.forEach.call(t.pane.querySelectorAll('.srow, .segrow, .trow'), function (r) { if (r._show) r._show(); });
    }
    OMTP.ui.plots.redrawDirty();
  }
  app.updateActiveTab = updateActiveTab;

  /* --------------------------------------------------------------- live */
  var live = { sim: null, t: 0, playing: true, last: null, frames: 0, fpsT: 0, fps: 0, stats: { frames: 0, slow: 0, minFps: 999, samples: [] } };
  app.live = live;
  function resetLive(keepTime) {
    var t = keepTime ? live.t : 0;
    live.sim = new M.sim.Sim(app.simConfig());
    live.t = 0;
    if (t > 0) seek(Math.min(t, app.T()));
  }
  function seek(t) {
    if (t < live.sim.t - 1e-9) { live.sim = new M.sim.Sim(app.simConfig()); }
    while (live.sim.t < t - 1e-9) live.sim.step();
    live.t = t;
  }
  app.seek = function (t) { seek(Math.max(0, Math.min(app.T(), t))); drawFrame(true); };
  app.play = function (on) { live.playing = on === undefined ? !live.playing : on; live.last = null; transportShow(); };
  app.reset = function () { resetLive(false); drawFrame(true); };

  function frame(ts) {
    requestAnimationFrame(frame);
    if (live.last === null) { live.last = ts; return; }
    var dtr = Math.min(0.1, (ts - live.last) / 1000);
    live.last = ts;
    // fps meter
    live.frames++; live.fpsT += dtr;
    if (live.fpsT >= 0.5) {
      live.fps = live.frames / live.fpsT; live.frames = 0; live.fpsT = 0;
      if (live.playing) { live.stats.samples.push(live.fps); if (live.stats.samples.length > 600) live.stats.samples.shift(); }
      if (fpsEl) fpsEl.textContent = live.fps.toFixed(0) + ' fps';
    }
    if (live.playing && live.sim) {
      var T = app.T(), target = live.t + dtr * S.view.speed;
      if (target >= T) {
        if (S.view.loop) { resetLive(false); target = 0; } else { target = T; live.playing = false; transportShow(); }
      }
      while (live.sim.t < target - 1e-9) live.sim.step();
      live.t = target;
    }
    drawFrame(false);
  }
  var cursorTick = 0, readTick = 0;
  function drawFrame(force) {
    if (!live.sim || !anim) return;
    var s = live.sim, R = s.rec, i = R.t.length - 1;
    var run = app.ghostRun(), ghost = null;
    if (run && S.ghost) ghost = interp(run.t, run.x, s.t) * 1e-3;
    var theta = s.motorOn ? R.th[i] : (s.rotorOn ? s.th : R.xw[i] / (app.L.mmPerRev / (2 * Math.PI)));
    var p = S.p, F1 = p.k1 * (R.xw[i] - R.x[i]), F2 = -p.k2 * R.x[i];
    anim.draw({ x: R.x[i], xw: R.xw[i], z: R.z[i], stuck: R.stuck[i] === 1, lim: R.lim[i] === 1, ghost: ghost,
                pulleyAngle: theta, beltPos: s.motorOn && S.subsystem === 'motor' ? theta * S.motor.rp : R.xw[i],
                F1: F1, F2: F2, exag: S.view.exag, showForces: S.view.forces, damperOn: p.damperOn, mode: S.subsystem,
                engaged: S.engaged, travel: app.L.travel, showProof: S.view.proof && S.subsystem !== 'motor', zGain: app.zGain || 1,
                motorLabel: S.subsystem === 'motor' || (S.subsystem === 'cart' && /^dc/.test(S.actuator) && S.engaged) ? 'DC motor' : 'stepper' });
    if (force || ++readTick % 3 === 0) updateReadouts(s, i, ghost);
    if (force || ++cursorTick % 4 === 0) {
      app.timePlots.forEach(function (pl) { if (pl.el.offsetParent !== null) pl.setCursor(s.t + (pl.tOffset || 0)); });
      if (scrub && document.activeElement !== scrub) { scrub.max = app.T(); scrub.value = s.t; }
    }
  }
  function interp(t, y, tt) {
    var n = t.length;
    if (tt <= t[0]) return y[0]; if (tt >= t[n - 1]) return y[n - 1];
    var lo = 0, hi = n - 1;
    while (hi - lo > 1) { var m = (lo + hi) >> 1; if (t[m] <= tt) lo = m; else hi = m; }
    return y[lo] + (y[hi] - y[lo]) * (tt - t[lo]) / (t[hi] - t[lo]);
  }
  app.interp = interp;
  app.ghostRun = function () { return app.replayRun(); };

  /* ------------------------------------------------------------- layout */
  var anim = null, fpsEl = null, scrub = null, rd = {}, notesEl = null, derivedEl = null, ctrlRows = [];
  function build() {
    var root = document.getElementById('app');
    root.innerHTML = '';
    // top bar
    var top = el('header', { class: 'topbar' });
    top.appendChild(el('div', { class: 'brand' }, [el('span', { class: 'logo', text: '◇' }), el('b', { text: 'OMTP Digital Twin' }),
      el('span', { class: 'sub', text: 'MSE 281 · oscillatory motion test platform' })]));
    var tb = el('div', { class: 'tb-right' });
    var preset = el('select', { id: 'preset', title: 'Parameter preset (from host/params, with provenance)', 'aria-label': 'Preset' });
    app.presets().forEach(function (o) { preset.appendChild(el('option', { value: o[0], text: o[1] })); });
    preset.value = S.preset;
    preset.addEventListener('change', function () { app.applyPreset(preset.value); });
    tb.appendChild(el('label', { class: 'tb-l', text: 'Preset' })); tb.appendChild(preset);
    var scen = el('select', { id: 'scenario', title: 'Built-in scenarios, or load/save the full state as JSON', 'aria-label': 'Scenario' });
    scen.appendChild(el('option', { value: '', text: 'Scenarios…' }));
    Object.keys(SCEN).forEach(function (k) { scen.appendChild(el('option', { value: k, text: SCEN[k].label })); });
    scen.appendChild(el('option', { value: '__save', text: 'Save current state (JSON)…' }));
    scen.appendChild(el('option', { value: '__load', text: 'Load state from file…' }));
    scen.addEventListener('change', function () { var v = scen.value; scen.value = ''; if (v === '__save') saveScenario(); else if (v === '__load') loadScenarioFile(); else if (v) app.applyScenario(v); });
    tb.appendChild(scen);
    tb.appendChild(el('button', { id: 'btn-export', class: 'tbtn', title: 'Export the current tab\'s plots as PNG and the validation table as CSV', text: '⇩ Export', onclick: exportView }));
    tb.appendChild(el('button', { id: 'btn-theme', class: 'tbtn', title: 'Theme: follows the system; click to switch light / dark', text: '◐', onclick: cycleTheme }));
    tb.appendChild(el('button', { id: 'btn-about', class: 'tbtn', title: 'About, data provenance, brief coverage', text: 'ⓘ About', onclick: about }));
    tb.appendChild(el('button', { id: 'btn-tour', class: 'tbtn accent', title: 'Guided tour through the rubric', text: '? Tour', onclick: function () { OMTP.ui.tour.start(app); } }));
    top.appendChild(tb);
    root.appendChild(top);
    // animation band
    var band = el('section', { class: 'band', id: 'band' });
    var cv = el('canvas', { id: 'anim', 'aria-label': 'Live animation of the rig' });
    anim = new OMTP.ui.Anim(cv);
    var tr = el('div', { class: 'transport', id: 'transport' });
    tr.appendChild(el('button', { id: 'btn-play', class: 'tbtn', title: 'Play / pause (Space)', onclick: function () { app.play(); } }));
    tr.appendChild(el('button', { class: 'tbtn', title: 'Reset to t = 0 (R)', text: '⟲', onclick: function () { app.reset(); } }));
    scrub = el('input', { type: 'range', id: 'scrub', min: 0, max: 6, step: 0.001, value: 0, title: 'Scrub (pause first; ← → step)', 'aria-label': 'Time' });
    scrub.addEventListener('input', function () { if (live.playing) app.play(false); app.seek(+scrub.value); });
    tr.appendChild(scrub);
    var spd = el('select', { id: 'speed', title: 'Playback speed (simulated time per real second)', 'aria-label': 'Playback speed' });
    [0.05, 0.1, 0.25, 0.5, 1, 2].forEach(function (v) { spd.appendChild(el('option', { value: v, text: v + '×' })); });
    spd.value = S.view.speed; spd.addEventListener('change', function () { S.view.speed = +spd.value; });
    var exg = el('select', { id: 'exag', title: 'Displacement exaggeration in the drawing', 'aria-label': 'Exaggeration' });
    [1, 2, 5, 10, 20].forEach(function (v) { exg.appendChild(el('option', { value: v, text: 'disp ×' + v })); });
    exg.value = S.view.exag; exg.addEventListener('change', function () { S.view.exag = +exg.value; drawFrame(true); });
    tr.appendChild(spd); tr.appendChild(exg);
    var fz = el('label', { class: 'chk', title: 'Spring force arrows with magnitude' }, [el('input', { type: 'checkbox', id: 'forces' }), 'forces']);
    fz.firstChild.addEventListener('change', function (e) { S.view.forces = e.target.checked; drawFrame(true); });
    var lp = el('label', { class: 'chk', title: 'Loop the record' }, [el('input', { type: 'checkbox', id: 'loop', checked: true }), 'loop']);
    lp.firstChild.addEventListener('change', function (e) { S.view.loop = e.target.checked; });
    tr.appendChild(fz); tr.appendChild(lp);
    fpsEl = el('span', { class: 'fps', id: 'fps', text: '' });
    tr.appendChild(fpsEl);
    var reads = el('div', { class: 'readouts', id: 'readouts' });
    [['t', 't', 's'], ['x', 'x', 'mm'], ['v', 'ẋ', 'mm/s'], ['a', 'ẍ (true)', 'm/s²'], ['ah', 'â (sensor)', 'm/s²'], ['af', 'filtered â', 'm/s²'],
     ['xw', 'x_w', 'mm'], ['w', 'motor ω', 'rad/s'], ['th', 'motor θ', 'rad'], ['g', 'measured x', 'mm'], ['st', 'state', '']].forEach(function (r) {
      var v = el('span', { class: 'rv', text: '–' });
      var box = el('div', { class: 'rd', 'data-k': r[0] }, [el('span', { class: 'rl', text: r[1] }), v, el('span', { class: 'ru', text: r[2] })]);
      rd[r[0]] = { v: v, box: box }; reads.appendChild(box);
    });
    var bandMain = el('div', { class: 'band-main' }, [cv, reads]);
    band.appendChild(bandMain); band.appendChild(tr);
    root.appendChild(band);
    notesEl = el('div', { class: 'notes', id: 'notes', role: 'status' });
    root.appendChild(notesEl);
    // main grid
    var main = el('div', { class: 'main' });
    var side = el('aside', { class: 'controls', id: 'controls' });
    buildControls(side);
    main.appendChild(side);
    var content = el('section', { class: 'content' });
    var tabbar = el('nav', { class: 'tabbar', role: 'tablist' });
    var panes = el('div', { class: 'panes' });
    app.tabs.forEach(function (t, i) {
      var b = el('button', { class: 'tab', role: 'tab', id: 'tabbtn-' + t.key, text: t.label, title: t.title + ' (key ' + (i + 1) + ')', onclick: function () { app.showTab(i); } });
      tabbar.appendChild(b);
      var pane = el('div', { class: 'pane', id: 'tab-' + t.key, role: 'tabpanel' });
      panes.appendChild(pane);
      t.btn = b; t.pane = pane;
      try { t.build(pane, app); } catch (e) { console.error(e); pane.appendChild(W.note('warn', 'This tab failed to build: ' + e.message)); }
    });
    content.appendChild(tabbar); content.appendChild(panes);
    main.appendChild(content);
    root.appendChild(main);
    transportShow();
  }

  app.showTab = function (i) {
    S.tab = i;
    app.tabs.forEach(function (t, k) { t.btn.classList.toggle('on', k === i); t.btn.setAttribute('aria-selected', k === i); t.pane.classList.toggle('on', k === i); });
    updateActiveTab();
    OMTP.ui.plots.redrawDirty();
    drawFrame(true);
  };

  function transportShow() {
    var b = document.getElementById('btn-play');
    if (b) { b.textContent = live.playing ? '❚❚' : '▶'; b.title = (live.playing ? 'Pause' : 'Play') + ' (Space)'; }
  }

  function renderNotes() {
    if (!notesEl) return;
    notesEl.innerHTML = '';
    app.notes.forEach(function (n) { notesEl.appendChild(W.note(n.kind, n.html)); });
  }
  app.renderNotes = renderNotes;

  function updateReadouts(s, i, ghost) {
    var R = s.rec, f = function (v, d) { return isFinite(v) ? v.toFixed(d) : '–'; };
    rd.t.v.textContent = f(R.t[i], 3);
    rd.x.v.textContent = f(R.x[i] * 1e3, 3);
    rd.v.v.textContent = f(R.v[i] * 1e3, 1);
    rd.a.v.textContent = f(R.a[i], 3);
    rd.ah.v.textContent = f(R.ahat[i], 3);
    rd.af.v.textContent = f(R.filt[i], 3);
    rd.xw.v.textContent = f(R.xw[i] * 1e3, 3);
    var mot = s.motorOn;
    rd.w.box.style.display = mot ? '' : 'none'; rd.th.box.style.display = mot ? '' : 'none';
    if (mot) { rd.w.v.textContent = f(R.w[i], 2); rd.th.v.textContent = f(R.th[i], 3); }
    rd.g.box.style.display = ghost !== null ? '' : 'none';
    if (ghost !== null) rd.g.v.textContent = f(ghost * 1e3, 3);
    var st = S.subsystem === 'motor' ? (R.lim[i] ? 'at end stop' : 'running') : (R.stuck[i] ? 'STUCK (static friction)' : (Math.abs(R.v[i]) < 1e-7 ? 'at rest' : 'sliding'));
    if (R.lim[i]) st = 'wall at END STOP';
    rd.st.v.textContent = st;
    rd.st.box.classList.toggle('warn', R.stuck[i] === 1 || R.lim[i] === 1);
  }

  /* ----------------------------------------------------------- controls */
  function sec(parent, title, id, open) {
    var d = el('details', { class: 'sec', id: id, open: open === false ? null : true });
    d.appendChild(el('summary', { html: title }));
    var body = el('div', { class: 'secbody' });
    d.appendChild(body); parent.appendChild(d);
    return body;
  }
  function reg(row, vis, dis) { row._vis = vis; row._dis = dis; ctrlRows.push(row); return row; }
  function isCart() { return S.subsystem === 'cart'; }
  function isEng() { return isCart() && S.engaged; }
  /* reason a cart-only control is unavailable ('' when it applies) */
  function notCart() {
    if (S.subsystem === 'motor') return 'The DC motor alone has no cart: friction and the cart parameters act on the cart. Select Cart (the DC motor can drive it as the actuator).';
    if (S.subsystem === 'sensor') return 'The sensor chain alone moves the cart with a prescribed acceleration: friction and the cart parameters do not apply. Select Cart to use them.';
    return '';
  }
  /* grey a whole section out (with its reason) while reasonFn() is non-empty */
  function secOff(body, reasonFn) {
    var d = body.parentNode, n = el('div', { class: 'stmt off-note' });
    body.insertBefore(n, body.firstChild);
    var r = reg(n, function () { return !!reasonFn(); });
    r._show = function () { var why = reasonFn(); n.textContent = why; d.classList.toggle('sec-off', !!why); d.querySelector('summary').title = why; };
    return r;
  }
  function isDC() { return isEng() && /^dc/.test(S.actuator); }
  function isPresc() { return isEng() && !/^dc/.test(S.actuator); }
  function setP(k) { return function (v) { S.p[k] = v; if (S.p.sources) S.p.sources[k] = 'manual'; app.changed(); }; }
  function srcP(k) { return function () { return S.p.sources ? S.p.sources[k] : 'preset'; }; }
  function rstP(k) { return function () { var q = presetParams(S.preset); S.p[k] = q[k]; if (S.p.sources) S.p.sources[k] = q.sources[k]; app.changed(); }; }

  function buildControls(side) {
    ctrlRows = [];
    var b = sec(side, 'Subsystem', 'c-subsystem');
    reg(W.segRow(b, { options: [['cart', 'Cart', 'Cart (mass-spring-damper) with the actuator'], ['motor', 'DC motor', 'The DC motor on its own (brief §6)'], ['sensor', 'Sensor chain', 'Virtual accelerometer + RC filter on its own']],
      get: function () { return S.subsystem; }, set: function (v) { S.subsystem = v; app.changed(); } }));
    reg(W.segRow(b, { label: 'Coupling', options: [['1', 'Engaged', 'The wall follows the actuator'], ['0', 'Disengaged', 'Wall locked: free response']],
      get: function () { return S.engaged ? '1' : '0'; }, set: function (v) { S.engaged = v === '1'; app.changed(); } }), null,
      function () { return isCart() ? '' : 'Coupling applies to the cart subsystem only'; });
    reg(W.selectRow(b, { label: 'Actuator', options: [['stepper', 'Stepper: prescribed x_w (the rig)'], ['dc_open', 'DC motor, open loop (no load feedback)'], ['dc_load', 'DC motor with load feedback'], ['ideal', 'Ideal displacement input (textbook)']],
      get: function () { return S.actuator; }, set: function (v) { S.actuator = v; app.changed(); },
      tip: 'Brief §6: the engaged model m ẍ + c ẋ + k x = k_c (y_m − x) assumes y_m prescribed' }), null,
      function () { return isEng() ? '' : (isCart() ? 'Engage the wall to choose an actuator' : 'Actuators drive the cart subsystem'); });
    var stmt = reg(el('div', { class: 'stmt', id: 'act-stmt' }), isEng);
    b.appendChild(stmt);
    stmt._show = function () {
      var t = { stepper: '<b>Prescribed displacement</b>: x_w(t) follows the commanded trajectory (true while the stepper\'s torque suffices).',
                ideal: '<b>Prescribed displacement</b> (textbook): x_w(t) is exactly the input, no limits.',
                dc_open: '<b>Prescribed from the motor angle</b>, no load feedback: x_w = r_p θ.',
                dc_load: '<b>Includes load feedback</b>: the spring force k₁(x_w − x) acts back on the motor through the pulley.' };
      stmt.innerHTML = t[S.actuator] || '';
    };

    b = sec(side, 'Input', 'c-input');
    reg(W.segRow(b, { options: [['step', 'Step'], ['sine', 'Sine'], ['chirp', 'Chirp'], ['replay', 'Replay run', 'Replay a rig run\'s recorded x_cmd']],
      get: function () { return S.input.type; }, set: function (v) { S.input.type = v; app.changed(); } }), isPresc,
      null);
    var I = S.input;
    function inp(k) { return function () { return S.input[k]; }; }
    function sinp(k) { return function (v) { S.input[k] = v; app.changed(); }; }
    reg(W.numRow(b, { label: 'Start A', unit: 'mm', min: -35, max: 35, step: 0.1, get: inp('A_mm'), set: sinp('A_mm'), tip: 'Wall position before the step (travel ±35 mm about the true centre)' }), function () { return isPresc() && S.input.type === 'step'; });
    reg(W.numRow(b, { label: 'End B', unit: 'mm', min: -35, max: 35, step: 0.1, get: inp('B_mm'), set: sinp('B_mm') }), function () { return isPresc() && S.input.type === 'step'; });
    reg(W.toggleRow(b, { label: 'Ideal (instant) step', get: inp('ideal'), set: sinp('ideal'), tip: 'Textbook step: x_w jumps instantly' }), function () { return isPresc() && S.input.type === 'step'; },
      function () { return S.actuator === 'ideal' ? 'The ideal actuator always steps instantly' : ''; });
    reg(W.numRow(b, { label: 'Speed', unit: 'mm/s', min: 10, max: 1000, step: 1, get: inp('v'), set: sinp('v'), tip: 'Step speed limit 1000 mm/s (firmware)' }), function () { return isPresc() && S.input.type === 'step'; },
      function () { return S.input.ideal || S.actuator === 'ideal' ? 'Not used by an ideal step' : ''; });
    reg(W.numRow(b, { label: 'Acceleration', unit: 'mm/s²', min: 100, max: 15000, step: 10, get: inp('a'), set: sinp('a'), tip: 'Firmware limit 15000 mm/s² toward +x, 10000 toward −x (against the spring)' }), function () { return isPresc() && S.input.type === 'step'; },
      function () { return S.input.ideal || S.actuator === 'ideal' ? 'Not used by an ideal step' : ''; });
    reg(W.numRow(b, { label: 'Amplitude', unit: 'mm', min: 0.1, max: 10, step: 0.01, get: inp('amp_mm'), set: sinp('amp_mm'), tip: '1.1 mm near resonance on the rig (larger drives the cart too far)' }), function () { return isPresc() && (S.input.type === 'sine' || S.input.type === 'chirp'); });
    reg(W.numRow(b, { label: 'Frequency f', unit: 'Hz', min: 0.5, max: 20, step: 0.01, get: inp('f'), set: sinp('f') }), function () { return isPresc() && S.input.type === 'sine'; });
    reg(W.toggleRow(b, { label: 'Firmware ramped envelope', get: inp('envelope'), set: sinp('envelope'), tip: 'Raised-cosine ramp over SINE_RAMP_CYCLES' }), function () { return isPresc() && S.input.type === 'sine'; },
      function () { return S.actuator === 'ideal' ? 'The ideal input has no envelope' : ''; });
    reg(W.numRow(b, { label: 'f₀', unit: 'Hz', min: 0.5, max: 20, step: 0.1, get: inp('f0'), set: sinp('f0') }), function () { return isPresc() && S.input.type === 'chirp'; });
    reg(W.numRow(b, { label: 'f₁', unit: 'Hz', min: 0.5, max: 20, step: 0.1, get: inp('f1'), set: sinp('f1') }), function () { return isPresc() && S.input.type === 'chirp'; });
    reg(W.numRow(b, { label: 'Rate', unit: 'Hz/s', min: 0.05, max: 5, step: 0.01, get: inp('rate'), set: sinp('rate') }), function () { return isPresc() && S.input.type === 'chirp'; });
    reg(W.numRow(b, { label: 'Start time t₀', unit: 's', min: 0, max: 3, step: 0.01, get: inp('t0'), set: sinp('t0') }), function () { return isPresc() && S.input.type !== 'replay'; });
    reg(W.selectRow(b, { label: 'Rig run', options: function () { return app.allRuns().map(function (r) { return [r.id, runLabel(r)]; }); },
      get: inp('runId'), set: sinp('runId'), tip: 'The run\'s recorded x_cmd drives the model; its measured x moves the ghost cart' }), function () { return isPresc() && S.input.type === 'replay'; });
    reg(W.toggleRow(b, { label: 'Stepper rotor model', get: function () { return S.rotor.on; }, set: function (v) { S.rotor.on = v; app.changed(); },
      tip: 'J θ̈ + B θ̇ + K_h (θ − θ_cmd) = −T_load (illustrative NEMA 23 values)' }), function () { return isEng() && S.actuator === 'stepper'; });
    // disengaged
    reg(W.numRow(b, { label: 'Initial x₀', unit: 'mm', min: -35, max: 35, step: 0.01, get: function () { return S.ic.x0_mm; }, set: function (v) { S.ic.x0_mm = v; app.changed(); } }), function () { return isCart() && !S.engaged; });
    reg(W.numRow(b, { label: 'Initial v₀', unit: 'mm/s', min: -500, max: 500, step: 1, get: function () { return S.ic.v0_mm_s; }, set: function (v) { S.ic.v0_mm_s = v; app.changed(); } }), function () { return isCart() && !S.engaged; });
    var rel = reg(el('button', { class: 'btn small', text: 'x₀ from a rig release', title: 'First decay peak of an S4 step tail (measured)', onclick: function () { var x0 = app.rigRelease(); if (x0 !== null) { S.ic.x0_mm = +x0.toFixed(3); S.ic.v0_mm_s = 0; app.changed(); } } }), function () { return isCart() && !S.engaged; });
    b.appendChild(rel);
    // DC motor
    reg(W.segRow(b, { label: 'Voltage', options: [['step', 'Step'], ['sine', 'Sine']], get: function () { return S.voltage.type; }, set: function (v) { S.voltage.type = v; app.changed(); } }), function () { return S.subsystem === 'motor' || isDC(); });
    reg(W.numRow(b, { label: 'V₀', unit: 'V', min: -12, max: 12, step: 0.01, get: function () { return S.voltage.V0; }, set: function (v) { S.voltage.V0 = v; app.changed(); } }), function () { return S.subsystem === 'motor' || isDC(); });
    reg(W.numRow(b, { label: 'Voltage f', unit: 'Hz', min: 0.1, max: 50, step: 0.1, get: function () { return S.voltage.f; }, set: function (v) { S.voltage.f = v; app.changed(); } }), function () { return (S.subsystem === 'motor' || isDC()) && S.voltage.type === 'sine'; });
    reg(W.segRow(b, { label: 'Motor model', options: [['first', '1st order', 'τ_m ω̇ + ω = K_m V'], ['full', 'Full (L, R)', 'L di/dt + R i + K_b ω = V; J ω̇ + B ω = K_t i − T_load']],
      get: function () { return S.motorModel; }, set: function (v) { S.motorModel = v; app.changed(); } }), function () { return S.subsystem === 'motor' || isDC(); });
    // sensor-alone input
    reg(W.numRow(b, { label: 'Test accel. amplitude', unit: 'm/s²', min: 0.1, max: 50, step: 0.1, get: function () { return S.sensorInput.A; }, set: function (v) { S.sensorInput.A = v; app.changed(); } }), function () { return S.subsystem === 'sensor'; });
    reg(W.numRow(b, { label: 'Test frequency', unit: 'Hz', min: 0.5, max: 200, step: 0.1, log: true, get: function () { return S.sensorInput.f; }, set: function (v) { S.sensorInput.f = v; app.changed(); } }), function () { return S.subsystem === 'sensor'; });

    b = sec(side, 'Cart parameters', 'c-params');
    M.params.META.forEach(function (mt) {
      if (mt.key === 'Fc' || mt.key === 'FsRatio') return;
      reg(W.numRow(b, { label: mt.label, unit: mt.unit, min: mt.min, max: mt.max, step: mt.step, get: function () { return S.p[mt.key] || 0; }, set: setP(mt.key), source: srcP(mt.key), reset: rstP(mt.key),
        tip: (S.p.notes && S.p.notes[mt.key + '_kg']) || '' }), null, notCart);
    });
    var dc = el('div', { class: 'btnrow', id: 'damping-cases' });
    [['under', 'Underdamped', 'c as set (preset)'], ['crit', 'Critical', 'c = c_cr'], ['over', 'Overdamped', 'c = 2 c_cr']].forEach(function (q) {
      dc.appendChild(el('button', { class: 'btn small', text: q[1], title: q[2], onclick: function () { app.dampingCase(q[0]); } }));
    });
    dc._disable = function (why) { Array.prototype.forEach.call(dc.querySelectorAll('button'), function (q) { q.disabled = !!why; q.title = why || q.title; }); dc.classList.toggle('disabled', !!why); };
    b.appendChild(reg(dc, null, notCart));
    b.appendChild(el('div', { class: 'btnrow' }, [el('button', { class: 'btn small ghost', text: 'Reset all to preset', onclick: function () { app.applyPreset(S.preset); } })]));
    secOff(b, notCart);

    b = sec(side, 'Friction', 'c-friction');
    secOff(b, notCart);
    reg(W.toggleRow(b, { label: 'Friction ON', get: function () { return S.friction.on; }, set: function (v) { S.friction.on = v; app.changed(); } }), null, notCart);
    reg(W.selectRow(b, { label: 'Model', options: [['eqvisc', 'Equivalent viscous c_eq (required)'], ['coulomb', 'Coulomb with stiction'], ['smooth', 'Smooth Coulomb F_c tanh(ẋ/v_s)']],
      get: function () { return S.friction.mode === 'off' ? 'coulomb' : S.friction.mode; }, set: function (v) { S.friction.mode = v; app.changed(); } }), null,
      function () { return notCart() || (S.friction.on ? '' : 'Switch friction on first'); });
    reg(W.numRow(b, { label: 'Coulomb F<sub>c</sub>', unit: 'N', min: 0, max: 1, step: 0.001, get: function () { return S.p.Fc; }, set: setP('Fc'), source: srcP('Fc'), reset: rstP('Fc') }), null,
      function () { return notCart() || (S.friction.on ? '' : 'Switch friction on to use F_c'); });
    reg(W.numRow(b, { label: 'Static/kinetic F<sub>s</sub>/F<sub>c</sub>', unit: '–', min: 1, max: 2, step: 0.01, get: function () { return S.p.FsRatio; }, set: setP('FsRatio'), source: srcP('FsRatio'), reset: rstP('FsRatio') }), function () { return S.friction.mode === 'coulomb'; },
      function () { return notCart() || (S.friction.on ? '' : 'Switch friction on first'); });
    reg(W.numRow(b, { label: 'Reference amplitude X', unit: 'mm', min: 0.1, max: 35, step: 0.1, get: function () { return S.friction.XRef_mm; }, set: function (v) { S.friction.XRef_mm = v; app.changed(); },
      tip: 'c_eq = c + 4F_c/(π ω X) is amplitude dependent: X is the response amplitude it is averaged over' }), function () { return S.friction.mode === 'eqvisc'; },
      function () { return notCart() || (S.friction.on ? '' : 'Switch friction on first'); });

    b = sec(side, 'Virtual sensor & RC filter', 'c-sensor', false);
    b.appendChild(el('div', { class: 'stmt', html: '<i>Simulated sensor-model parameters, not the rig\'s hardware.</i>' }));
    reg(W.numRow(b, { label: 'Accelerometer f<sub>a</sub>', unit: 'Hz', min: 5, max: 1000, log: true, get: function () { return S.sens.fa; }, set: function (v) { S.sens.fa = v; app.changed(); }, source: function () { return 'simulated'; }, reset: function () { S.sens.fa = M.sensors.DEFAULT.fa; app.changed(); } }));
    reg(W.numRow(b, { label: 'Accelerometer ζ<sub>a</sub>', unit: '–', min: 0.05, max: 2, step: 0.01, get: function () { return S.sens.zetaA; }, set: function (v) { S.sens.zetaA = v; app.changed(); }, source: function () { return 'simulated'; }, reset: function () { S.sens.zetaA = M.sensors.DEFAULT.zetaA; app.changed(); } }));
    reg(W.toggleRow(b, { label: 'RC filter on', get: function () { return S.filterOn; }, set: function (v) { S.filterOn = v; app.changed(); } }));
    reg(W.numRow(b, { label: 'R', unit: 'kΩ', scale: 1e-3, min: 0.1, max: 1000, log: true, get: function () { return S.sens.R; }, set: function (v) { S.sens.R = v; app.changed(); }, source: function () { return 'simulated'; }, reset: function () { S.sens.R = M.sensors.DEFAULT.R; app.changed(); } }), null,
      function () { return S.filterOn ? '' : 'Switch the RC filter on first'; });
    reg(W.numRow(b, { label: 'C', unit: 'µF', scale: 1e6, min: 0.01, max: 100, log: true, get: function () { return S.sens.C; }, set: function (v) { S.sens.C = v; app.changed(); }, source: function () { return 'simulated'; }, reset: function () { S.sens.C = M.sensors.DEFAULT.C; app.changed(); } }), null,
      function () { return S.filterOn ? '' : 'Switch the RC filter on first'; });
    var fcr = reg(el('div', { class: 'stmt mono', id: 'fc-readout' }));
    b.appendChild(fcr);
    fcr._show = function () { fcr.innerHTML = 'f<sub>c</sub> = 1/(2πRC) = ' + (1 / (2 * Math.PI * S.sens.R * S.sens.C)).toFixed(2) + ' Hz · τ<sub>f</sub> = ' + (S.sens.R * S.sens.C * 1e3).toFixed(2) + ' ms'; };

    b = sec(side, 'DC motor parameters <span class="badge b-illustrative">illustrative</span>', 'c-motor', false);
    b.appendChild(el('div', { class: 'stmt', html: '<i>Illustrative course DC-motor values. OMTP has no DC motor (it uses a stepper).</i>' }));
    [['R', 'Armature R', 'Ω', 0.1, 20, 1], ['L', 'Inductance L', 'mH', 0.01, 10, 1e3], ['Kt', 'Torque const. K<sub>t</sub>', 'N·m/A', 0.005, 0.5, 1], ['Kb', 'Back-emf K<sub>b</sub>', 'V·s/rad', 0.005, 0.5, 1],
     ['J', 'Rotor inertia J', 'kg·m²', 1e-6, 1e-3, 1], ['B', 'Viscous B', 'N·m·s/rad', 1e-7, 1e-3, 1]].forEach(function (q) {
      reg(W.numRow(b, { label: q[1], unit: q[2], min: q[3], max: q[4], log: true, scale: q[5], get: function () { return S.motor[q[0]]; }, set: function (v) { S.motor[q[0]] = v; app.changed(); },
        source: function () { return 'illustrative'; }, reset: function () { S.motor[q[0]] = M.dcmotor.DEFAULT[q[0]]; app.changed(); } }), null,
        function () { return q[0] === 'L' && S.motorModel !== 'full' ? 'L is used by the full electrical model only' : ''; });
    });
    var kmr = reg(el('div', { class: 'stmt mono', id: 'km-readout' }));
    b.appendChild(kmr);
    kmr._show = function () { var fo = M.dcmotor.firstOrder(S.motor); kmr.innerHTML = 'K<sub>m</sub> = ' + fo.Km.toFixed(3) + ' rad/s/V · τ<sub>m</sub> = ' + (fo.tau * 1e3).toFixed(2) + ' ms · τ<sub>e</sub> = L/R = ' + (fo.tauE * 1e3).toFixed(3) + ' ms'; };

    b = sec(side, 'Record', 'c-record');
    reg(W.toggleRow(b, { label: 'Auto length', get: function () { return S.T.auto; }, set: function (v) { S.T.auto = v; if (!v) S.T.value = +app.T().toFixed(2); app.changed(); } }));
    reg(W.numRow(b, { label: 'Length T', unit: 's', min: 0.5, max: 120, step: 0.1, get: function () { return app.T(); }, set: function (v) { S.T.value = v; S.T.auto = false; app.changed(); } }), null,
      function () { return S.T.auto ? 'Untick "Auto length" to set T' : ''; });
    var runb = el('button', { class: 'btn primary', id: 'btn-run', text: '▶ Run (compute record)', title: 'Integrate the whole record with RK4 and redraw every plot (also automatic on every change)',
      onclick: function () { app.compute(); app.play(true); } });
    b.appendChild(runb);
    var info = reg(el('div', { class: 'stmt mono', id: 'compute-info' }));
    b.appendChild(info);
    info._show = function () { if (app.recSim) info.innerHTML = 'RK4 h = ' + (app.recSim.h * 1e3).toFixed(4) + ' ms (' + app.recSim.nInner + ' per 1 ms sample) · ' + (app.computeMs || 0).toFixed(0) + ' ms to compute'; };

    b = sec(side, 'Readouts (derived, live)', 'c-derived');
    derivedEl = el('div', { class: 'derived', id: 'derived' });
    b.appendChild(derivedEl);
  }

  function refreshControls() {
    ctrlRows.forEach(function (r) {
      var vis = r._vis ? r._vis() : true;
      r.style.display = vis ? '' : 'none';
      if (r._dis && r._disable) r._disable(r._dis());
      if (r._show) r._show();
    });
    var ps = document.getElementById('preset'); if (ps) ps.value = S.preset;
    var sp = document.getElementById('speed'); if (sp) sp.value = S.view.speed;
    var ex = document.getElementById('exag'); if (ex) ex.value = S.view.exag;
  }
  app.refreshControls = refreshControls;

  function updateDerived() {
    if (!derivedEl) return;
    var d = M.params.derived(S.p), K = M.cart.constants(S.p, app.frictionSpec()), fo = M.dcmotor.firstOrder(S.motor);
    var rows = [['m', d.m, 'kg', 4], ['k = k₁+k₂', d.k, 'N/m', 2], ['ω<sub>n</sub>', d.wn, 'rad/s', 3], ['f<sub>n</sub>', d.fn, 'Hz', 3], ['ζ', d.zeta, '–', 4],
                ['c<sub>cr</sub>', d.c_cr, 'N·s/m', 3], ['G₀ = k₁/k', d.G0, '–', 4], ['ω<sub>d</sub>', d.wd, 'rad/s', 3], ['Q = 1/(2ζ)', d.Q, '–', 1],
                ['dead band ±F<sub>s</sub>/k', S.friction.on ? d.deadBand * 1e3 : 0, 'mm', 3]];
    if (S.friction.on && S.friction.mode === 'eqvisc') rows.push(['c<sub>eq</sub>', K.c, 'N·s/m', 4], ['ζ<sub>eq</sub>', K.c / d.c_cr, '–', 4]);
    if (S.subsystem === 'motor' || isDC()) rows.push(['K<sub>m</sub>', fo.Km, 'rad/s/V', 3], ['τ<sub>m</sub>', fo.tau * 1e3, 'ms', 2]);
    if (S.rotor.on && isEng() && S.actuator === 'stepper') { var ri = M.stepper.rotorInfo(S.rotor); rows.push(['rotor f<sub>r</sub>', ri.fr, 'Hz', 1]); }
    derivedEl.innerHTML = rows.map(function (r) {
      var v = r[1], s = (v === null || v === undefined || !isFinite(v)) ? (v === Infinity ? '∞' : '–') : v.toFixed(r[3]);
      return '<div class="dr"><span class="dl">' + r[0] + '</span><span class="dv">' + s + '</span><span class="du">' + r[2] + '</span></div>';
    }).join('');
  }
  app.updateDerived = updateDerived;

  function runLabel(r) {
    var m = r.meta || {}, p = m.params || {};
    var what = r.kind === 'step' ? (p.A_mm || 0) + '→' + (p.B_mm || '?') + ' mm' : (r.kind === 'sweep' ? 'sweep ' + (p.amp_mm || '') + ' mm' : r.kind);
    return (r.session || '') + ' · ' + what + ' · ' + (m.created || r.id).replace('T', ' ').slice(5, 16) + (r.packed ? '' : ' (imported)');
  }
  app.runLabel = runLabel;

  /* ------------------------------------------------------------ actions */
  app.applyPreset = function (key) {
    S.preset = key; S.p = presetParams(key);
    app.changed();
  };
  app.dampingCase = function (which) {
    var q = presetParams(S.preset), d = M.params.derived(S.p);
    if (which === 'under') { S.p.c = q.c; S.p.sources.c = q.sources.c; }
    else { S.p.c = (which === 'crit' ? 1 : 2) * d.c_cr; S.p.sources.c = 'manual'; S.friction.on = false; }
    app.changed();
  };
  app.rigRelease = function () {
    var r = app.runs.filter(function (q) { return q.session === 'S4' && q.kind === 'step'; })[0];
    if (!r) return null;
    var n = r.t.length, stop = 0;
    for (var i = n - 1; i > 0; i--) if (Math.abs(r.xcmd[i] - r.xcmd[n - 1]) > 1e-3) { stop = i + 1; break; }
    var t = [], x = [];
    for (i = stop; i < n; i++) { t.push(r.t[i]); x.push(r.x[i] * 1e-3); }
    var d = M.identify.decay(t, x, 0, {});
    if (!d.peaksPos || !d.peaksPos.v.length) return null;
    return d.peaksPos.v[0] * 1e3;
  };

  /* ------------------------------------------------------------ scenarios (W-U7) */
  var SCEN = {
    under: { label: 'Ideal underdamped (free)', apply: function (s) { s.subsystem = 'cart'; s.engaged = false; s.friction.on = false; s.ic.x0_mm = 10; s.p.c = Math.max(s.p.c, 0.05 * M.params.derived(s.p).c_cr); s.tab = 0; } },
    crit: { label: 'Critically damped (free)', apply: function (s) { s.subsystem = 'cart'; s.engaged = false; s.friction.on = false; s.ic.x0_mm = 10; s.p.c = M.params.derived(s.p).c_cr; s.tab = 0; } },
    over: { label: 'Overdamped (free)', apply: function (s) { s.subsystem = 'cart'; s.engaged = false; s.friction.on = false; s.ic.x0_mm = 10; s.p.c = 2 * M.params.derived(s.p).c_cr; s.tab = 0; } },
    rig: { label: 'Rig, friction on (30 mm step)', apply: function (s) { s.subsystem = 'cart'; s.engaged = true; s.actuator = 'stepper'; s.input.type = 'step'; s.input.A_mm = 0; s.input.B_mm = 30; s.friction.on = true; s.friction.mode = 'coulomb'; s.tab = 1; } },
    sweep: { label: 'Rig, 1.1 mm sine at 5.5 Hz', apply: function (s) { s.subsystem = 'cart'; s.engaged = true; s.actuator = 'stepper'; s.input.type = 'sine'; s.input.amp_mm = 1.1; s.input.f = 5.5; s.friction.on = true; s.friction.mode = 'coulomb'; s.view.exag = 10; s.tab = 2; } },
    replay: { label: 'Replay an S4 rig step (ghost cart)', apply: function (s) { s.subsystem = 'cart'; s.engaged = true; s.actuator = 'stepper'; s.input.type = 'replay'; s.friction.on = true; s.friction.mode = 'coulomb'; s.tab = 4; } },
    runaway: { label: 'DC motor runaway (open loop)', apply: function (s) { s.subsystem = 'cart'; s.engaged = true; s.actuator = 'dc_open'; s.voltage.type = 'step'; s.voltage.V0 = 0.5; s.friction.on = false; s.tab = 1; } },
    loadfb: { label: 'DC motor with load feedback (stalls)', apply: function (s) { s.subsystem = 'cart'; s.engaged = true; s.actuator = 'dc_load'; s.voltage.type = 'step'; s.voltage.V0 = 0.5; s.friction.on = false; s.tab = 1; } },
    misssteps: { label: 'Stepper −35 mm at 15000 mm/s² (torque check)', apply: function (s) { s.subsystem = 'cart'; s.engaged = true; s.actuator = 'stepper'; s.input.type = 'step'; s.input.A_mm = 0; s.input.B_mm = -35; s.input.a = 15000; s.tab = 1; } }
  };
  app.SCEN = SCEN;
  app.applyScenario = function (k) {
    var s = defaults(); s.preset = S.preset; s.p = presetParams(S.preset); s.theme = S.theme;
    SCEN[k].apply(s);
    if (k === 'misssteps') { app.L = M.stepper.limits(Object.assign({}, D.firmware_config, { STEP_MAX_ACCEL_NEG_MM_S2: 15000 })); }
    else app.L = M.stepper.limits(D.firmware_config || {});
    app.setState(s);
    if (k === 'misssteps') app.notes.unshift({ kind: 'info', html: 'Scenario: the firmware\'s −x clamp (10000 mm/s²) is lifted to 15000 mm/s² to show the torque check predicting the missed steps seen on the rig. Pick another scenario to restore it.' }), renderNotes();
  };
  app.setState = function (s) {
    Object.keys(s).forEach(function (k) { S[k] = s[k]; });
    refreshControls(); app.compute(); app.showTab(S.tab || 0); applyTheme(); live.playing = true; transportShow();
  };
  function saveScenario() {
    var s = JSON.parse(JSON.stringify(S));
    s.schema = 'omtp.webtwin.scenario/1'; s.saved = new Date().toISOString();
    OMTP.ui.plots.download(new Blob([JSON.stringify(s, null, 2)], { type: 'application/json' }), 'OMTP_scenario.json');
  }
  function loadScenarioFile() {
    var f = el('input', { type: 'file', accept: '.json,application/json' });
    f.addEventListener('change', function () {
      var file = f.files[0]; if (!file) return;
      var rd2 = new FileReader();
      rd2.onload = function () {
        try {
          var s = JSON.parse(rd2.result), d = defaults();
          Object.keys(d).forEach(function (k) { if (s[k] !== undefined) d[k] = (typeof d[k] === 'object' && d[k] && !Array.isArray(d[k])) ? Object.assign(d[k], s[k]) : s[k]; });
          app.setState(d);
          app.notes.unshift({ kind: 'info', html: 'Loaded scenario <b>' + OMTP.ui.plots.esc(file.name) + '</b>.' }); renderNotes();
        } catch (e) { app.notes.unshift({ kind: 'warn', html: 'Could not read the scenario file: ' + OMTP.ui.plots.esc(e.message) }); renderNotes(); }
      };
      rd2.readAsText(file);
    });
    f.click();
  }

  /* --------------------------------------------------------------- theme */
  function applyTheme() {
    var t = S.theme === 'auto' ? (window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light') : S.theme;
    document.documentElement.setAttribute('data-theme', t);
    var b = document.getElementById('btn-theme'); if (b) b.title = 'Theme: ' + (S.theme === 'auto' ? 'follows the system (' + t + ')' : t) + ' - click to change';
    if (anim) anim.refreshColors();
    OMTP.ui.plots.redrawAll(); drawFrame(true);
  }
  function cycleTheme() { S.theme = S.theme === 'auto' ? 'light' : S.theme === 'light' ? 'dark' : 'auto'; applyTheme(); }
  app.setTheme = function (t) { S.theme = t; applyTheme(); };
  if (window.matchMedia) { try { matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function () { if (S.theme === 'auto') applyTheme(); }); } catch (e) { /* old Safari */ } }

  /* --------------------------------------------------------------- export (W-R3) */
  function exportView() {
    var t = app.tabs[S.tab], plots = OMTP.ui.plots.all.filter(function (p) { return p.el.isConnected && t.pane.contains(p.el) && p.el.offsetParent !== null; });
    var k = 0;
    plots.forEach(function (p) { setTimeout(function () { p.exportPNG(); }, 250 * k++); });
    setTimeout(function () {
      if (app.validationCSV) OMTP.ui.plots.download(new Blob([app.validationCSV()], { type: 'text/csv' }), 'OMTP_validation_table.csv');
    }, 250 * k);
    app.notes.unshift({ kind: 'info', html: 'Exported ' + plots.length + ' plot(s) from "' + t.label + '" as PNG and the validation table as CSV (check your downloads).' });
    renderNotes();
  }
  app.exportView = exportView;

  /* --------------------------------------------------------------- about (W-R1) */
  function about() {
    var ps = D.param_set || {}, nr = app.runs.length;
    var html = '<h2>OMTP Digital Twin</h2>' +
      '<p>A model and viewer of the Oscillatory Motion Test Platform for the MSE 281 OSCAR Digital Twin brief. It runs entirely in this file: no installation, no network, and it never talks to the rig.</p>' +
      '<p><b>Team:</b> [Name 1] · [Name 2] · [Name 3] · [Name 4]</p>' +
      '<h3>How to use it</h3><ul><li>Pick a <b>subsystem</b>, <b>coupling</b>, <b>actuator</b> and <b>input</b> on the left; every change re-integrates the model (RK4) and the animation runs the same integrator live.</li>' +
      '<li>Tabs follow the brief\'s checkpoints: 1 Unpowered · 2 Actuator &amp; coupling · 3 Frequency · 4 Friction &amp; sensors · 5 Rig data &amp; validation · ƒ Equations.</li>' +
      '<li>Plots: hover for values, drag to zoom, double-click to reset, click legend items to hide, PNG/CSV buttons to export.</li>' +
      '<li>Keys: Space play/pause · R reset · ← → scrub when paused · 1–6 tabs. <b>? Tour</b> walks through the rubric.</li></ul>' +
      '<h3>Line conventions</h3><p><span class="sw sw-sim"></span> simulated &nbsp; <span class="sw sw-meas"></span> measured (rig) &nbsp; <span class="sw sw-theory"></span> theory / estimate (dashed) &nbsp; <span class="sw sw-sensor"></span> virtual sensor &nbsp; <span class="sw sw-filtered"></span> filtered</p>' +
      '<h3>Data provenance</h3><ul><li>Parameter set: <code>' + (D.param_set_file || '–') + '</code> (' + (ps.name || '') + ', modified ' + (ps.modified || ps.created || '') + ', sha256 ' + String(D.param_set_sha256 || '').slice(0, 12) + '…)</li>' +
      '<li>' + nr + ' rig runs from <code>data/runs/</code>, packed ' + (D.packed || '') + ' by <code>build/pack_data.py</code> (each run keeps its file name, kind, tags, sensor mode, firmware version, CPI and phase delay: tab 5).</li>' +
      '<li>Rig limits from <code>' + (D.firmware_config_source || 'config.h') + '</code>: travel ±' + (app.L.travel * 1e3) + ' mm, step ≤ ' + (app.L.vStep * 1e3) + ' mm/s, ' + (app.L.aStep * 1e3) + ' mm/s² (+x) / ' + (app.L.aStepNeg * 1e3) + ' mm/s² (−x).</li>' +
      '<li>The OMTP moving mass (0.228 kg) is an <b>estimate</b> from parts. DC-motor, accelerometer, RC and stepper-torque values are <b>illustrative</b> / simulated.</li></ul>' +
      '<h3>Verification</h3><p>The models are ports of the team\'s Python twin (<code>host/omtp/twin</code>), which is the reference: <code>tests/tests.html</code> checks this file\'s RK4, FRFs, pointwise identification, RC filter and replay against golden vectors exported from Python.</p>' +
      '<p class="dim">Supported browsers: current Chrome, Edge, Firefox and Safari. Build: ' + (OMTP.buildInfo || 'source') + '.</p>';
    modal(html);
  }
  function modal(html) {
    var bg = el('div', { class: 'modal-bg', onclick: function (e) { if (e.target === bg) bg.remove(); } });
    var box = el('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true' });
    box.innerHTML = html;
    box.appendChild(el('button', { class: 'btn primary', text: 'Close', onclick: function () { bg.remove(); } }));
    bg.appendChild(box); document.body.appendChild(bg);
  }
  app.modal = modal; app.about = about;

  /* --------------------------------------------------------------- keyboard (W-U8) */
  document.addEventListener('keydown', function (e) {
    var tag = (e.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'select' || tag === 'textarea' || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === ' ') { e.preventDefault(); app.play(); }
    else if (e.key === 'r' || e.key === 'R') app.reset();
    else if ((e.key === 'ArrowLeft' || e.key === 'ArrowRight') && !live.playing) { e.preventDefault(); app.seek(live.t + (e.key === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 0.1 : 0.01)); }
    else if (/^[1-6]$/.test(e.key) && app.tabs[+e.key - 1]) app.showTab(+e.key - 1);
    else if (e.key === 'Escape') { var m = document.querySelector('.modal-bg'); if (m) m.remove(); if (OMTP.ui.tour) OMTP.ui.tour.stop(); }
  });

  /* --------------------------------------------------------------- boot */
  function parseHash() {
    var h = {}; (location.hash || '').replace(/^#/, '').split('&').forEach(function (kv) { if (!kv) return; var p = kv.split('='); h[decodeURIComponent(p[0])] = decodeURIComponent(p[1] || ''); });
    return h;
  }
  function boot() {
    if (window.OMTP_OLD) return;
    var h = parseHash();
    if (h.theme) S.theme = h.theme;
    build();
    applyTheme();
    if (h.scenario && SCEN[h.scenario]) app.applyScenario(h.scenario);
    else { refreshControls(); app.compute(); }
    app.showTab(h.tab ? Math.max(0, Math.min(app.tabs.length - 1, +h.tab - 1)) : (S.tab || 0));
    if (h.paused) { app.play(false); app.seek(h.t ? +h.t : 0); }
    if (h.speed) S.view.speed = +h.speed;
    refreshControls();
    requestAnimationFrame(frame);
    app.ready = true;
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
