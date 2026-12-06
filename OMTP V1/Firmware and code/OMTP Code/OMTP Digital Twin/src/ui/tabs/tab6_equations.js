/* =============================================================================
 * ui/tabs/tab6_equations.js - the Equations tab (W-E1 to W-E4): for each subsystem the
 * FBD in words, the ODE, the first-order state equations, the transfer function and the
 * live parameter values substituted in, in native MathML; SVG free-body diagrams; the
 * OSCAR-to-OMTP mapping; assumptions and limits; the numerical method.
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.ui = OMTP.ui || {};
  var defs = OMTP.ui.tabDefs = OMTP.ui.tabDefs || [];
  var M = OMTP.model, el = OMTP.ui.w.el;

  /* tiny MathML builders */
  function mi(s) { return '<mi>' + s + '</mi>'; }
  function mn(v, d) { return '<mn>' + (typeof v === 'number' ? (d === undefined && Number.isInteger(v) ? String(v) : fmt(v, d)) : v) + '</mn>'; }
  function mo(s) { return '<mo>' + s + '</mo>'; }
  function r() { return '<mrow>' + Array.prototype.join.call(arguments, '') + '</mrow>'; }
  function frac(a, b) { return '<mfrac>' + r(a) + r(b) + '</mfrac>'; }
  function sub(a, b) { return '<msub>' + r(a) + r(b) + '</msub>'; }
  function sup(a, b) { return '<msup>' + r(a) + r(b) + '</msup>'; }
  function dot(a) { return '<mover accent="true">' + r(a) + '<mo>˙</mo></mover>'; }
  function ddot(a) { return '<mover accent="true">' + r(a) + '<mo>¨</mo></mover>'; }
  function sqrt(a) { return '<msqrt>' + a + '</msqrt>'; }
  function par(a) { return mo('(') + a + mo(')'); }
  function math(a) { return '<math display="block">' + a + '</math>'; }
  function fmt(v, d) {
    if (!isFinite(v)) return '–';
    var a = Math.abs(v);
    if (a !== 0 && (a < 1e-3 || a >= 1e5)) { var e = v.toExponential(d === undefined ? 3 : d).split('e'); return e[0] + '×10^' + (+e[1]); }
    return v.toFixed(d === undefined ? (a >= 100 ? 1 : a >= 1 ? 3 : 4) : d);
  }
  var x = mi('x'), xw = sub(mi('x'), mi('w')), k1 = sub(mi('k'), mn(1)), k2 = sub(mi('k'), mn(2)), Ff = sub(mi('F'), mi('f')), Fc = sub(mi('F'), mi('c'));

  var T = { key: 'equations', label: 'ƒ Equations', title: 'Free-body diagrams, ODEs, state equations, transfer functions' };
  var body;
  T.build = function (pane) { body = el('div', { class: 'eqs' }); pane.appendChild(body); };

  function fbd(engaged) {
    var w = 460, h = 150;
    return '<svg viewBox="0 0 ' + w + ' ' + h + '" width="' + w + '" height="' + h + '" class="fbd" role="img" aria-label="Free-body diagram of the cart, ' + (engaged ? 'engaged' : 'disengaged') + '">' +
      '<defs><marker id="ah' + (engaged ? 1 : 0) + '" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="currentColor"/></marker></defs>' +
      '<rect x="180" y="45" width="100" height="55" fill="none" stroke="currentColor" stroke-width="1.5"/><text x="230" y="77" text-anchor="middle" font-size="14" font-style="italic">m</text>' +
      '<g stroke="currentColor" stroke-width="1.5" marker-end="url(#ah' + (engaged ? 1 : 0) + ')">' +
      '<line x1="180" y1="58" x2="110" y2="58"/><line x1="180" y1="76" x2="110" y2="76"/><line x1="180" y1="94" x2="110" y2="94"/>' +
      '<line x1="280" y1="72" x2="350" y2="72"/>' + '<line x1="230" y1="45" x2="230" y2="15" stroke-dasharray="3 2"/></g>' +
      '<text x="105" y="62" text-anchor="end" font-size="12">k₂x</text><text x="105" y="80" text-anchor="end" font-size="12">cẋ</text><text x="105" y="98" text-anchor="end" font-size="12">F_f = F_c sgn ẋ</text>' +
      (engaged ? '<text x="355" y="76" font-size="12">k₁(x_w − x)</text>' : '<text x="355" y="70" font-size="12">k₁(0 − x)</text><text x="355" y="86" font-size="10" opacity="0.7">wall locked, x_w = 0</text>') +
      (!engaged ? '' : '') + '<text x="236" y="14" font-size="11">N, mg (vertical, cancel)</text>' +
      '<line x1="190" y1="130" x2="260" y2="130" stroke="currentColor" marker-end="url(#ah' + (engaged ? 1 : 0) + ')"/><text x="265" y="134" font-size="12">+x</text>' +
      '</svg>';
  }

  T.update = function (app) {
    var S = app.S, p = S.p, d = M.params.derived(p), fo = M.dcmotor.firstOrder(S.motor), wa = 2 * Math.PI * S.sens.fa, tau = S.sens.R * S.sens.C;
    var html = '';
    html += '<div class="card"><h2>ƒ · Equations</h2><p>Every equation below is implemented in <code>src/model/*.js</code> (plain JavaScript, header comments give the equation numbers) and integrated by the team\'s own RK4. ' +
      'Values in the "substituted" lines are the <b>live</b> parameters from the left panel (' + S.preset + ').</p></div>';
    // cart
    html += '<div class="card"><h3>Cart (checkpoint 1) - report Eq. 1-5</h3><div class="grid2"><div>' + fbd(false) + '<div class="dim">Disengaged (free response)</div></div><div>' + fbd(true) + '<div class="dim">Engaged (wall driven by the actuator)</div></div></div>' +
      '<p><b>FBD in words.</b> x is the cart position, positive toward the moving wall. Spring k₁ joins the cart to the moving wall at x<sub>w</sub> and pulls with k₁(x<sub>w</sub> − x); spring k₂ joins it to the fixed wall and pulls back with −k₂x (both springs pre-tensioned, never slack). ' +
      'Viscous damping c (the eddy-current damper when fitted) acts to ground, −cẋ. Friction F<sub>f</sub> from the wheels and the mouse plate opposes the motion. Weight and normal force are vertical and cancel.</p>' +
      math(r(mi('m'), ddot(x), mo('+'), mi('c'), dot(x), mo('+'), Ff, mo('+'), par(r(k1, mo('+'), k2)), x, mo('='), k1, xw, par(mi('t')))) +
      '<p>First-order state equations, x₁ = x, x₂ = ẋ:</p>' +
      math(r(sub(dot(mi('x')), mn(1)), mo('='), sub(mi('x'), mn(2)), mo(','), mspace(), sub(dot(mi('x')), mn(2)), mo('='), frac(r(k1, xw, mo('−'), par(r(k1, mo('+'), k2)), sub(mi('x'), mn(1)), mo('−'), mi('c'), sub(mi('x'), mn(2)), mo('−'), Ff), mi('m')))) +
      math(r(sub(mi('ω'), mi('n')), mo('='), sqrt(frac(r(k1, mo('+'), k2), mi('m'))), mo(','), mspace(), mi('ζ'), mo('='), frac(mi('c'), r(mn(2), sqrt(r(par(r(k1, mo('+'), k2)), mi('m'))))), mo(','), mspace(), sub(mi('G'), mn(0)), mo('='), frac(k1, r(k1, mo('+'), k2)), mo(','), mspace(),
        sub(mi('c'), mi('cr')), mo('='), mn(2), sqrt(r(mi('k'), mi('m'))))) +
      '<p>Transfer function (wall input, friction off):</p>' + math(r(frac(r(mi('X'), par(mi('s'))), r(sub(mi('X'), mi('w')), par(mi('s')))), mo('='), frac(k1, r(mi('m'), sup(mi('s'), mn(2)), mo('+'), mi('c'), mi('s'), mo('+'), k1, mo('+'), k2)))) +
      '<p class="subst"><b>Substituted:</b> m = ' + d.m.toFixed(4) + ' kg, k₁ = ' + p.k1.toFixed(2) + ' N/m, k₂ = ' + p.k2.toFixed(2) + ' N/m, c = ' + p.c.toFixed(4) + ' N·s/m, F<sub>c</sub> = ' + p.Fc.toFixed(4) + ' N</p>' +
      math(r(mn(d.m, 4), ddot(x), mo('+'), mn(p.c, 4), dot(x), mo('+'), Ff, mo('+'), mn(d.k, 2), x, mo('='), mn(p.k1, 2), xw)) +
      math(r(sub(mi('ω'), mi('n')), mo('='), mn(d.wn, 3), mtext(' rad/s'), mo(','), mspace(), sub(mi('f'), mi('n')), mo('='), mn(d.fn, 3), mtext(' Hz'), mo(','), mspace(), mi('ζ'), mo('='), mn(d.zeta, 5), mo(','), mspace(), sub(mi('G'), mn(0)), mo('='), mn(d.G0, 4), mo(','), mspace(), sub(mi('c'), mi('cr')), mo('='), mn(d.c_cr, 3), mtext(' N·s/m'))) +
      math(r(frac(mi('X'), sub(mi('X'), mi('w'))), mo('='), frac(mn(p.k1, 2), r(mn(d.m, 4), sup(mi('s'), mn(2)), mo('+'), mn(p.c, 4), mi('s'), mo('+'), mn(d.k, 2))))) + '</div>';
    // friction
    html += '<div class="card"><h3>Friction (checkpoint 4, brief §8.1)</h3>' +
      math(r(mtext('Coulomb with stiction: '), Ff, mo('='), Fc, mo('sgn'), par(dot(x)), mo(';'), mspace(), mtext('stuck while '), mo('|'), k1, xw, mo('−'), mi('k'), x, mo('|'), mo('≤'), sub(mi('F'), mi('s')), mo('='), mn(p.Fc * (p.FsRatio || 1), 4), mtext(' N'))) +
      math(r(mtext('Equivalent viscous: '), sub(mi('c'), mi('eq')), mo('='), mi('c'), mo('+'), frac(r(mn(4), Fc), r(mi('π'), mi('ω'), mi('X'))), mspace(), mtext('(amplitude dependent)'))) +
      math(r(mtext('Smooth: '), Ff, mo('='), Fc, mo('tanh'), par(frac(dot(x), sub(mi('v'), mi('s')))), mo(','), mspace(), sub(mi('v'), mi('s')), mo('='), mn(1), mtext(' mm/s'))) +
      math(r(mtext('Decay with both: '), sub(mi('X'), r(mi('i'), mo('+'), mn(1))), mo('='), mi('r'), sub(mi('X'), mi('i')), mo('−'), mi('d'), mo(','), mspace(), mi('r'), mo('='), sup(mi('e'), r(mo('−'), sub(mi('δ'), mi('viscous')))), mo(','), mspace(), mi('d'), mo('='), frac(r(mn(4), Fc), mi('k')))) + '</div>';
    // coupling
    html += '<div class="card"><h3>Actuator and coupling (checkpoint 2) - OSCAR → OMTP mapping</h3>' +
      math(r(mtext('OSCAR: '), mi('m'), ddot(x), mo('+'), mi('c'), dot(x), mo('+'), mi('k'), x, mo('='), sub(mi('k'), mi('c')), par(r(sub(mi('y'), mi('m')), mo('−'), x)), mspace(), mo('⇔'), mspace(), mtext('OMTP: '), mi('k'), mo('='), k2, mo(','), sub(mi('k'), mi('c')), mo('='), k1, mo(','), sub(mi('y'), mi('m')), mo('='), xw)) +
      '<p>OSCAR had to <i>assume</i> y<sub>m</sub> was prescribed (a DC motor is a speed source and feels the load). OMTP drives the wall with a <b>stepper</b> through a belt (r<sub>p</sub> = 40 mm/2π = 6.37 mm): the rotor is held at the commanded microstep by a stiff magnetic spring ' +
      '(K<sub>h</sub> ≈ T<sub>hold</sub>N<sub>r</sub>, rotor f<sub>r</sub> ≈ ' + M.stepper.rotorInfo(S.rotor).fr.toFixed(0) + ' Hz ≫ f<sub>n</sub>), so x<sub>w</sub>(t) is the commanded trajectory as long as the required torque stays below the pull-out torque (tab 2 checks it). ' +
      'Rig limits from config.h: travel ±' + (app.L.travel * 1e3) + ' mm, step ≤ ' + (app.L.vStep * 1e3) + ' mm/s, ' + (app.L.aStep * 1e3) + ' mm/s² (+x), ' + (app.L.aStepNeg * 1e3) + ' mm/s² (−x).</p>' +
      math(r(mtext('Stepper rotor (optional): '), sub(mi('J'), mi('r')), ddot(mi('θ')), mo('+'), mi('B'), dot(mi('θ')), mo('+'), sub(mi('K'), mi('h')), par(r(mi('θ'), mo('−'), sub(mi('θ'), mi('cmd')))), mo('='), mo('−'), sub(mi('T'), mi('load')), mo(','), mspace(), sub(mi('T'), mi('load')), mo('='), sub(mi('r'), mi('p')), k1, par(r(xw, mo('−'), x)))) + '</div>';
    // DC motor
    html += '<div class="card"><h3>DC motor (brief §6) <span class="badge b-illustrative">illustrative values</span></h3>' +
      '<p><b>FBD in words.</b> Armature circuit: the voltage V drives current i through R and L against the back-emf K<sub>b</sub>ω. Rotor: the torque K<sub>t</sub>i accelerates the inertia J against viscous friction Bω and the load torque T<sub>load</sub>.</p>' +
      math(r(mi('L'), frac(r(mi('d'), mi('i')), r(mi('d'), mi('t'))), mo('+'), mi('R'), mi('i'), mo('+'), sub(mi('K'), mi('b')), mi('ω'), mo('='), mi('V'), mo(','), mspace(), mi('J'), dot(mi('ω')), mo('+'), mi('B'), mi('ω'), mo('='), sub(mi('K'), mi('t')), mi('i'), mo('−'), sub(mi('T'), mi('load')), mo(','), mspace(), dot(mi('θ')), mo('='), mi('ω'))) +
      math(r(mtext('L → 0: '), sub(mi('τ'), mi('m')), dot(mi('ω')), mo('+'), mi('ω'), mo('='), sub(mi('K'), mi('m')), mi('V'), mo(','), mspace(), sub(mi('K'), mi('m')), mo('='), frac(sub(mi('K'), mi('t')), r(mi('R'), mi('B'), mo('+'), sub(mi('K'), mi('t')), sub(mi('K'), mi('b')))), mo(','), mspace(), sub(mi('τ'), mi('m')), mo('='), frac(r(mi('R'), mi('J')), r(mi('R'), mi('B'), mo('+'), sub(mi('K'), mi('t')), sub(mi('K'), mi('b')))))) +
      math(r(frac(mi('Ω'), mi('V')), mo('='), frac(sub(mi('K'), mi('m')), r(sub(mi('τ'), mi('m')), mi('s'), mo('+'), mn(1))), mo(','), mspace(), frac(mi('Θ'), mi('V')), mo('='), frac(sub(mi('K'), mi('m')), r(mi('s'), par(r(sub(mi('τ'), mi('m')), mi('s'), mo('+'), mn(1))))), mspace(), mtext('(pole at s = 0: a speed source)'))) +
      math(r(mtext('Connected: '), xw, mo('='), sub(mi('r'), mi('p')), mi('θ'), mo(','), mspace(), sub(mi('T'), mi('load')), mo('='), sub(mi('r'), mi('p')), k1, par(r(xw, mo('−'), x)), mspace(), mtext('(load feedback option)'))) +
      '<p class="subst"><b>Substituted:</b> R = ' + S.motor.R + ' Ω, L = ' + (S.motor.L * 1e3).toFixed(3) + ' mH, K<sub>t</sub> = ' + S.motor.Kt + ' N·m/A, K<sub>b</sub> = ' + S.motor.Kb + ' V·s/rad, J = ' + S.motor.J.toExponential(2) + ' kg·m², B = ' + S.motor.B.toExponential(2) + ' N·m·s/rad</p>' +
      math(r(sub(mi('K'), mi('m')), mo('='), mn(fo.Km, 3), mtext(' rad/s/V'), mo(','), mspace(), sub(mi('τ'), mi('m')), mo('='), mn(fo.tau * 1e3, 3), mtext(' ms'), mo(','), mspace(), frac(mi('Ω'), mi('V')), mo('='), frac(mn(fo.Km, 3), r(mn(fo.tau, 5), mi('s'), mo('+'), mn(1))))) + '</div>';
    // sensors
    html += '<div class="card"><h3>Virtual accelerometer and RC filter (brief §8.2-8.3)</h3><p><i>Simulated sensor-model parameters, not the rig\'s hardware; the RC filter is a virtual analog block, not a circuit on the mouse.</i> ' +
      'FBD of the seismic mass m<sub>a</sub> on the cart: spring and damper to the cart housing; z is its displacement relative to the housing.</p>' +
      math(r(ddot(mi('z')), mo('+'), mn(2), sub(mi('ζ'), mi('a')), sub(mi('ω'), mi('a')), dot(mi('z')), mo('+'), sup(sub(mi('ω'), mi('a')), mn(2)), mi('z'), mo('='), mo('−'), ddot(x), mo(','), mspace(), mover('a'), mo('='), mo('−'), sup(sub(mi('ω'), mi('a')), mn(2)), mi('z'), mo(','), mspace(),
        sub(mi('τ'), mi('f')), sub(dot(mi('y')), mi('f')), mo('+'), sub(mi('y'), mi('f')), mo('='), mover('a'), mo(','), mspace(), sub(mi('τ'), mi('f')), mo('='), mi('R'), mi('C'))) +
      math(r(frac(mover('A'), mi('A')), mo('='), frac(sup(sub(mi('ω'), mi('a')), mn(2)), r(sup(mi('s'), mn(2)), mo('+'), mn(2), sub(mi('ζ'), mi('a')), sub(mi('ω'), mi('a')), mi('s'), mo('+'), sup(sub(mi('ω'), mi('a')), mn(2)))), mo(','), mspace(), frac(mi('Y'), mi('U')), mo('='), frac(mn(1), r(sub(mi('τ'), mi('f')), mi('s'), mo('+'), mn(1))), mo(','), mspace(), sub(mi('f'), mi('c')), mo('='), frac(mn(1), r(mn(2), mi('π'), mi('R'), mi('C'))))) +
      '<p class="subst"><b>Substituted:</b> f<sub>a</sub> = ' + S.sens.fa.toFixed(1) + ' Hz (ω<sub>a</sub> = ' + wa.toFixed(1) + ' rad/s), ζ<sub>a</sub> = ' + S.sens.zetaA + ', R = ' + (S.sens.R / 1e3).toFixed(2) + ' kΩ, C = ' + (S.sens.C * 1e6).toFixed(3) + ' µF → τ<sub>f</sub> = ' + (tau * 1e3).toFixed(3) + ' ms, f<sub>c</sub> = ' + (1 / (2 * Math.PI * tau)).toFixed(2) + ' Hz</p>' +
      '<p>Rig substitute: acceleration from the mouse position by double differentiation; noise floor of the central difference σ<sub>a</sub> ≈ √6·(q/√12)/T<sub>s</sub>², q = 25.4/CPI mm.</p></div>';
    // numerical method
    html += '<div class="card"><h3>Numerical method (brief §2, §5)</h3>' +
      math(r(sub(mi('k'), mn(1)), mo('='), mi('f'), par(r(mi('t'), mo(','), mi('y'))), mo(','), mspace(), sub(mi('k'), mn(2)), mo('='), mi('f'), par(r(mi('t'), mo('+'), frac(mi('h'), mn(2)), mo(','), mi('y'), mo('+'), frac(mi('h'), mn(2)), sub(mi('k'), mn(1)))), mo(','), mspace(), sub(mi('k'), mn(3)), mo('='), mi('f'), par(r(mi('t'), mo('+'), frac(mi('h'), mn(2)), mo(','), mi('y'), mo('+'), frac(mi('h'), mn(2)), sub(mi('k'), mn(2)))), mo(','), mspace(),
        sub(mi('k'), mn(4)), mo('='), mi('f'), par(r(mi('t'), mo('+'), mi('h'), mo(','), mi('y'), mo('+'), mi('h'), sub(mi('k'), mn(3)))))) +
      math(r(mi('y'), par(r(mi('t'), mo('+'), mi('h'))), mo('='), mi('y'), mo('+'), frac(mi('h'), mn(6)), par(r(sub(mi('k'), mn(1)), mo('+'), mn(2), sub(mi('k'), mn(2)), mo('+'), mn(2), sub(mi('k'), mn(3)), mo('+'), sub(mi('k'), mn(4)))), mo(','), mspace(), mi('h'), mo('≤'), frac(mn(1), r(mn(50), sub(mi('f'), mi('max')))))) +
      '<p>Fixed step h = 0.25 ms by default (four steps per 1 kHz sample), smaller when a fast block is on (current: h = ' + (app.recSim ? (app.recSim.h * 1e3).toFixed(4) : '–') + ' ms). Coulomb friction is held constant over a step with the sign of ẋ; when ẋ changes sign inside a step the cart stops at the interpolated instant ẋ = 0 and stays stuck while the net spring force is within ±F<sub>s</sub> (identical to the Python twin). ' +
      'The exact matrix-exponential (zero-order-hold) solution is used only as a check (tab 1).</p></div>';
    // assumptions
    html += '<div class="card"><h3>Assumptions and limits</h3><ul>' +
      '<li>Linear springs, pre-tensioned so they never go slack within ±35 mm of wall travel.</li>' +
      '<li>Rigid, prescribed wall motion while the stepper torque suffices (above it the stepper loses steps; tab 2).</li>' +
      '<li>Viscous damping acts to ground (no numerator zero); the eddy-current damper adds to c.</li>' +
      '<li>Coulomb friction from the wheels and the mouse plate, F<sub>s</sub> = F<sub>c</sub> unless set; it changed between sessions on the rig.</li>' +
      '<li>The mouse adds a delay (' + ((OMTP.data.runs && OMTP.data.runs[0] && OMTP.data.runs[0].phase_delay_s * 1e3) || 3).toFixed(1) + ' ms on the PC) and quantisation to 25.4/CPI mm (0.032 mm at 800 CPI).</li>' +
      '<li>Nominal vs identified: k₁, k₂, c, F<sub>c</sub> are identified with the moving mass <b>estimated</b> at ' + d.m.toFixed(3) + ' kg from parts; they scale with it until the mass-scaling runs are done.</li>' +
      '<li>The DC motor, accelerometer, RC filter and stepper torque curve use illustrative / simulated values (OMTP has none of these as hardware).</li></ul></div>';
    body.innerHTML = html;
  };
  function mspace() { return '<mspace width="1em"/>'; }
  function mtext(s) { return '<mtext>' + s + '</mtext>'; }
  function mover(s) { return '<mover accent="true"><mi>' + s.toLowerCase() + '</mi><mo>^</mo></mover>'.replace('<mi>' + s.toLowerCase() + '</mi>', '<mi>' + s + '</mi>'); }

  defs.push(T);
})();
