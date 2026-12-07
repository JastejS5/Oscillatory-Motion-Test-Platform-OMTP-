/* =============================================================================
 * ui/tabs/tab4_sensors.js - checkpoint 4: friction, virtual sensor, RC filter (brief §8).
 * Virtual accelerometer and RC filter in time and frequency (W-M17, W-M18); measured
 * acceleration from the mouse by double differentiation with its noise floor (W-M19);
 * the required real-motion vs reported-signal demonstration (W-M20); friction studies:
 * decay envelopes and the three damping estimates, and the effect of amplitude (W-M21).
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.ui = OMTP.ui || {};
  var defs = OMTP.ui.tabDefs = OMTP.ui.tabDefs || [];
  var M = OMTP.model, W = OMTP.ui.w, el = W.el;
  function sc(a, f) { var o = new Float64Array(a.length); for (var i = 0; i < a.length; i++) o[i] = a[i] * f; return o; }

  var T = { key: 'sensors', label: '4 Friction & sensors', title: 'Checkpoint 4: friction, virtual accelerometer, RC filter' };
  var st = { runId: null, diff: 'savgol', win: 21, real: 'Fc', rep: 'fa', srcDecay: 'sim', decayRun: null };
  var Pa, Pf, Pfp, tradeoff, Pm, mInfo, Pr = {}, demoInfo, Pd, decayTbl, Pamp, Pdf;

  T.build = function (pane, app) {
    pane.appendChild(el('div', { class: 'card intro', html:
      '<h2>4 · Friction and sensors</h2><p>The virtual accelerometer z̈ + 2ζ<sub>a</sub>ω<sub>a</sub>ż + ω<sub>a</sub>²z = −ẍ, â = −ω<sub>a</sub>²z and the RC filter τ<sub>f</sub>ẏ<sub>f</sub> + y<sub>f</sub> = â are integrated by the same RK4 as the cart. ' +
      '<i>Simulated sensor-model parameters, not the rig\'s hardware; the RC filter is a virtual analog block, not a circuit on the mouse.</i> Edit them on the left (Virtual sensor &amp; RC filter).</p>' }));
    var c1 = el('div', { class: 'card', id: 't4-accel' }); pane.appendChild(c1);
    Pa = new OMTP.ui.Plot(c1, { title: 'True, virtual-sensor and filtered acceleration (current record)', xlabel: 't [s]', ylabel: 'acceleration [m/s²]', xname: 't', xunit: 's', yunit: 'm/s²', height: 240 });
    app.timePlots.push(Pa);
    var g = el('div', { class: 'grid2' }); c1.appendChild(g);
    var a = el('div'), b = el('div'); g.appendChild(a); g.appendChild(b);
    Pf = new OMTP.ui.Plot(a, { title: 'Sensor chain FRF magnitude', xlabel: 'f [Hz]', ylabel: '[dB]', xlog: true, xname: 'f', xunit: 'Hz', yunit: 'dB', height: 200 });
    Pfp = new OMTP.ui.Plot(b, { title: 'Sensor chain FRF phase', xlabel: 'f [Hz]', ylabel: '[°]', xlog: true, xname: 'f', xunit: 'Hz', yunit: '°', height: 200 });
    tradeoff = el('div', {}); c1.appendChild(tradeoff);

    var c2 = el('div', { class: 'card', id: 't4-measured' }); pane.appendChild(c2);
    var bar = el('div', { class: 'cardbar' }, [el('h3', { text: 'Measured acceleration from the rig (mouse position differentiated twice)' })]);
    W.selectRow(bar, { label: 'Run', options: function () { return app.allRuns().filter(function (r) { return r.kind === 'step'; }).map(function (r) { return [r.id, app.runLabel(r)]; }); },
      get: function () { return st.runId; }, set: function (v) { st.runId = v; T.update(app); } });
    W.segRow(bar, { label: 'Method', options: [['central', 'Central difference'], ['savgol', 'Savitzky–Golay']], get: function () { return st.diff; }, set: function (v) { st.diff = v; T.update(app); } });
    W.selectRow(bar, { label: 'SG window', options: [['11', '11'], ['21', '21'], ['41', '41'], ['81', '81']], get: function () { return String(st.win); }, set: function (v) { st.win = +v; T.update(app); } });
    c2.appendChild(bar);
    Pm = new OMTP.ui.Plot(c2, { title: 'Rig acceleration estimate', xlabel: 't [s]', ylabel: 'acceleration [m/s²]', xname: 't', xunit: 's', yunit: 'm/s²', height: 240 });
    mInfo = el('div', {}); c2.appendChild(mInfo);

    var c3 = el('div', { class: 'card', id: 't4-demo' }); pane.appendChild(c3);
    var bar3 = el('div', { class: 'cardbar' }, [el('h3', { text: 'Required demonstration: real motion vs reported signal' })]);
    W.selectRow(bar3, { label: 'Changes the real motion', options: [['Fc', 'F_c × 2'], ['c', 'c × 10']], get: function () { return st.real; }, set: function (v) { st.real = v; T.update(app); } });
    W.selectRow(bar3, { label: 'Changes only the report', options: [['fa', 'ω_a: f_a → 15 Hz'], ['rc', 'RC filter f_c → 2 Hz']], get: function () { return st.rep; }, set: function (v) { st.rep = v; T.update(app); } });
    c3.appendChild(bar3);
    var g3 = el('div', { class: 'grid2' }); c3.appendChild(g3);
    var l = el('div'), r = el('div'); g3.appendChild(l); g3.appendChild(r);
    l.appendChild(el('h4', { text: 'A · a model parameter (changes the real motion)' }));
    r.appendChild(el('h4', { text: 'B · a sensor parameter (changes only the reported signal)' }));
    Pr.xa = new OMTP.ui.Plot(l, { title: 'Displacement x (A)', xlabel: 't [s]', ylabel: 'x [mm]', xname: 't', xunit: 's', yunit: 'mm', height: 170 });
    Pr.aa = new OMTP.ui.Plot(l, { title: 'Reported acceleration (A)', xlabel: 't [s]', ylabel: '[m/s²]', xname: 't', xunit: 's', yunit: 'm/s²', height: 170 });
    Pr.xb = new OMTP.ui.Plot(r, { title: 'Displacement x (B)', xlabel: 't [s]', ylabel: 'x [mm]', xname: 't', xunit: 's', yunit: 'mm', height: 170 });
    Pr.ab = new OMTP.ui.Plot(r, { title: 'Reported acceleration (B)', xlabel: 't [s]', ylabel: '[m/s²]', xname: 't', xunit: 's', yunit: 'm/s²', height: 170 });
    demoInfo = el('div', {}); c3.appendChild(demoInfo);

    var c4 = el('div', { class: 'card', id: 't4-friction' }); pane.appendChild(c4);
    var bar4 = el('div', { class: 'cardbar' }, [el('h3', { text: 'Friction study: decay envelope and three damping estimates' })]);
    W.selectRow(bar4, { label: 'Decay from', options: function () {
      return [['sim', 'Simulated 30 mm step (current model)']].concat(app.allRuns().filter(function (q) { return q.kind === 'step'; }).map(function (q) { return [q.id, 'Rig: ' + app.runLabel(q)]; }));
    }, get: function () { return st.srcDecay; }, set: function (v) { st.srcDecay = v; T.update(app); } });
    c4.appendChild(bar4);
    Pd = new OMTP.ui.Plot(c4, { title: 'Step tail with its peaks and envelope fits', xlabel: 't [s]', ylabel: 'x − x_f [mm]', xname: 't', xunit: 's', yunit: 'mm', height: 230 });
    decayTbl = el('div', {}); c4.appendChild(decayTbl);
    var g4 = el('div', { class: 'grid2' }); c4.appendChild(g4);
    var l4 = el('div'), r4 = el('div'); g4.appendChild(l4); g4.appendChild(r4);
    Pamp = new OMTP.ui.Plot(l4, { title: 'Effect of amplitude on the step (normalised)', xlabel: 't [s]', ylabel: '(x − x₀)/(G₀ ΔX_w)', xname: 't', xunit: 's', height: 210 });
    Pdf = new OMTP.ui.Plot(r4, { title: 'Effect of amplitude on the FRF (describing function)', xlabel: 'f [Hz]', ylabel: 'X/X_w', xname: 'f', xunit: 'Hz', height: 210 });
  };

  function chainSys(S) {
    var wa = 2 * Math.PI * S.sens.fa, za = S.sens.zetaA, tau = S.sens.R * S.sens.C;
    return { accel: { num: [wa * wa], den: [1, 2 * za * wa, wa * wa] }, rc: { num: [1], den: [tau, 1] },
             chain: { num: [wa * wa], den: [tau, 1 + 2 * za * wa * tau, 2 * za * wa + wa * wa * tau, wa * wa] } };
  }

  function stepCfg(app, over) {
    var S = app.S;
    return app.simConfig(null, Object.assign({ subsystem: 'cart', engaged: true, actuator: 'stepper', friction: { mode: 'coulomb', on: true },
      input: Object.assign({}, S.input, { type: 'step', A_mm: 0, B_mm: 30, v: 1000, a: 15000, ideal: false, t0: 0.3 }) }, over || {}));
  }

  T.update = function (app) {
    var S = app.S, R = app.rec, d = M.params.derived(S.p);
    // A. time signals
    Pa.setData([{ name: 'ẍ true (model states)', x: R.t, y: R.a, kind: 'sim' }, { name: 'â virtual accelerometer', x: R.t, y: R.ahat, kind: 'sensor' },
      { name: S.filterOn ? 'filtered â (RC)' : 'filtered â (filter off)', x: R.t, y: R.filt, kind: 'filtered' }]);
    // B. FRFs and the trade-off
    var cs = chainSys(S), f = M.frf.logspace(0.5, 2000, 400);
    var ba = M.frf.bode(cs.accel, f), br = M.frf.bode(cs.rc, f), bc = M.frf.bode(cs.chain, f);
    Pf.setData([{ name: 'accelerometer â/a', x: f, y: ba.dB, kind: 'sensor', unit: 'dB' }, { name: 'RC y/u', x: f, y: br.dB, kind: 'theory', unit: 'dB' }, { name: 'accelerometer + RC', x: f, y: bc.dB, kind: 'filtered', unit: 'dB' }]);
    Pfp.setData([{ name: 'accelerometer', x: f, y: ba.phaseDeg, kind: 'sensor', unit: '°' }, { name: 'RC', x: f, y: br.phaseDeg, kind: 'theory', unit: '°' }, { name: 'accelerometer + RC', x: f, y: bc.phaseDeg, kind: 'filtered', unit: '°' }]);
    var fc = 1 / (2 * Math.PI * S.sens.R * S.sens.C), at = [d.fn, 50, fc], rows = at.map(function (q, i) {
      var b1 = M.frf.bode(cs.rc, [q]), b2 = M.frf.bode(cs.chain, [q]);
      return [['cart f<sub>n</sub>', 'noise 50 Hz', 'RC f<sub>c</sub>'][i] + ' = ' + q.toFixed(2) + ' Hz', W.num(b1.dB[0], 2, 'dB'), W.num(b1.phaseDeg[0], 1, '°'), W.num(b2.dB[0], 2, 'dB'), W.num(b2.phaseDeg[0], 1, '°'), W.num(-b2.phaseDeg[0] / 360 / q * 1e3, 2, 'ms')];
    });
    tradeoff.innerHTML = '';
    tradeoff.appendChild(el('h4', { html: 'Attenuation vs phase lag (f<sub>c</sub> = ' + fc.toFixed(2) + ' Hz)' }));
    tradeoff.appendChild(W.table(['Frequency', 'RC gain', 'RC phase', 'chain gain', 'chain phase', 'chain delay'], rows, 'compact'));
    tradeoff.appendChild(W.note('info', 'Lowering f<sub>c</sub> removes more noise above it but adds phase lag (delay) at the cart\'s frequency: at f = f<sub>c</sub> the RC filter gives −3.01 dB and −45°.'));
    // C. measured acceleration
    var steps = app.allRuns().filter(function (q) { return q.kind === 'step'; });
    if (!st.runId && steps.length) st.runId = (steps.filter(function (q) { return q.session === 'S4'; })[0] || steps[0]).id;
    var run = app.runById(st.runId);
    if (run) {
      var Ts = (run.t[run.t.length - 1] - run.t[0]) / (run.t.length - 1), xm = sc(run.x, 1e-3);
      var am = st.diff === 'central' ? M.sensors.centralSecond(xm, Ts) : M.sensors.savgol(xm, Ts, st.win, 3, 2);
      var q = 25.4 / (run.cpi || 800) * 1e-3, sig = M.sensors.noiseFloor(q, Ts);
      var rep = M.sim.replayRun(run, S.p, 'M2'), xt = sc(rep.xTrue, 1e-3), atrue = M.sensors.savgol(xt, Ts, 5, 3, 2);
      var chain = M.sensors.runChain(run.t, am, S.sens, S.filterOn);
      var band = [run.t[0], run.t[run.t.length - 1]];
      var sigEff = st.diff === 'central' ? sig : sig * Math.sqrt(sgNoiseGain(st.win)) / Math.sqrt(6);
      Pm.setData([{ name: 'measured, ' + (st.diff === 'central' ? 'central difference' : 'Savitzky–Golay ' + st.win + '/3'), x: run.t, y: am, kind: 'meas' },
        { name: 'after virtual accelerometer + RC', x: run.t, y: S.filterOn ? chain.filt : chain.ahat, kind: 'filtered' },
        { name: 'model ẍ (M2 replay)', x: run.t, y: atrue, kind: 'sim' },
        { name: '±σ quantisation noise floor (predicted)', x: band, y: [sigEff, sigEff], kind: 'theory', noscale: true }, { name: '−σ', x: band, y: [-sigEff, -sigEff], kind: 'theory', nolegend: true, noscale: true }]);
      mInfo.innerHTML = '';
      mInfo.appendChild(W.note('info', 'The rig has no accelerometer: its acceleration is the mouse position (quantum q = 25.4/CPI = ' + (q * 1e3).toFixed(4) + ' mm at ' + run.cpi + ' CPI) differentiated twice at T<sub>s</sub> = ' + (Ts * 1e3).toFixed(2) + ' ms. ' +
        'Central-difference noise floor σ<sub>a</sub> ≈ √6·(q/√12)/T<sub>s</sub>² = <b>' + sig.toFixed(1) + ' m/s²</b>' + (st.diff === 'savgol' ? '; the Savitzky–Golay window reduces it to about ' + sigEff.toFixed(2) + ' m/s²' : '') +
        '. This is the rig\'s substitute for an accelerometer, presented as such; the same virtual sensor and RC filter are then applied.'));
    }
    // D. real vs reported
    var base = stepCfg(app), Tn = 2.0;
    var r0 = new M.sim.Sim(base).run(Tn);
    var pA = Object.assign({}, S.p); if (st.real === 'Fc') pA.Fc = 2 * S.p.Fc; else pA.c = 10 * S.p.c;
    var rA = new M.sim.Sim(Object.assign({}, base, { p: pA })).run(Tn);
    var sB = Object.assign({}, S.sens), fB = base.filterOn;
    if (st.rep === 'fa') sB.fa = 15; else { sB.R = 1 / (2 * Math.PI * 2 * sB.C); fB = true; }
    var rB = new M.sim.Sim(Object.assign({}, base, { sens: sB, filterOn: fB })).run(Tn);
    var labA = st.real === 'Fc' ? 'F_c × 2' : 'c × 10', labB = st.rep === 'fa' ? 'f_a = 15 Hz' : 'RC f_c = 2 Hz';
    Pr.xa.setData([{ name: 'baseline', x: r0.t, y: sc(r0.x, 1e3), kind: 'sim' }, { name: labA, x: rA.t, y: sc(rA.x, 1e3), kind: 'aux' }]);
    Pr.aa.setData([{ name: 'baseline (reported)', x: r0.t, y: r0.filt, kind: 'sim' }, { name: labA, x: rA.t, y: rA.filt, kind: 'aux' }]);
    Pr.xb.setData([{ name: 'baseline', x: r0.t, y: sc(r0.x, 1e3), kind: 'sim' }, { name: labB + ' (identical)', x: rB.t, y: sc(rB.x, 1e3), kind: 'aux' }]);
    Pr.ab.setData([{ name: 'baseline (reported)', x: r0.t, y: r0.filt, kind: 'sim' }, { name: labB, x: rB.t, y: rB.filt, kind: 'aux' }]);
    var dxA = 0, dxB = 0; for (var i = 0; i < r0.x.length; i++) { dxA = Math.max(dxA, Math.abs(rA.x[i] - r0.x[i])); dxB = Math.max(dxB, Math.abs(rB.x[i] - r0.x[i])); }
    demoInfo.innerHTML = '';
    demoInfo.appendChild(W.note('ok', '30 mm stepper step, Coulomb friction on. <b>A</b>: ' + labA + ' changes the motion itself: max |Δx| = <b>' + (dxA * 1e3).toFixed(3) + ' mm</b>. ' +
      '<b>B</b>: ' + labB + ' changes only what the sensor reports: max |Δx| = <b>' + (dxB * 1e3).toFixed(6) + ' mm</b> (the true displacement is unchanged), while the reported acceleration differs.'));
    // E. friction study
    var t, x, xw, src;
    if (st.srcDecay === 'sim') { var rs = new M.sim.Sim(stepCfg(app)).run(6); t = rs.t; x = rs.x; xw = rs.xw; src = 'simulated (' + (S.friction.on ? S.friction.mode : 'Coulomb') + ')'; }
    else { var rr = app.runById(st.srcDecay); if (rr) { t = rr.t; x = sc(rr.x, 1e-3); xw = sc(rr.xcmd, 1e-3); src = 'rig ' + rr.id; } }
    if (t) {
      var an = M.identify.step(t, x, xw, { mass: M.params.totalMass(S.p) });
      var ser = [], rowsD = [];
      if (an.status === 'ok') {
        var dd = an.decay, i0 = an.stop, tt = [], yy = [];
        for (i = i0; i < t.length; i++) { tt.push(t[i]); yy.push((x[i] - dd.xf) * 1e3); }
        ser.push({ name: 'x − x_f, ' + src, x: tt, y: yy, kind: st.srcDecay === 'sim' ? 'sim' : 'meas' });
        if (dd.peaksPos && dd.peaksPos.v.length) {
          var P = dd.peaksPos, N = dd.peaksNeg;
          ser.push({ name: 'peaks', x: P.t.concat(N.t), y: P.v.map(function (v) { return v * 1e3; }).concat(N.v.map(function (v) { return -v * 1e3; })), kind: 'aux3', marker: 'o', size: 3 });
          if (P.v.length >= 2) {
            var idx = P.v.map(function (_, k) { return k; }), le = M.identify.fitLine(P.t, P.v.map(Math.log)), ll = M.identify.fitLine(P.t, P.v);
            var te = M.frf.linspace(P.t[0], P.t[P.t.length - 1] + (dd.Td || 0.18), 100);
            ser.push({ name: 'exponential envelope (viscous)', x: te, y: te.map(function (q2) { return 1e3 * Math.exp(le.a + le.b * q2); }), kind: 'theory' });
            ser.push({ name: 'linear envelope (Coulomb)', x: te, y: te.map(function (q2) { return Math.max(0, 1e3 * (ll.a + ll.b * q2)); }), kind: 'aux2' });
            void idx;
          }
        }
        var po = an.po;
        rowsD.push(['Percent overshoot', po.status === 'ok' ? W.num(po.zeta, 4) : W.niCell(po.reason), 'PO = ' + W.num(po.PO, 1, '%'), 'ideal (instant) step, linear viscous damping', po.status === 'ok' ? 'valid' : po.reason]);
        rowsD.push(['Log decrement', dd.logdec ? W.num(dd.logdec.zeta, 4) : W.niCell(dd.reason), dd.logdec ? 'δ = ' + W.num(dd.logdec.delta, 4) + ' over ' + dd.logdec.N + ' cycles' : '', 'exponential (viscous) decay', dd.envelope && /Coulomb/.test(dd.envelope.dominant) ? 'friction dominates: the value depends on the peaks used' : 'valid if the envelope is exponential']);
        rowsD.push(['Viscous + friction fit X<sub>i+1</sub> = rX<sub>i</sub> − d', dd.fit && dd.fit.zeta !== undefined ? W.num(dd.fit.zeta, 4) : W.niCell((dd.fit || {}).reason),
          dd.fit && dd.fit.r !== undefined ? 'r = ' + W.num(dd.fit.r, 4) + ', d = ' + W.num(dd.fit.dropPerCycle * 1e3, 3, 'mm') + (dd.fit.Fc !== undefined ? ', F<sub>c</sub> = kd/4 = ' + W.num(dd.fit.Fc, 4, 'N') : '') : '', 'r = e<sup>−δ<sub>viscous</sub></sup>, d = 4F<sub>c</sub>/k', dd.fit ? dd.fit.validity || '' : '']);
        if (dd.envelope) rowsD.push(['Envelope test', '–', 'R² exp ' + W.num(dd.envelope.r2exp, 3) + ' · R² linear ' + W.num(dd.envelope.r2lin, 3), 'which mechanism dominates', '<b>' + dd.envelope.dominant + '</b>']);
      } else rowsD.push(['Step', W.niCell(an.reason), '', '', an.reason]);
      Pd.setData(ser);
      decayTbl.innerHTML = '';
      decayTbl.appendChild(W.table(['Method', 'ζ', 'Evidence', 'Assumption', 'Validity here'], rowsD));
    }
    // amplitude effects
    var amps = [5, 15, 30], sers = [], kinds = ['aux', 'theory', 'sim'];
    amps.forEach(function (A, k) {
      var r2 = new M.sim.Sim(stepCfg(app, { input: Object.assign({}, S.input, { type: 'step', A_mm: 0, B_mm: A, v: 1000, a: 15000, ideal: false, t0: 0.2 }) })).run(3);
      var y = new Float64Array(r2.x.length); for (var j = 0; j < y.length; j++) y[j] = r2.x[j] / (d.G0 * A * 1e-3);
      sers.push({ name: A + ' mm step', x: r2.t, y: y, kind: kinds[k] });
    });
    Pamp.setData(sers);
    Pamp.setNote('Coulomb friction (F<sub>c</sub> = ' + S.p.Fc.toFixed(3) + ' N) is a constant force: it matters relatively more for small motions (faster relative decay, larger relative dead band ±F<sub>s</sub>/k = ' + (d.deadBand * 1e3).toFixed(2) + ' mm).');
    var fq = M.frf.linspace(1, 12, 300), dser = [];
    [[0.5, 'aux'], [1.1, 'sim'], [3, 'theory']].forEach(function (q2) {
      dser.push({ name: 'X_w = ' + q2[0] + ' mm', x: fq, y: fq.map(function (ff) { var rr2 = M.frf.dfResponse(S.p, ff, q2[0] * 1e-3, S.p.Fc); return rr2.stuck ? 0 : rr2.ratio; }), kind: q2[1] });
    });
    var lin = M.frf.bode(M.frf.subsystem('cart', S.p), fq);
    dser.push({ name: 'linear (no friction)', x: fq, y: lin.mag, kind: 'aux2' });
    Pdf.setData(dser);
  };

  /* variance gain of the Savitzky-Golay second-derivative filter relative to the central difference (sum c^2) */
  function sgNoiseGain(w) { var c = M.sensors.sgCoeffs((w - 1) >> 1, 3, 2), s = 0; c.forEach(function (v) { s += v * v; }); return s; }

  defs.push(T);
})();
