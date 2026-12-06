/* =============================================================================
 * ui/tour.js - the guided tour (W-U6): walks a grader through the rubric in order,
 * highlighting the relevant controls. Skippable (Esc / Skip) and restartable.
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.ui = OMTP.ui || {};
  var el = function (t, a, k) { return OMTP.ui.w.el(t, a, k); };

  function tabIndex(app, key) { for (var i = 0; i < app.tabs.length; i++) if (app.tabs[i].key === key) return i; return 0; }

  var STEPS = [
    { tab: 'equations', sel: '#tab-equations .fbd', title: '1 · The model', text: 'Free-body diagram → ODE m ẍ + c ẋ + F_f + (k₁+k₂) x = k₁ x_w → first-order state equations, with the live parameter values substituted. The code in src/model/ implements exactly these equations.' },
    { tab: 'unpowered', sel: '#t1-cases', title: '2 · Free response and damping cases', text: 'Disengaged (wall locked), the cart is released from x₀. The RK4 result is checked against the closed form. Below: under-, critically and over-damped responses overlaid (brief §5).',
      apply: function (S) { S.subsystem = 'cart'; S.engaged = false; S.friction.on = false; S.ic.x0_mm = 10; } },
    { tab: 'actuator', sel: '#c-subsystem', title: '3 · Engaged step', text: 'Engaged, the stepper prescribes x_w (k = k₂, k_c = k₁, y_m = x_w). A 30 mm trapezoidal step with the rig\'s speed and acceleration limits; the step table uses the textbook formulas only where they are valid.',
      apply: function (S) { S.subsystem = 'cart'; S.engaged = true; S.actuator = 'stepper'; S.input.type = 'step'; S.input.A_mm = 0; S.input.B_mm = 30; S.friction.on = true; S.friction.mode = 'coulomb'; } },
    { tab: 'actuator', sel: '#t2-motor', title: '4 · DC motor', text: 'The DC motor on its own: first-order and full electrical models, ω and θ responses, and the FRFs ω/V and θ/V (θ/V starts at −90°: an integrator). Below it, connected to the wall: a constant voltage runs the wall into its end stop - a speed source is not a position source.' },
    { tab: 'frequency', sel: '#t3-readout', title: '5 · FRF and pointwise readout', text: 'Click any frequency on the Bode plot: M, φ, r² = 1 − cos φ/M, ωn and ζ appear with the validity note. Shift-click to collect several points; for the ideal model they agree. Rig sweep points are overlaid.' },
    { tab: 'frequency', sel: '#t3-splane', title: '6 · Poles', text: 'The s-plane updates live with the parameters: cart, accelerometer, motor and filter poles, with the ωn circle and the ζ line. Hover a pole for σ, ωd, ζ, ωn.' },
    { tab: 'sensors', sel: '#c-friction', title: '7 · Friction', text: 'Friction ON/OFF, equivalent viscous (required), Coulomb with stiction, smooth. Tab 4\'s friction study compares PO, log decrement and the viscous + friction fit with their assumptions, and the effect of amplitude.' },
    { tab: 'sensors', sel: '#t4-demo', title: '8 · Accelerometer, RC and the required demonstration', text: 'The virtual accelerometer and RC filter run on the same RK4. The demonstration: a model parameter changes the real motion; a sensor parameter changes only the reported signal (x unchanged).' },
    { tab: 'rigdata', sel: '#t5-runs', title: '9 · Rig overlay and validation', text: 'Select a rig run: its x_cmd is replayed through the model, the ghost cart replays the measurement, and the residual, metrics, model ladder, validation table, cross-validation and mass scaling follow.',
      apply: function (S, app) { S.subsystem = 'cart'; S.engaged = true; S.actuator = 'stepper'; S.input.type = 'replay'; S.friction.on = true; S.friction.mode = 'coulomb'; } }
  ];

  var cur = -1, box = null, ring = null, appRef = null;

  function start(app) { appRef = app; show(0); }
  function stop() { cur = -1; if (box) box.remove(); if (ring) ring.remove(); box = ring = null; }
  function show(i) {
    var app = appRef;
    if (i < 0 || i >= STEPS.length) { stop(); return; }
    cur = i;
    var s = STEPS[i];
    if (s.apply) { s.apply(app.S, app); app.refreshControls(); app.compute(); }
    app.showTab(tabIndex(app, s.tab));
    if (!box) {
      box = el('div', { class: 'tour', role: 'dialog', 'aria-label': 'Guided tour' });
      ring = el('div', { class: 'tour-ring' });
      document.body.appendChild(ring); document.body.appendChild(box);
    }
    box.innerHTML = '';
    box.appendChild(el('div', { class: 'tour-step', text: 'Step ' + (i + 1) + ' of ' + STEPS.length }));
    box.appendChild(el('h3', { text: s.title }));
    box.appendChild(el('p', { text: s.text }));
    var nav = el('div', { class: 'btnrow' });
    nav.appendChild(el('button', { class: 'btn small ghost', text: 'Skip tour', onclick: stop }));
    if (i > 0) nav.appendChild(el('button', { class: 'btn small', text: '← Back', onclick: function () { show(i - 1); } }));
    nav.appendChild(el('button', { class: 'btn small primary', id: 'tour-next', text: i === STEPS.length - 1 ? 'Finish' : 'Next →', onclick: function () { show(i + 1); } }));
    box.appendChild(nav);
    setTimeout(function () { place(s); }, 60);
  }
  function place(s) {
    var t = document.querySelector(s.sel);
    if (!t || !box) return;
    if (t.tagName === 'DETAILS') t.open = true;
    t.scrollIntoView({ block: 'center', behavior: 'smooth' });
    setTimeout(function () {
      if (!box) return;
      var r = t.getBoundingClientRect();
      ring.style.left = (r.left - 6) + 'px'; ring.style.top = (r.top - 6) + 'px'; ring.style.width = (r.width + 12) + 'px'; ring.style.height = (r.height + 12) + 'px';
      var bw = box.offsetWidth, bh = box.offsetHeight, x = r.right + 16, y = Math.max(10, r.top);
      if (x + bw > window.innerWidth - 10) x = Math.max(10, r.left - bw - 16);
      if (x < 10 || (x + bw > r.left && x < r.right)) { x = Math.min(window.innerWidth - bw - 10, Math.max(10, r.left)); y = r.bottom + 12; if (y + bh > window.innerHeight - 10) y = Math.max(10, r.top - bh - 12); }
      box.style.left = x + 'px'; box.style.top = Math.min(y, window.innerHeight - bh - 10) + 'px';
    }, 350);
  }
  window.addEventListener('resize', function () { if (cur >= 0) place(STEPS[cur]); });
  window.addEventListener('scroll', function () { if (cur >= 0 && ring) { var t = document.querySelector(STEPS[cur].sel); if (t) { var r = t.getBoundingClientRect(); ring.style.top = (r.top - 6) + 'px'; ring.style.left = (r.left - 6) + 'px'; } } }, true);

  OMTP.ui.tour = { start: start, stop: stop, STEPS: STEPS, show: function (i) { show(i); } };
})();
