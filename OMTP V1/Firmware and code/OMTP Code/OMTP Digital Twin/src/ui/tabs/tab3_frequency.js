/* =============================================================================
 * ui/tabs/tab3_frequency.js - checkpoint 3: frequency response (brief §7).
 * Theoretical FRF H(jw) of the selected subsystem with the rig sweep points; the
 * selected-frequency pointwise readout (Eq. 8) and a table of points; the likely-order
 * panel; the s-plane; the describing-function FRF with Coulomb friction (W-M15); a
 * simulated stepped-sine sweep through the RK4 model (W-M16).
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.ui = OMTP.ui || {};
  var defs = OMTP.ui.tabDefs = OMTP.ui.tabDefs || [];
  var M = OMTP.model, W = OMTP.ui.w, el = W.el;

  var T = { key: 'frequency', label: '3 Frequency', title: 'Checkpoint 3: FRF, pointwise ζ/ωn, likely order, s-plane' };
  var st = { sub: 'cart', db: true, xlog: true, rig: true, df: true, dfAmp: 1.1, f0: 0.5, f1: 50, sel: null, picks: [], spl: { cart: true, accel: true, motorSpeed: true, rc: true }, simSweep: null };
  var Pm, Pp, Ps, readout, pickTbl, order, ctl, swInfo;

  function rigSweep(app) {
    var r = app.runs.filter(function (q) { return q.kind === 'sweep' && q.meta.sweep_table; })[0];
    return r || null;
  }

  T.build = function (pane, app) {
    pane.appendChild(el('div', { class: 'card intro', html:
      '<h2>3 · Frequency response</h2><p>H(s) evaluated at s = jω. <b>Click</b> the magnitude or phase plot to select a frequency: the panel shows the pointwise estimates ' +
      'r² = 1 − cos φ/M, ω<sub>n</sub> = ω/r, ζ = −sin φ/(2Mr). Shift-click (or "Add point") to collect several points in the table: for the ideal model ζ and ω<sub>n</sub> stay constant.</p>' }));
    ctl = el('div', { class: 'card toolbar', id: 't3-controls' }); pane.appendChild(ctl);
    W.selectRow(ctl, { label: 'Subsystem', options: [['cart', 'Cart X/X_w (wall input)'], ['cartForce', 'Cart X/F (force input)'], ['motorSpeed', 'DC motor ω/V'], ['motorAngle', 'DC motor θ/V'], ['accel', 'Accelerometer â/a'], ['rc', 'RC filter y/u']],
      get: function () { return st.sub; }, set: function (v) { st.sub = v; st.picks = []; st.sel = null; T.update(app); } });
    W.segRow(ctl, { label: 'Magnitude', options: [['0', 'ratio'], ['1', 'dB']], get: function () { return st.db ? '1' : '0'; }, set: function (v) { st.db = v === '1'; T.update(app); } })._show();
    W.segRow(ctl, { label: 'f axis', options: [['1', 'log'], ['0', 'linear']], get: function () { return st.xlog ? '1' : '0'; }, set: function (v) { st.xlog = v === '1'; rebuildPlots(app); T.update(app); } });
    W.toggleRow(ctl, { label: 'Rig sweep points', get: function () { return st.rig; }, set: function (v) { st.rig = v; T.update(app); }, tip: 'S3 sweep, 1.1 mm at 4-7.5 Hz: settled points filled, unsettled hollow' });
    W.toggleRow(ctl, { label: 'Describing function (Coulomb)', get: function () { return st.df; }, set: function (v) { st.df = v; T.update(app); } });
    W.numRow(ctl, { label: 'DF wall amplitude X<sub>w</sub>', unit: 'mm', min: 0.1, max: 10, step: 0.1, get: function () { return st.dfAmp; }, set: function (v) { st.dfAmp = v; T.update(app); } });
    var bb = el('div', { class: 'btnrow' }); ctl.appendChild(bb);
    bb.appendChild(el('button', { class: 'btn small', id: 'btn-simsweep', text: 'Run simulated sweep', title: 'Stepped sine through the RK4 model (current friction), analysed by sine fitting', onclick: function () { simSweep(app); } }));
    bb.appendChild(el('button', { class: 'btn small ghost', text: 'Clear points', onclick: function () { st.picks = []; T.update(app); } }));
    swInfo = el('span', { class: 'dim' }); bb.appendChild(swInfo);
    var g = el('div', { class: 'grid2' }); pane.appendChild(g);
    var left = el('div', { class: 'card' }), right = el('div', { class: 'card', id: 't3-readout' });
    g.appendChild(left); g.appendChild(right);
    T.left = left;
    rebuildPlots(app);
    right.appendChild(el('h3', { text: 'Selected frequency (pointwise identification)' }));
    readout = el('div', {}); right.appendChild(readout);
    pickTbl = el('div', {}); right.appendChild(pickTbl);
    right.appendChild(el('h3', { text: 'Likely order' }));
    order = el('div', { id: 't3-order' }); right.appendChild(order);
    var c3 = el('div', { class: 'card', id: 't3-splane' }); pane.appendChild(c3);
    var sbar = el('div', { class: 'cardbar' }, [el('h3', { text: 's-plane: poles of the selected subsystems' })]);
    [['cart', 'cart'], ['accel', 'accelerometer'], ['motorSpeed', 'DC motor'], ['rc', 'RC filter']].forEach(function (q) {
      W.toggleRow(sbar, { label: q[1], get: function () { return st.spl[q[0]]; }, set: function (v) { st.spl[q[0]] = v; T.update(app); } });
    });
    c3.appendChild(sbar);
    Ps = new OMTP.ui.Plot(c3, { title: 's-plane', xlabel: 'σ = Re(s) [rad/s]', ylabel: 'jω = Im(s) [rad/s]', equal: true, xname: 'σ', yname: 'ω', xunit: 'rad/s', yunit: 'rad/s', height: 340, extraBelow: drawGuides });
  };

  function rebuildPlots(app) {
    var left = T.left; left.innerHTML = '';
    var pick = function (f, y, ev) { if (!(f > 0)) return; st.sel = f; if (ev && ev.shiftKey) st.picks.push(f); T.update(app); };
    Pm = new OMTP.ui.Plot(left, { title: 'Magnitude', xlabel: 'f [Hz]', ylabel: '|H|', xlog: st.xlog, xname: 'f', xunit: 'Hz', height: 240, onPick: pick });
    Pp = new OMTP.ui.Plot(left, { title: 'Phase', xlabel: 'f [Hz]', ylabel: 'φ [°]', xlog: st.xlog, xname: 'f', xunit: 'Hz', yunit: '°', height: 200, onPick: pick });
    var ab = el('div', { class: 'btnrow' }, [el('button', { class: 'btn small', text: 'Add selected point to the table', onclick: function () { if (st.sel) { st.picks.push(st.sel); T.update(app); } } })]);
    left.appendChild(ab);
  }

  var guides = [];
  function drawGuides(ctx, g) {
    ctx.save();
    guides.forEach(function (q) {
      var css = OMTP.ui.plots.css;
      ctx.strokeStyle = css('--theory'); ctx.setLineDash([4, 4]); ctx.lineWidth = 1;
      var cx = g.fx(0), cy = g.fy(0), rx = g.fx(q.wn) - cx;
      ctx.beginPath(); ctx.arc(cx, cy, Math.abs(rx), Math.PI / 2, 3 * Math.PI / 2); ctx.stroke();     // w_n circle (left half)
      if (q.zeta < 1) {
        var ang = Math.acos(q.zeta);
        ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx - Math.abs(rx) * 1.15 * Math.cos(ang), cy - Math.abs(rx) * 1.15 * Math.sin(ang));
        ctx.moveTo(cx, cy); ctx.lineTo(cx - Math.abs(rx) * 1.15 * Math.cos(ang), cy + Math.abs(rx) * 1.15 * Math.sin(ang)); ctx.stroke();
      }
      ctx.setLineDash([]); ctx.fillStyle = css('--text-dim'); ctx.font = '10px ' + css('--mono');
      ctx.fillText('ω_n = ' + q.wn.toFixed(1) + ', ζ = ' + q.zeta.toFixed(3), cx - Math.abs(rx) * 0.9, cy - Math.abs(rx) * 0.75);
    });
    ctx.restore();
  }

  function sysFor(app, name) {
    var S = app.S, fo = M.dcmotor.firstOrder(S.motor), p = S.p;
    if (name === 'cart' || name === 'cartForce') p = Object.assign({}, S.p, { c: M.cart.constants(S.p, S.friction.on && S.friction.mode === 'eqvisc' ? app.frictionSpec() : { mode: 'off' }).c });
    return M.frf.subsystem(name, p, fo, S.sens);
  }

  function simSweep(app) {
    var S = app.S, d = M.params.derived(S.p), fs = [], f;
    for (f = 0.6 * d.fn; f <= 1.5 * d.fn + 1e-9; f += 0.05 * d.fn) fs.push(f);
    var pts = [], t0 = performance.now(), amp = st.dfAmp;
    fs.forEach(function (fq) {
      var cfg = app.simConfig(null, { subsystem: 'cart', engaged: true, actuator: 'ideal', input: { type: 'sine', amp_mm: amp, f: fq, t0: 0, envelope: false } });
      var Tset = Math.max(3, 6 / (d.zeta * d.wn + 0.3)), Tm = Math.max(1, 8 / fq);
      var R = new M.sim.Sim(cfg).run(Tset + Tm), i0 = Math.round(Tset / 1e-3), tt = R.t.slice(i0), x = R.x.slice(i0), xw = R.xw.slice(i0);
      var fx = M.frf.sineFit(tt, x, fq), fw = M.frf.sineFit(tt, xw, fq);
      var ph = fx.phaseDeg - fw.phaseDeg; while (ph > 0) ph -= 360; while (ph < -360) ph += 360;
      pts.push({ f: fq, mag: fx.amp / fw.amp, phaseDeg: ph });
    });
    st.simSweep = { pts: pts, amp: amp, friction: S.friction.on ? S.friction.mode : 'off' };
    swInfo.textContent = ' ' + pts.length + ' points in ' + (performance.now() - t0).toFixed(0) + ' ms (friction ' + st.simSweep.friction + ', X_w = ' + amp + ' mm)';
    if (st.sub !== 'cart') st.sub = 'cart';
    T.update(app);
  }

  T.update = function (app) {
    var S = app.S, sys = sysFor(app, st.sub), isCart = st.sub === 'cart';
    var fmin = 0.5, fmax = 50;
    if (st.sub === 'accel') { fmin = 1; fmax = 2000; } else if (st.sub === 'rc') { fmin = 0.1; fmax = 1000; } else if (/^motor/.test(st.sub)) { fmin = 0.05; fmax = 500; } else if (!st.xlog) { fmin = 0.1; fmax = 15; }
    var f = st.xlog ? M.frf.logspace(fmin, fmax, 500) : M.frf.linspace(fmin, fmax, 500), b = M.frf.bode(sys, f);
    var mag = st.db ? b.dB : b.mag, unit = st.db ? 'dB' : (sys.unit === '–' ? '' : sys.unit);
    var ms = [{ name: sys.label + ' (theory)', x: f, y: mag, kind: 'sim', unit: unit }], ps = [{ name: sys.label + ' (theory)', x: f, y: b.phaseDeg, kind: 'sim', unit: '°' }];
    var rs = rigSweep(app), delay = rs ? rs.phase_delay_s : 0;
    if (isCart && st.rig && rs) {
      var tb = rs.meta.sweep_table, fx = [], my = [], py = [], hol = [];
      tb.forEach(function (r) { if (r.f && r.ratio) { fx.push(r.f); my.push(st.db ? 20 * Math.log10(r.ratio) : r.ratio); py.push(r.phase_corr_deg !== null ? r.phase_corr_deg : r.phase_raw_deg); hol.push(!r.settled); } });
      ms.push({ name: 'rig sweep ' + (rs.meta.params.amp_mm || '') + ' mm (' + rs.session + ')', x: fx, y: my, kind: 'meas', marker: 'o', hollowAt: hol, unit: unit });
      ps.push({ name: 'rig sweep, delay ' + (delay * 1e3).toFixed(1) + ' ms removed', x: fx, y: py, kind: 'meas', marker: 'o', hollowAt: hol, unit: '°' });
    }
    if (isCart && st.df) {
      var fd = st.xlog ? M.frf.logspace(Math.max(fmin, 0.5), fmax, 300) : M.frf.linspace(Math.max(fmin, 0.5), fmax, 300), dm = [], dp = [];
      fd.forEach(function (q) { var r = M.frf.dfResponse(S.p, q, st.dfAmp * 1e-3, S.p.Fc); dm.push(r.stuck ? NaN : (st.db ? 20 * Math.log10(r.ratio) : r.ratio)); dp.push(r.stuck ? NaN : r.phaseDeg); });
      ms.push({ name: 'describing function, F_c = ' + S.p.Fc.toFixed(3) + ' N, X_w = ' + st.dfAmp + ' mm', x: fd, y: dm, kind: 'theory', unit: unit });
      ps.push({ name: 'describing function', x: fd, y: dp, kind: 'theory', unit: '°' });
    }
    if (isCart && st.simSweep) {
      var sp = st.simSweep.pts;
      ms.push({ name: 'simulated sweep (RK4 + sine fit, ' + st.simSweep.friction + ')', x: sp.map(function (q) { return q.f; }), y: sp.map(function (q) { return st.db ? 20 * Math.log10(q.mag) : q.mag; }), kind: 'sensor', marker: 'o-ring', unit: unit });
      ps.push({ name: 'simulated sweep', x: sp.map(function (q) { return q.f; }), y: sp.map(function (q) { return q.phaseDeg; }), kind: 'sensor', marker: 'o-ring', unit: '°' });
    }
    Pm.o.ylabel = st.db ? '|H| [dB]' : '|H| [' + (unit || 'ratio') + ']'; Pm.o.yunit = unit;
    Pm.setData(ms); Pp.setData(ps);
    var marks = st.picks.map(function (q) { return { x: q }; }); if (st.sel) marks.push({ x: st.sel, label: st.sel.toFixed(2) + ' Hz' });
    Pm.setMarks(marks); Pp.setMarks(marks);
    Pm.setNote(isCart ? 'Theory uses c' + (S.friction.on && S.friction.mode === 'eqvisc' ? '<sub>eq</sub> (equivalent viscous)' : ' (linear, friction off)') + '. Rig points: settled = filled, unsettled = hollow; the sensor delay is removed from their phase.' : (sys.G0 === null ? 'θ/V has a pole at s = 0 (no static gain).' : ''));
    // pointwise readout
    readout.innerHTML = '';
    if (st.sel) {
      var bb = M.frf.bode(sys, [st.sel]), G0 = sys.G0;
      if (G0 === null) readout.appendChild(W.note('info', 'θ/V has no finite static gain G₀ (integrator): the normalised pointwise formulas do not apply. ' + W.NI + '.'));
      else {
        var pw = M.frf.pointwise(st.sel, bb.mag[0], bb.phaseDeg[0], G0, 0), rows = [
          ['f', W.num(st.sel, 3, 'Hz') + ' = ' + W.num(2 * Math.PI * st.sel, 3, 'rad/s')], ['M = |H|/G₀', W.num(pw.M, 4)], ['φ', W.num(bb.phaseDeg[0], 2, '°')],
          ['r² = 1 − cos φ/M', pw.status === 'ok' ? W.num(pw.r * pw.r, 4) : W.niCell(pw.reason)],
          ['ω<sub>n</sub> = ω/r', pw.status === 'ok' ? W.num(pw.wn, 3, 'rad/s') + ' (' + W.num(pw.fn, 3, 'Hz') + ')' : { html: '<span class="ni">not valid here</span>', title: pw.reason }],
          ['ζ = −sin φ/(2Mr)', pw.status === 'ok' ? W.num(pw.zeta, 4) : { html: '<span class="ni">not valid here</span>', title: pw.reason }]];
        readout.appendChild(W.table(['Model (' + sys.label + ')', 'Value'], rows, 'compact'));
        if (isCart && st.rig && rs) {
          var near = rs.meta.sweep_table.reduce(function (a, r) { return Math.abs(r.f - st.sel) < Math.abs(a.f - st.sel) ? r : a; });
          var pr = M.frf.pointwise(near.f, near.ratio, near.phase_raw_deg, M.params.derived(S.p).G0, delay);
          readout.appendChild(el('div', { class: 'dim', html: 'Nearest rig point ' + near.f + ' Hz (' + (near.settled ? 'settled' : 'unsettled') + '), phase ' + near.phase_raw_deg.toFixed(1) + '° with the ' + (delay * 1e3).toFixed(1) + ' ms sensor delay removed, G₀ from the model: ' +
            (pr.status === 'ok' ? 'ω<sub>n</sub> = ' + W.num(pr.wn, 2, 'rad/s') + ', ζ = ' + W.num(pr.zeta, 3) : '<span class="ni">not valid here</span> (' + pr.reason + ')') + ' - the rig is friction-dominated, so the ideal-model formulas are not expected to hold.' }));
        }
        readout.appendChild(W.note('info', '<i>' + M.frf.VALIDITY + '.</i>'));
      }
    } else readout.appendChild(el('p', { class: 'dim', text: 'Click a frequency on the magnitude or phase plot.' }));
    pickTbl.innerHTML = '';
    if (st.picks.length && sys.G0 !== null) {
      var bp = M.frf.bode(sys, st.picks), rows2 = st.picks.map(function (q, i) {
        var pw2 = M.frf.pointwise(q, bp.mag[i], bp.phaseDeg[i], sys.G0, 0);
        return [W.num(q, 3), W.num(bp.mag[i] / sys.G0, 4), W.num(bp.phaseDeg[i], 2), pw2.status === 'ok' ? W.num(pw2.wn, 3) : { html: '<span class="ni">not valid here</span>', title: pw2.reason }, pw2.status === 'ok' ? W.num(pw2.zeta, 4) : '–'];
      });
      pickTbl.appendChild(el('h4', { text: 'Points (ideal model: ζ and ωn are the same at every valid point)' }));
      pickTbl.appendChild(W.table(['f [Hz]', 'M', 'φ [°]', 'ω<sub>n</sub> [rad/s]', 'ζ'], rows2, 'compact'));
    }
    // likely order
    var bw = M.frf.bode(sys, M.frf.logspace(fmin, fmax, 400)), lo = M.frf.likelyOrder(bw, M.frf.poles(sys).length);
    order.innerHTML = '';
    order.appendChild(W.table(['Evidence', 'Value'], [['High-frequency magnitude slope', W.num(lo.slope, 1, 'dB/decade')], ['Phase start → end', W.num(lo.phaseStart, 1, '°') + ' → ' + W.num(lo.phaseEnd, 1, '°')],
      ['Pole count (model)', String(lo.poles)], ['Verdict', '<b>' + lo.verdict + '</b>']], 'compact'));
    order.appendChild(W.note('info', '<i>Caution (brief §7.2): ' + lo.caution + '.</i>'));
    // s-plane
    var colors = { cart: 'sim', accel: 'sensor', motorSpeed: 'aux', rc: 'filtered' }, names = { cart: 'cart', accel: 'accelerometer', motorSpeed: 'DC motor (1st order)', rc: 'RC filter' }, ser = [];
    guides = [];
    Object.keys(st.spl).forEach(function (k) {
      if (!st.spl[k]) return;
      var sy = sysFor(app, k), pl = M.frf.poles(sy);
      var info = pl.map(function (p) { var q = M.frf.poleInfo(p); return 'σ = ' + q.sigma.toFixed(2) + ' rad/s, ω<sub>d</sub> = ' + q.wd.toFixed(2) + ' rad/s, ζ = ' + q.zeta.toFixed(4) + ', ω<sub>n</sub> = ' + q.wn.toFixed(2) + ' rad/s'; });
      ser.push({ name: names[k], x: pl.map(function (p) { return p.re; }), y: pl.map(function (p) { return p.im; }), kind: colors[k], marker: 'x', size: 5, info: function (i) { return info[i]; }, unit: 'rad/s' });
      if (pl.length === 2 && Math.abs(pl[0].im) > 0) { var qi = M.frf.poleInfo(pl[0]); guides.push({ wn: qi.wn, zeta: qi.zeta }); }
    });
    Ps.setData(ser);
    Ps.setNote('Hover a pole for σ, ω<sub>d</sub>, ζ, ω<sub>n</sub>. Dashed: ω<sub>n</sub> circle and ζ lines through complex poles. Drag to zoom in on the slow cart poles (the accelerometer and motor poles are far to the left). No zeros: damping acts to ground.');
  };

  defs.push(T);
})();
