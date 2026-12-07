/* =============================================================================
 * tests/test_suite.js - the web twin's model checked against the Python twin's golden
 * vectors and against analytic results (OMTP-WEBTWIN-REQ §12, W-T1 to W-T6).
 * Runs in tests.html (open it from disk); results in window.OMTP_TEST_RESULTS.
 * ============================================================================= */
(function () {
  'use strict';
  var M = window.OMTP.model, G = window.OMTP_GOLDEN, D = window.OMTP.data, results = [];

  function test(id, name, fn) {
    var t0 = performance.now(), r;
    try { r = fn(); } catch (e) { r = { pass: false, detail: 'exception: ' + e.message }; }
    r.id = id; r.name = name; r.ms = performance.now() - t0;
    results.push(r);
  }
  function maxAbs(a, b) { var m = 0; for (var i = 0; i < a.length; i++) m = Math.max(m, Math.abs(a[i] - b[i])); return m; }
  function maxOf(a) { var m = 0; for (var i = 0; i < a.length; i++) m = Math.max(m, Math.abs(a[i])); return m; }
  function grid(n, dt) { var t = new Float64Array(n); for (var i = 0; i < n; i++) t[i] = i * dt; return t; }
  function K(c, friction) {
    var p = c.params;
    return { m: p.m, k1: p.k1, k: p.k, c: p.c, Fc: friction === 'none' ? 0 : p.Fc, Fs: p.Fs, mode: friction === 'none' ? 'off' : friction, vs: 1e-3 };
  }

  /* W-T1: golden time responses from host/omtp/twin solvers.rk4 */
  G.cases.forEach(function (c) {
    var lin = c.friction === 'none';
    test('W-T1', 'golden ' + c.name + (lin ? ' (≤ 1e-6 relative)' : ' (≤ 1e-3 mm)'), function () {
      var t = grid(c.n, c.dt), r = M.solvers.cartRK4(t, c.u, K(c, c.friction), c.x0, c.v0, c.nsub);
      var err = maxAbs(r.x, c.x), rel = err / maxOf(c.x);
      var pass = lin ? rel <= 1e-6 : err <= 1e-6;
      return { pass: pass, detail: 'max |Δx| = ' + (err * 1e3).toExponential(3) + ' mm (' + rel.toExponential(2) + ' of the peak)' };
    });
  });
  test('W-T1', 'trapezoid trajectory matches the golden x_w (firmware ramp)', function () {
    var c = G.cases.filter(function (q) { return q.name === 'linear_step_trapezoid'; })[0];
    var tr = M.stepper.trapezoid(0, 0.030, 1.0, 15.0, 0.5, null), m = 0;
    for (var i = 0; i < c.n; i++) m = Math.max(m, Math.abs(tr.f(i * c.dt) - c.u[i]));
    return { pass: m < 1e-12, detail: 'max |Δx_w| = ' + m.toExponential(2) + ' m' };
  });

  /* W-T2: RK4 against the closed-form linear solution over 10 s */
  test('W-T2', 'RK4 vs analytic linear free response over 10 s (≤ 1e-6 relative)', function () {
    var p = G.plant, n = 10001, t = grid(n, 1e-3), u = new Float64Array(n);
    var Kc = { m: p.m, k1: p.k1, k: p.k, c: p.c, Fc: 0, Fs: 0, mode: 'off' };
    var r = M.solvers.cartRK4(t, u, Kc, 0.01, 0, 4), a = M.solvers.freeAnalytic(t, p.m, p.k, p.c, 0.01, 0);
    var err = maxAbs(r.x, a), rel = err / 0.01;
    return { pass: rel <= 1e-6, detail: 'max |Δx| = ' + (err * 1e3).toExponential(3) + ' mm, relative ' + rel.toExponential(2) + ' (h = 0.25 ms)' };
  });
  test('W-T2', 'exact ZOH (check) vs analytic over 10 s', function () {
    var p = G.plant, n = 10001, t = grid(n, 1e-3), u = new Float64Array(n);
    var x = M.solvers.cartExact(t, u, { m: p.m, k1: p.k1, k: p.k, c: p.c }, 0.01, 0, 4), a = M.solvers.freeAnalytic(t, p.m, p.k, p.c, 0.01, 0);
    var rel = maxAbs(x, a) / 0.01;
    return { pass: rel <= 1e-9, detail: 'relative ' + rel.toExponential(2) };
  });

  /* W-T3: analytic FRF values */
  ['cart', 'motorSpeed', 'motorAngle', 'accel', 'rc'].forEach(function (name) {
    test('W-T3', 'FRF ' + name + ' vs Python/numpy (≤ 1e-9 relative)', function () {
      var F = G.frf, p = { m_cart: G.plant.m, k1: G.plant.k1, k2: G.plant.k2, c: G.plant.c }, motor = { Km: F.Km, tau: F.tau };
      var sys = M.frf.subsystem(name, p, motor, F.sens), b = M.frf.bode(sys, F.f), H = F.H[name], m = 0;
      for (var i = 0; i < F.f.length; i++) m = Math.max(m, Math.hypot(b.re[i] - H.re[i], b.im[i] - H.im[i]) / H.mag[i]);
      return { pass: m <= 1e-9, detail: 'max relative |ΔH| = ' + m.toExponential(2) };
    });
  });
  test('W-T3', 'DC motor K_m, τ_m from the full constants', function () {
    var fo = M.dcmotor.firstOrder(G.frf.motor), e = Math.max(Math.abs(fo.Km / G.frf.Km - 1), Math.abs(fo.tau / G.frf.tau - 1));
    return { pass: e < 1e-12, detail: 'K_m = ' + fo.Km.toFixed(4) + ' rad/s/V, τ_m = ' + (fo.tau * 1e3).toFixed(3) + ' ms' };
  });
  test('W-T3', 'cart poles vs Python', function () {
    var p = G.plant, pl = M.frf.poles({ den: [p.m, p.c, p.k] }), py = G.frf.cart_poles, m = 0;
    pl.forEach(function (q, i) { m = Math.max(m, Math.hypot(q.re - py[i].re_rad_s, Math.abs(q.im) - Math.abs(py[i].im_rad_s))); });
    return { pass: m < 1e-9, detail: 'max |Δs| = ' + m.toExponential(2) + ' rad/s' };
  });

  /* W-T4: pointwise zeta / wn on the ideal model */
  test('W-T4', 'pointwise ζ, ω_n return the true values wherever 1 − cos φ/M > 0', function () {
    var p = { m_cart: G.plant.m, k1: G.plant.k1, k2: G.plant.k2, c: G.plant.c }, sys = M.frf.subsystem('cart', p), f = M.frf.logspace(0.2, 50, 60), b = M.frf.bode(sys, f);
    var wn = Math.sqrt(G.plant.k / G.plant.m), z = G.plant.c / (2 * Math.sqrt(G.plant.k * G.plant.m)), worst = 0, valid = 0, invalid = 0;
    f.forEach(function (fq, i) {
      var r = M.frf.pointwise(fq, b.mag[i], b.phaseDeg[i], sys.G0, 0);
      if (r.status === 'ok') { valid++; worst = Math.max(worst, Math.abs(r.wn / wn - 1), Math.abs(r.zeta / z - 1)); } else invalid++;
    });
    return { pass: worst < 1e-6 && valid > 30, detail: valid + ' valid points, max relative error ' + worst.toExponential(2) + (invalid ? '; ' + invalid + ' reported "not valid here"' : '') };
  });
  test('W-T4', 'pointwise matches Python frf.pointwise', function () {
    var p = { m_cart: G.plant.m, k1: G.plant.k1, k2: G.plant.k2, c: G.plant.c }, sys = M.frf.subsystem('cart', p), m = 0, agree = true;
    G.pointwise.forEach(function (q) {
      var b = M.frf.bode(sys, [q.f_Hz]), r = M.frf.pointwise(q.f_Hz, b.mag[0], b.phaseDeg[0], sys.G0, 0);
      if ((r.status === 'ok') !== (q.status === 'ok')) agree = false;
      if (r.status === 'ok' && q.status === 'ok') m = Math.max(m, Math.abs(r.wn / q.wn_rad_s - 1), Math.abs(r.zeta / q.zeta - 1));
    });
    return { pass: agree && m < 1e-8, detail: 'max relative difference ' + m.toExponential(2) + (agree ? '' : ' - validity differs') };
  });

  /* W-T5: RC filter at f_c */
  test('W-T5', 'RC filter at f_c: −3.01 dB and −45°', function () {
    var S = { R: 10e3, C: 1e-6 }, fc = 1 / (2 * Math.PI * S.R * S.C), b = M.frf.bode(M.frf.subsystem('rc', {}, null, S), [fc]);
    var ok = Math.abs(b.dB[0] + 3.0103) < 1e-3 && Math.abs(b.phaseDeg[0] + 45) < 1e-9;
    return { pass: ok, detail: b.dB[0].toFixed(4) + ' dB, ' + b.phaseDeg[0].toFixed(6) + '° at f_c = ' + fc.toFixed(3) + ' Hz' };
  });
  test('W-T5', 'RC filter by RK4 (time domain): sine at f_c attenuated to 1/√2', function () {
    var S = { R: 10e3, C: 1e-6 }, fc = 1 / (2 * Math.PI * S.R * S.C), n = 4001, t = grid(n, 2.5e-4), y = new Float64Array(n);
    for (var i = 0; i < n; i++) y[i] = Math.sin(2 * Math.PI * fc * t[i]);
    var o = M.sensors.rcFilter(t, y, S), tt = [], yy = [];
    for (i = 2000; i < n; i++) { tt.push(t[i]); yy.push(o[i]); }
    var fit = M.frf.sineFit(tt, yy, fc);
    return { pass: Math.abs(fit.amp - Math.SQRT1_2) < 1e-3, detail: 'amplitude ' + fit.amp.toFixed(5) + ' (1/√2 = 0.70711)' };
  });

  /* W-T6: replay through M2 vs the Python twin's R^2 for the same runs and parameters */
  if (D && D.runs && D.python) {
    var set = M.params.fromPythonSet(D.param_set, 'nominal');
    D.runs.forEach(function (r) {
      var py = D.python.replay[r.id];
      if (!py || !py.levels.M2 || !py.levels.M2.time || py.levels.M2.time.r2 === null) return;
      test('W-T6', 'replay M2 R² ' + r.id + ' (within 0.005 of Python)', function () {
        var n = r.n, t = new Float64Array(n), xc = new Float64Array(n), x = new Float64Array(n), a = 0, b = 0;
        for (var i = 0; i < n; i++) { t[i] = i / r.fs_hz; a += r.xcmd[i]; b += r.x[i]; xc[i] = a / 1000; x[i] = b / 1000; }
        var run = { t: t, xcmd: xc, x: x, cpi: r.cpi, phase_delay_s: r.phase_delay_s };
        var res = M.sim.replayRun(run, set, 'M2'), mt = M.identify.metrics(x, res.x), pr = py.levels.M2.time.r2;
        return { pass: Math.abs(mt.r2 - pr) <= 0.005, detail: 'JS R² = ' + mt.r2.toFixed(4) + ', Python R² = ' + pr.toFixed(4) + ' (Δ = ' + (mt.r2 - pr).toExponential(2) + ')' };
      });
    });
  }

  /* numerical requirements and model sanity checks */
  test('W-N3', 'deterministic: the same inputs give the same outputs', function () {
    var cfg = baseCfg(), a = new M.sim.Sim(cfg).run(3), b = new M.sim.Sim(cfg).run(3);
    return { pass: maxAbs(a.x, b.x) === 0 && maxAbs(a.filt, b.filt) === 0, detail: 'bit-identical' };
  });
  test('W-N4', 'a 10 s record computes in under 100 ms', function () {
    var cfg = baseCfg(), t0 = performance.now(); new M.sim.Sim(cfg).run(10); var ms = performance.now() - t0;
    return { pass: ms < 100, detail: ms.toFixed(1) + ' ms (stepper step, Coulomb friction, accelerometer + RC)' };
  });
  test('W-A2', 'live stepping equals the whole-record computation', function () {
    var cfg = baseCfg(), a = new M.sim.Sim(cfg).run(2), s = new M.sim.Sim(cfg);
    for (var i = 0; i < 2000; i++) s.step();
    return { pass: maxAbs(a.x, s.rec.x) === 0, detail: 'identical after 2000 steps' };
  });
  test('W-M8', 'DC motor first order: ω(t) = K_m V (1 − e^(−t/τ_m))', function () {
    var Mo = M.dcmotor.DEFAULT, fo = M.dcmotor.firstOrder(Mo), r = M.dcmotor.runAlone(Mo, 'first', { type: 'step', V0: 1, t0: 0 }, 0.2, 1e-4), m = 0;
    for (var i = 0; i < r.t.length; i++) m = Math.max(m, Math.abs(r.w[i] - fo.Km * (1 - Math.exp(-r.t[i] / fo.tau))));
    return { pass: m / fo.Km < 1e-7, detail: 'max |Δω| = ' + m.toExponential(2) + ' rad/s' };
  });
  test('W-M9', 'DC motor open loop runs the wall into its travel limit', function () {
    var cfg = baseCfg(); cfg.actuator = 'dc_open'; cfg.voltage = { type: 'step', V0: 0.5, t0: 0.1 }; cfg.friction = { mode: 'off' };
    var s = new M.sim.Sim(cfg); s.run(3);
    return { pass: s.hitLimitAt !== null, detail: 'wall at the end stop at t = ' + (s.hitLimitAt || NaN).toFixed(3) + ' s' };
  });
  test('W-M17', 'virtual accelerometer: unity static gain, steady sine at f_a/10', function () {
    var S = { fa: 100, zetaA: 0.7 }, n = 3001, t = grid(n, 1e-4), a = new Float64Array(n);
    for (var i = 0; i < n; i++) a[i] = Math.sin(2 * Math.PI * 10 * t[i]);
    var r = M.sensors.runChain(t, a, S, false, 2), tt = [], yy = [];
    for (i = 1500; i < n; i++) { tt.push(t[i]); yy.push(r.ahat[i]); }
    var fit = M.frf.sineFit(tt, yy, 10), b = M.frf.bode(M.frf.subsystem('accel', {}, null, S), [10]);
    return { pass: Math.abs(fit.amp - b.mag[0]) < 2e-3, detail: 'RK4 amplitude ' + fit.amp.toFixed(5) + ' vs |H| ' + b.mag[0].toFixed(5) };
  });
  test('W-M21', 'log decrement recovers ζ of a linear decay', function () {
    var p = G.plant, n = 6001, t = grid(n, 1e-3), x = M.solvers.freeAnalytic(t, p.m, p.k, p.c * 20, 0.01, 0);
    var d = M.identify.decay(t, x, 0, {}), z = p.c * 20 / (2 * Math.sqrt(p.k * p.m));
    return { pass: d.logdec && Math.abs(d.logdec.zeta / z - 1) < 0.01, detail: 'ζ = ' + (d.logdec ? d.logdec.zeta.toFixed(5) : '–') + ' (true ' + z.toFixed(5) + ')' };
  });
  test('W-M21', 'viscous + friction fit recovers F_c from a Coulomb decay', function () {
    var c = G.cases.filter(function (q) { return q.name === 'coulomb_free'; })[0], t = grid(c.n, c.dt);
    var d = M.identify.decay(t, c.x, 0, { mass: c.params.m });
    return { pass: d.fit && Math.abs(d.fit.Fc / c.params.Fc - 1) < 0.1, detail: 'F_c = ' + (d.fit && d.fit.Fc !== undefined ? d.fit.Fc.toFixed(4) : '–') + ' N (true ' + c.params.Fc.toFixed(4) + ')' };
  });
  test('W-D7', 'mass scaling recovers k and the moving mass', function () {
    var k = 275.8, m = 0.228, dm = [-0.1, 0, 0.1], wn = dm.map(function (q) { return Math.sqrt(k / (m + q)); }), r = M.identify.massScaling(dm, wn);
    return { pass: Math.abs(r.k / k - 1) < 1e-9 && Math.abs(r.mHidden / m - 1) < 1e-9, detail: 'k = ' + r.k.toFixed(3) + ' N/m, m_eff = ' + r.mHidden.toFixed(5) + ' kg' };
  });
  test('W-M11', 'FRF fit recovers G₀, f_n, ζ from ideal points', function () {
    var p = { m_cart: G.plant.m, k1: G.plant.k1, k2: G.plant.k2, c: 1.0 }, sys = M.frf.subsystem('cart', p), f = M.frf.linspace(3, 8, 15), b = M.frf.bode(sys, f);
    var r = M.identify.frfFit(f.map(function (q, i) { return { f: q, mag: b.mag[i], phaseDeg: b.phaseDeg[i] }; }));
    var d = M.params.derived(p), e = Math.max(Math.abs(r.G0 / d.G0 - 1), Math.abs(r.fn / d.fn - 1), Math.abs(r.zeta / d.zeta - 1));
    return { pass: e < 1e-6, detail: 'max relative error ' + e.toExponential(2) };
  });

  function baseCfg() {
    var p = D && D.param_set ? M.params.fromPythonSet(D.param_set, 'nominal') : M.params.clone(M.params.OSCAR_ID1);
    return { p: p, friction: { mode: 'coulomb', on: true }, subsystem: 'cart', engaged: true, actuator: 'stepper',
             input: { type: 'step', A_mm: 0, B_mm: 30, v: 1000, a: 15000, ideal: false, t0: 0.3 }, ic: { x0_mm: 0, v0_mm_s: 0 },
             motor: Object.assign({}, M.dcmotor.DEFAULT), motorModel: 'first', voltage: { type: 'step', V0: 0.5, t0: 0.2, f: 1 },
             sens: Object.assign({}, M.sensors.DEFAULT), filterOn: true, limits: M.stepper.limits(D ? D.firmware_config : {}),
             rotor: Object.assign({ on: false }, M.stepper.ROTOR_DEFAULT), run: null, sensorInput: { A: 5, f: 5 }, dt: 1e-3 };
  }

  window.OMTP_TEST_RESULTS = results;
  window.OMTP_TESTS_DONE = true;
})();
