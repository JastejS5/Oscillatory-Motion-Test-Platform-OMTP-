/* =============================================================================
 * ui/tabs/tab1_unpowered.js - checkpoint 1: the cart on its own (brief §5).
 * Time response of the current record with the analytic / exact-ZOH check, and the
 * three damping cases (under, critical c = c_cr, over c = 2 c_cr) overlaid (W-M2).
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.ui = OMTP.ui || {};
  var defs = OMTP.ui.tabDefs = OMTP.ui.tabDefs || [];
  var M = OMTP.model, W = OMTP.ui.w, el = W.el;

  function mm(a) { var o = new Float64Array(a.length); for (var i = 0; i < a.length; i++) o[i] = a[i] * 1e3; return o; }

  var T = { key: 'unpowered', label: '1 Unpowered', title: 'Checkpoint 1: the cart, free and step responses, damping cases' };
  var P1, P2, info, caseTbl, mode = 'free';

  T.build = function (pane, app) {
    pane.appendChild(el('div', { class: 'card intro', html:
      '<h2>1 · Unpowered cart</h2><p>Free-body diagram → ODE → first-order state equations, integrated by the team\'s own fixed-step <b>RK4</b> ' +
      '(h = 0.25 ms by default). Disengage the wall on the left for a free response; the dashed line is the closed-form linear solution ' +
      '(or the exact matrix-exponential solution when engaged) used only as a <i>check</i> of the integrator.</p>' }));
    var c1 = el('div', { class: 'card' }); pane.appendChild(c1);
    P1 = new OMTP.ui.Plot(c1, { title: 'Cart displacement x(t)', xlabel: 't [s]', ylabel: 'x [mm]', xname: 't', xunit: 's', yunit: 'mm', height: 260 });
    app.timePlots.push(P1);
    info = el('div', { class: 'kv', id: 't1-check' }); c1.appendChild(info);
    var c2 = el('div', { class: 'card', id: 't1-cases' }); pane.appendChild(c2);
    var bar = el('div', { class: 'cardbar' }, [el('h3', { text: 'Three damping cases (linear, friction off)' })]);
    var seg = W.segRow(bar, { options: [['free', 'Free response', 'Released from x₀ with the wall locked'], ['step', 'Step response', 'Ideal 10 mm wall step']],
      get: function () { return mode; }, set: function (v) { mode = v; seg._show(); T.update(app); } });
    c2.appendChild(bar);
    P2 = new OMTP.ui.Plot(c2, { title: 'Under-, critically and over-damped', xlabel: 't [s]', ylabel: 'x [mm]', xname: 't', xunit: 's', yunit: 'mm', height: 240 });
    caseTbl = el('div', {}); c2.appendChild(caseTbl);
  };

  T.update = function (app) {
    var S = app.S, R = app.rec, t = R.t, d = M.params.derived(S.p);
    var series = [{ name: 'x simulated (RK4)', x: t, y: mm(R.x), kind: 'sim', unit: 'mm' }];
    var chk = '';
    if (S.subsystem === 'cart') {
      if (S.engaged) series.push({ name: 'x_w wall', x: t, y: mm(R.xw), kind: 'aux', unit: 'mm' });
      var lin = !S.friction.on || S.friction.mode === 'off' || S.friction.mode === 'eqvisc';
      if (lin) {
        var K = M.cart.constants(S.p, app.frictionSpec()), ref;
        if (!S.engaged) ref = M.solvers.freeAnalytic(t, K.m, K.k, K.c, S.ic.x0_mm * 1e-3, S.ic.v0_mm_s * 1e-3);
        else if (!/^dc/.test(S.actuator) && !(S.rotor.on && S.actuator === 'stepper')) ref = M.solvers.cartExact(t, R.xw, K, R.x[0], R.v[0], app.recSim.nInner);
        if (ref) {
          var mx = 0, span = 1e-12;
          for (var i = 0; i < t.length; i++) { mx = Math.max(mx, Math.abs(ref[i] - R.x[i])); span = Math.max(span, Math.abs(ref[i])); }
          series.push({ name: S.engaged ? 'exact ZOH (check)' : 'analytic (check)', x: t, y: mm(ref), kind: 'theory', unit: 'mm' });
          chk = '<span>RK4 vs ' + (S.engaged ? 'exact ZOH' : 'closed form') + ': max |Δx| = <b class="mono">' + (mx * 1e3).toExponential(2) + ' mm</b> (' + (mx / span).toExponential(1) + ' of the peak)</span>';
        }
      } else chk = '<span>Coulomb friction is nonlinear: no closed-form check (see the golden tests against the Python twin).</span>';
    }
    P1.setData(series);
    P1.setNote(S.subsystem !== 'cart' ? 'The selected subsystem is not the cart: x stays at rest here (see tabs 2 and 4).' : '');
    info.innerHTML = chk + '<span>ω<sub>n</sub> = <b class="mono">' + d.wn.toFixed(3) + '</b> rad/s</span><span>f<sub>n</sub> = <b class="mono">' + d.fn.toFixed(3) +
      '</b> Hz</span><span>ζ = <b class="mono">' + d.zeta.toFixed(4) + '</b></span><span>c<sub>cr</sub> = <b class="mono">' + d.c_cr.toFixed(3) + '</b> N·s/m</span><span>G₀ = <b class="mono">' + d.G0.toFixed(4) + '</b></span>';
    // three damping cases
    var Tn = 1 / d.fn, Tend = Math.max(2, 8 * Tn), n = Math.round(Tend / 1e-3) + 1, tt = new Float64Array(n), u = new Float64Array(n);
    var x0 = mode === 'free' ? (S.ic.x0_mm || 10) * 1e-3 : 0;
    for (var k = 0; k < n; k++) { tt[k] = k * 1e-3; u[k] = mode === 'step' && tt[k] >= 0.1 ? 0.01 : 0; }
    var cu = S.p.c < d.c_cr ? S.p.c : 0.1 * d.c_cr;
    var cases = [['Underdamped', cu, 'sim'], ['Critical c = c_cr', d.c_cr, 'theory'], ['Overdamped c = 2c_cr', 2 * d.c_cr, 'aux']];
    var ser = [], rows = [];
    cases.forEach(function (cs) {
      var K = { m: d.m, k1: S.p.k1, k: d.k, c: cs[1], Fc: 0, Fs: 0, mode: 'off' };
      var r = M.solvers.cartRK4(tt, u, K, x0, 0, 4);
      ser.push({ name: cs[0] + ' (ζ = ' + (cs[1] / d.c_cr).toFixed(3) + ')', x: tt, y: mm(r.x), kind: cs[2], unit: 'mm' });
      var pl = M.frf.poles({ den: [d.m, cs[1], d.k] });
      var z = cs[1] / d.c_cr;
      rows.push([cs[0], W.num(cs[1], 4, 'N·s/m'), W.num(z, 4), pl.map(function (p) { return W.num(p.re, 2) + (Math.abs(p.im) > 1e-9 ? (p.im > 0 ? ' + ' : ' − ') + W.num(Math.abs(p.im), 2) + 'j' : ''); }).join(', ') + ' rad/s',
        z < 1 ? 'oscillates, decays as e<sup>−ζω<sub>n</sub>t</sup>' : (Math.abs(z - 1) < 1e-9 ? 'fastest return without overshoot (double real pole)' : 'slow return, two real poles')]);
    });
    if (mode === 'step') ser.push({ name: 'x_w (ideal 10 mm step)', x: tt, y: mm(u), kind: 'meas', unit: 'mm' });
    P2.setData(ser);
    P2.setNote(S.p.c >= d.c_cr ? 'The current c is at or above c<sub>cr</sub>, so the "underdamped" case uses c = 0.1 c<sub>cr</sub>.' : 'Underdamped case uses the current c. Friction is switched off for these textbook cases.');
    caseTbl.innerHTML = '';
    caseTbl.appendChild(W.table(['Case', 'c', 'ζ', 'poles s₁,₂', 'character'], rows));
  };

  defs.push(T);
})();
