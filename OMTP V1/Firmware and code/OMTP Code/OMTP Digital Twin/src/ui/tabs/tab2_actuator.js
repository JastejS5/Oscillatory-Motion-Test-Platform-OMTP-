/* =============================================================================
 * ui/tabs/tab2_actuator.js - checkpoint 2: actuator and coupling (brief §6).
 * The OSCAR -> OMTP mapping; wall and cart; the step analysed with the textbook
 * formulas only where valid; the stepper torque check and rotor model (W-M7); the DC
 * motor on its own with its FRFs (W-M8) and connected to the cart (W-M9).
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.ui = OMTP.ui || {};
  var defs = OMTP.ui.tabDefs = OMTP.ui.tabDefs || [];
  var M = OMTP.model, W = OMTP.ui.w, el = W.el;
  function sc(a, f) { var o = new Float64Array(a.length); for (var i = 0; i < a.length; i++) o[i] = a[i] * f; return o; }

  var T = { key: 'actuator', label: '2 Actuator & coupling', title: 'Checkpoint 2: engaged model, stepper, DC motor' };
  var Pw, Perr, Ptq, stepTbl, Pm1, Pm2, Pmb, Pmp, Pc, mInfo, cInfo, tqInfo, errCard, tqCard;

  T.build = function (pane, app) {
    pane.appendChild(el('div', { class: 'card intro', html:
      '<h2>2 · Actuator and coupling</h2>' +
      '<p>The brief\'s engaged model <span class="eq">m ẍ + c ẋ + k x = k<sub>c</sub>(y<sub>m</sub> − x)</span> is the OMTP equation ' +
      '<span class="eq">m ẍ + c ẋ + (k₁ + k₂) x = k₁ x<sub>w</sub></span> with <b>k = k₂, k<sub>c</sub> = k₁, y<sub>m</sub> = x<sub>w</sub></b>. ' +
      'OSCAR had to <i>assume</i> that y<sub>m</sub> is prescribed; on OMTP the stepper makes it physically true while its torque suffices (checked below). ' +
      'Choose the actuator on the left: the statement under it says whether x<sub>w</sub> is prescribed or includes load feedback.</p>' }));
    var c1 = el('div', { class: 'card' }); pane.appendChild(c1);
    Pw = new OMTP.ui.Plot(c1, { title: 'Wall x_w(t) and cart x(t)', xlabel: 't [s]', ylabel: '[mm]', xname: 't', xunit: 's', yunit: 'mm', height: 250 });
    app.timePlots.push(Pw);
    stepTbl = el('div', { id: 't2-step' }); c1.appendChild(stepTbl);
    errCard = el('div', { class: 'card' }); pane.appendChild(errCard);
    Perr = new OMTP.ui.Plot(errCard, { title: 'Stepper rotor model: wall-position error x_w − x_cmd', xlabel: 't [s]', ylabel: 'error [µm]', xname: 't', xunit: 's', yunit: 'µm', height: 180 });
    app.timePlots.push(Perr);
    tqCard = el('div', { class: 'card', id: 't2-torque' }); pane.appendChild(tqCard);
    Ptq = new OMTP.ui.Plot(tqCard, { title: 'Stepper torque check: required torque vs pull-out torque', xlabel: 't [s]', ylabel: 'torque [N·m]', xname: 't', xunit: 's', yunit: 'N·m', height: 200 });
    app.timePlots.push(Ptq);
    tqInfo = el('div', {}); tqCard.appendChild(tqInfo);

    var c3 = el('div', { class: 'card', id: 't2-motor' }); pane.appendChild(c3);
    c3.appendChild(el('h3', { html: 'DC motor on its own <span class="badge b-illustrative">illustrative values</span>' }));
    c3.appendChild(el('p', { class: 'dim', html: 'First-order speed model τ<sub>m</sub>ω̇ + ω = K<sub>m</sub>V (solid) and the full electrical model (dashed), both by the same RK4; ' +
      'θ = ∫ω dt. Voltage from the left panel (Input → Voltage). OMTP has no DC motor: these are the course motor\'s illustrative constants.' }));
    var g = el('div', { class: 'grid2' }); c3.appendChild(g);
    var a = el('div'), b = el('div'); g.appendChild(a); g.appendChild(b);
    Pm1 = new OMTP.ui.Plot(a, { title: 'Motor speed ω(t)', xlabel: 't [s]', ylabel: 'ω [rad/s]', xname: 't', xunit: 's', yunit: 'rad/s', height: 200 });
    Pm2 = new OMTP.ui.Plot(b, { title: 'Motor angle θ(t)', xlabel: 't [s]', ylabel: 'θ [rad]', xname: 't', xunit: 's', yunit: 'rad', height: 200 });
    var g2 = el('div', { class: 'grid2' }); c3.appendChild(g2);
    var a2 = el('div'), b2 = el('div'); g2.appendChild(a2); g2.appendChild(b2);
    Pmb = new OMTP.ui.Plot(a2, { title: 'Motor FRF magnitude', xlabel: 'f [Hz]', ylabel: '|H| [dB]', xlog: true, xname: 'f', xunit: 'Hz', yunit: 'dB', height: 200 });
    Pmp = new OMTP.ui.Plot(b2, { title: 'Motor FRF phase', xlabel: 'f [Hz]', ylabel: 'phase [°]', xlog: true, xname: 'f', xunit: 'Hz', yunit: '°', height: 200 });
    mInfo = el('div', { class: 'kv' }); c3.appendChild(mInfo);

    var c4 = el('div', { class: 'card', id: 't2-connected' }); pane.appendChild(c4);
    c4.appendChild(el('h3', { text: 'DC motor connected to the cart (idealised): a speed source is not a position source' }));
    Pc = new OMTP.ui.Plot(c4, { title: 'Wall position x_w = r_p θ for a constant voltage', xlabel: 't [s]', ylabel: 'x_w [mm]', xname: 't', xunit: 's', yunit: 'mm', height: 220 });
    cInfo = el('div', {}); c4.appendChild(cInfo);
  };

  T.update = function (app) {
    var S = app.S, R = app.rec, t = R.t;
    // wall and cart
    var ser = [{ name: 'x cart (simulated)', x: t, y: sc(R.x, 1e3), kind: 'sim' }, { name: 'x_w wall', x: t, y: sc(R.xw, 1e3), kind: 'aux' }];
    var run = app.replayRun();
    if (run && S.ghost) ser.push({ name: 'x measured (rig run)', x: run.t, y: run.x, kind: 'meas' });
    if (S.rotor.on && S.actuator === 'stepper') ser.push({ name: 'x_cmd commanded', x: t, y: sc(R.xcmd, 1e3), kind: 'theory' });
    Pw.setData(ser);
    Pw.setNote(S.subsystem !== 'cart' || !S.engaged ? 'Engage the wall (left: Coupling → Engaged) to drive the cart with an actuator.' : '');
    // step analysis (textbook formulas only where valid)
    stepTbl.innerHTML = '';
    if (S.subsystem === 'cart' && S.engaged && S.input.type === 'step' && !/^dc/.test(S.actuator)) {
      var st = M.identify.step(t, R.x, R.xw, { mass: M.params.totalMass(S.p) });
      if (st.status === 'ok') {
        var po = st.po, dl = st.decay;
        var rows = [
          ['Static gain G = Δx/Δx<sub>w</sub>', W.num(st.G, 4), 'theory G₀ = k₁/k = ' + W.num(M.params.derived(S.p).G0, 4), 'friction leaves a dead band ±F<sub>s</sub>/k'],
          ['Percent overshoot PO', W.num(po.PO, 2, '%'), 't<sub>p</sub> = ' + W.num(po.tp, 3, 's') + ', wall move ' + W.num(po.moveTime * 1e3, 0, 'ms'), po.validity],
          ['ζ from PO (Eq. 18)', po.status === 'ok' ? W.num(po.zeta, 4) : W.niCell(po.reason), '', po.status === 'ok' ? 'ideal step, 0 < PO < 100 %' : po.reason],
          ['ζ log decrement (tail)', dl.logdec ? W.num(dl.logdec.zeta, 4) : W.niCell(dl.reason), dl.logdec ? dl.logdec.N + ' cycles' : '', dl.logdec ? dl.logdec.validity : ''],
          ['ζ viscous + friction fit', dl.fit && dl.fit.zeta !== undefined ? W.num(dl.fit.zeta, 4) : W.niCell((dl.fit || {}).reason), dl.fit && dl.fit.Fc !== undefined ? 'F<sub>c</sub> = ' + W.num(dl.fit.Fc, 4, 'N') : '', dl.fit ? dl.fit.validity || '' : '']
        ];
        stepTbl.appendChild(el('h4', { text: 'Step analysed like a rig run (textbook step equations only when valid)' }));
        stepTbl.appendChild(W.table(['Quantity', 'Value', 'Evidence', 'Assumption / validity'], rows));
      } else stepTbl.appendChild(W.note('info', 'Step analysis: ' + W.NI + ' (' + st.reason + ').'));
    }
    // rotor model
    errCard.style.display = S.rotor.on && S.actuator === 'stepper' && S.engaged && S.subsystem === 'cart' ? '' : 'none';
    if (errCard.style.display === '') {
      var e = new Float64Array(t.length); for (var i = 0; i < t.length; i++) e[i] = (R.xw[i] - R.xcmd[i]) * 1e6;
      Perr.setData([{ name: 'x_w − x_cmd (rotor model)', x: t, y: e, kind: 'sim' }]);
      var ri = M.stepper.rotorInfo(S.rotor);
      Perr.setNote('Rotor model J<sub>r</sub>θ̈ + Bθ̇ + K<sub>h</sub>(θ − θ<sub>cmd</sub>) = −T<sub>load</sub>, K<sub>h</sub> ≈ T<sub>hold</sub>N<sub>r</sub> = ' + ri.Kh.toFixed(1) + ' N·m/rad, rotor natural frequency f<sub>r</sub> = ' + ri.fr.toFixed(0) + ' Hz (illustrative NEMA 23 values). The error stays far below a microstep (12.5 µm) unless the torque is exceeded.');
    }
    // torque check
    tqCard.style.display = app.torque ? '' : 'none';
    if (app.torque) {
      var tq = app.torque, L = app.L, avail = new Float64Array(t.length);
      for (i = 0; i < t.length; i++) avail[i] = tq.margin[i] * tq.torque[i];
      var miss = { x: [], y: [] };
      for (i = 0; i < t.length; i++) if (tq.margin[i] < 1) { miss.x.push(t[i]); miss.y.push(tq.torque[i]); }
      Ptq.setData([{ name: 'required |T| = |J α + r_p F_belt|', x: t, y: tq.torque, kind: 'sim' }, { name: 'pull-out torque at the rotor speed', x: t, y: avail, kind: 'theory' },
        miss.x.length ? { name: 'predicted missed steps', x: miss.x, y: miss.y, kind: 'aux3', marker: 'x', color: OMTP.ui.plots.css('--warn') } : null]);
      tqInfo.innerHTML = '';
      tqInfo.appendChild(W.note(tq.missed ? 'warn' : 'ok', (tq.missed ? '<b>Torque exceeded</b>: margin ' + tq.minMargin.toFixed(2) + ' at t = ' + tq.atT.toFixed(3) + ' s; the stepper would lose steps and x<sub>w</sub> would no longer be prescribed. '
        : 'Minimum torque margin ' + tq.minMargin.toFixed(2) + ' (at t = ' + tq.atT.toFixed(3) + ' s): x<sub>w</sub> is prescribed. ') +
        'Firmware step limits: ' + (L.aStep * 1e3) + ' mm/s² toward +x, ' + (L.aStepNeg * 1e3) + ' mm/s² toward −x (against the spring preload). <i>' + tq.note + '.</i>'));
    }
    // DC motor alone (always shown)
    var Mo = S.motor, V = S.voltage, Tm = 0.6;
    var fo = M.dcmotor.firstOrder(Mo), h = Math.min(1e-4, fo.tauE / 10);
    var r1 = M.dcmotor.runAlone(Mo, 'first', V, Tm, 1e-4), r2 = M.dcmotor.runAlone(Mo, 'full', V, Tm, h);
    var dec = Math.max(1, Math.round(1e-4 / h));
    function thin(r) { var o = { t: [], w: [], theta: [] }; for (var k = 0; k < r.t.length; k += dec) { o.t.push(r.t[k]); o.w.push(r.w[k]); o.theta.push(r.theta[k]); } return o; }
    var r2t = thin(r2);
    Pm1.setData([{ name: 'ω first-order', x: r1.t, y: r1.w, kind: 'sim' }, { name: 'ω full (L, R)', x: r2t.t, y: r2t.w, kind: 'theory' }]);
    Pm2.setData([{ name: 'θ first-order', x: r1.t, y: r1.theta, kind: 'sim' }, { name: 'θ full (L, R)', x: r2t.t, y: r2t.theta, kind: 'theory' }]);
    var f = M.frf.logspace(0.1, 1000, 300), bs = M.frf.bode(M.frf.subsystem('motorSpeed', S.p, fo), f), ba = M.frf.bode(M.frf.subsystem('motorAngle', S.p, fo), f);
    Pmb.setData([{ name: 'ω/V = K_m/(τ_m s + 1)', x: f, y: bs.dB, kind: 'sim', unit: 'dB' }, { name: 'θ/V = K_m/(s(τ_m s + 1))', x: f, y: ba.dB, kind: 'aux', unit: 'dB' }]);
    Pmp.setData([{ name: 'ω/V', x: f, y: bs.phaseDeg, kind: 'sim', unit: '°' }, { name: 'θ/V (integrator: starts at −90°)', x: f, y: ba.phaseDeg, kind: 'aux', unit: '°' }]);
    mInfo.innerHTML = '<span>K<sub>m</sub> = K<sub>t</sub>/(RB + K<sub>t</sub>K<sub>b</sub>) = <b class="mono">' + fo.Km.toFixed(3) + '</b> rad/s/V</span><span>τ<sub>m</sub> = RJ/(RB + K<sub>t</sub>K<sub>b</sub>) = <b class="mono">' + (fo.tau * 1e3).toFixed(2) +
      '</b> ms</span><span>corner f = 1/(2πτ<sub>m</sub>) = <b class="mono">' + (1 / (2 * Math.PI * fo.tau)).toFixed(2) + '</b> Hz</span><span>τ<sub>e</sub> = L/R = <b class="mono">' + (fo.tauE * 1e3).toFixed(3) + '</b> ms (neglected by the 1st-order model)</span>';
    // DC motor connected
    var base = app.simConfig(null, { subsystem: 'cart', engaged: true, friction: { mode: 'off' }, voltage: { type: 'step', V0: V.type === 'step' ? V.V0 : 0.5, t0: 0.2, f: 1 } });
    var Tc = 2.5, ro = new M.sim.Sim(Object.assign({}, base, { actuator: 'dc_open' })).run(Tc);
    var simL = new M.sim.Sim(Object.assign({}, base, { actuator: 'dc_load' })), rl = simL.run(Tc);
    var lim = app.L.travel * 1e3, tl = [0, Tc];
    Pc.setData([{ name: 'open loop (no load feedback)', x: ro.t, y: sc(ro.xw, 1e3), kind: 'sim' }, { name: 'with load feedback k₁(x_w − x)', x: rl.t, y: sc(rl.xw, 1e3), kind: 'aux' },
      { name: 'cart x (load feedback)', x: rl.t, y: sc(rl.x, 1e3), kind: 'sensor' },
      { name: 'travel limit ±' + lim.toFixed(0) + ' mm', x: tl, y: [lim, lim], kind: 'theory' }, { name: '−limit', x: tl, y: [-lim, -lim], kind: 'theory', nolegend: true }]);
    var oHit = null; for (i = 0; i < ro.lim.length; i++) if (ro.lim[i]) { oHit = ro.t[i]; break; }
    cInfo.innerHTML = '';
    cInfo.appendChild(W.note('info', 'A constant ' + base.voltage.V0 + ' V step makes the motor turn at a constant <b>speed</b>, so x<sub>w</sub> = r<sub>p</sub>θ ramps until the wall ' +
      (oHit !== null ? '<b>hits its end stop at t = ' + oHit.toFixed(2) + ' s</b>' : 'keeps moving') + ' (open loop). With load feedback the spring torque r<sub>p</sub>k₁(x<sub>w</sub> − x) slows it ' +
      (simL.hitLimitAt !== null ? 'but it still reaches the stop.' : 'until it stalls where the motor torque balances the spring.') +
      ' The motor is a speed (integrating) source, not a position source: a PWM-to-cart measurement (OSCAR Lab 2) is therefore <b>not</b> a clean y<sub>m</sub>-to-cart FRF, and this page does not predict PWM-to-cart from the prescribed-y<sub>m</sub> model.'));
  };

  defs.push(T);
})();
