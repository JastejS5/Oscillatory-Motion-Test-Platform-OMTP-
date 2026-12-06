/* =============================================================================
 * model/actuator_dcmotor.js - the course's DC motor (brief §6), runnable on its own
 * and (idealised) connected to the cart. OMTP itself has NO DC motor: these default
 * constants are ILLUSTRATIVE course values, not rig hardware.
 *
 * Full electrical model (report Eq. 10):
 *   L di/dt + R i + K_b w = V                      (armature circuit)
 *   J dw/dt + B w = K_t i - T_load                 (rotor)
 *   dtheta/dt = w
 * Neglecting L (fast electrical pole) gives the first-order speed model (Eq. 11):
 *   tau_m dw/dt + w = K_m V,   K_m = K_t / (R B + K_t K_b),  tau_m = R J / (R B + K_t K_b)
 * Transfer functions:  w/V = K_m / (tau_m s + 1),   theta/V = K_m / (s (tau_m s + 1))
 *   (theta/V has a pole at s = 0: its phase starts at -90 deg - a speed source, not a position source).
 * Connected to the wall through the belt pulley (Eq. 12): x_w = r_p theta, r_p = 40 mm / (2 pi);
 *   open loop: no load feedback (y_m prescribed from theta);
 *   load feedback: T_load = r_p k1 (x_w - x)  (the spring force acts back on the motor).
 * The wall stops at its travel limit (+-35 mm): a constant voltage runs it into the stop.
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.model = OMTP.model || {};
  var solvers = OMTP.model.solvers;

  /* Illustrative course DC motor (SI): R [ohm], L [H], K_t [N m/A], K_b [V s/rad], J [kg m^2], B [N m s/rad] */
  var DEFAULT = { R: 2.0, L: 0.5e-3, Kt: 0.05, Kb: 0.05, J: 2.0e-5, B: 1.0e-5, rp: 0.04 / (2 * Math.PI), Vmax: 12 };

  /* K_m [rad/s/V] and tau_m [s] of the first-order model from the full model's constants. */
  function firstOrder(M) {
    var den = M.R * M.B + M.Kt * M.Kb;
    return { Km: M.Kt / den, tau: M.R * M.J / den, tauE: M.L / M.R };
  }

  /* Voltage input V(t) [V]: {type: 'step'|'sine', V0, f [Hz], t0 [s]} */
  function voltage(spec) {
    if (spec.type === 'sine') return function (t) { return t < spec.t0 ? 0 : spec.V0 * Math.sin(2 * Math.PI * spec.f * (t - spec.t0)); };
    return function (t) { return t < spec.t0 ? 0 : spec.V0; };
  }

  /* Motor alone (no load), by RK4.
   * model 'first': y = [w, theta],     w' = (K_m V - w)/tau_m
   * model 'full':  y = [i, w, theta],  i' = (V - R i - K_b w)/L,  w' = (K_t i - B w)/J
   * Returns {t[], w[], theta[], i[] (full only), V[]}. */
  function runAlone(M, model, Vspec, T, h) {
    var Vf = voltage(Vspec), fo = firstOrder(M), n = Math.round(T / h), f, y0;
    if (model === 'full') {
      f = function (t, y) { var V = Vf(t); return [(V - M.R * y[0] - M.Kb * y[1]) / M.L, (M.Kt * y[0] - M.B * y[1]) / M.J, y[1]]; };
      y0 = [0, 0, 0];
    } else {
      f = function (t, y) { return [(fo.Km * Vf(t) - y[0]) / fo.tau, y[0]]; };
      y0 = [0, 0];
    }
    var r = solvers.rk4Integrate(f, y0, 0, h, n), out = { t: r.t, w: [], theta: [], i: [], V: [] };
    for (var k = 0; k < r.t.length; k++) {
      var y = r.y[k];
      out.V.push(Vf(r.t[k]));
      if (model === 'full') { out.i.push(y[0]); out.w.push(y[1]); out.theta.push(y[2]); }
      else { out.w.push(y[0]); out.theta.push(y[1]); }
    }
    return out;
  }

  /* Motor driving the wall, cart on the wall (W-M9), by RK4 with fixed step h.
   * State: [i, w, theta, x, v] (full) - the cart obeys Eq. 2 with x_w = r_p theta.
   * loadFeedback: T_load = r_p k1 (x_w - x); otherwise T_load = 0 (prescribed y_m).
   * At the travel limit the wall stops (w = 0, theta held) while the voltage pushes into the stop.
   * The cart is linear here (friction off) to keep the demonstration clear. */
  function runConnected(M, K, Vspec, T, h, travel, loadFeedback) {
    var Vf = voltage(Vspec), n = Math.round(T / h), y = [0, 0, 0, 0, 0], tt = 0, hitAt = null;
    var out = { t: [0], w: [0], theta: [0], xw: [0], x: [0], v: [0], V: [Vf(0)], limit: [0] };
    var thMax = travel / M.rp;
    function f(t, s) {
      var V = Vf(t), xw = M.rp * s[2];
      var Tl = loadFeedback ? M.rp * K.k1 * (xw - s[3]) : 0;
      var di = (V - M.R * s[0] - M.Kb * s[1]) / M.L;
      var dw = (M.Kt * s[0] - M.B * s[1] - Tl) / M.J;
      var a = (K.k1 * xw - K.k * s[3] - K.c * s[4]) / K.m;
      return [di, dw, s[1], s[4], a];
    }
    for (var k = 1; k <= n; k++) {
      y = solvers.rk4Step(f, tt, y, h);
      tt = k * h;
      var at = 0;
      if (y[2] > thMax || y[2] < -thMax) {      // wall on its end stop
        y[2] = Math.max(-thMax, Math.min(thMax, y[2]));
        if (y[1] * y[2] > 0) y[1] = 0;
        at = 1;
        if (hitAt === null) hitAt = tt;
      }
      out.t.push(tt); out.w.push(y[1]); out.theta.push(y[2]); out.xw.push(M.rp * y[2]);
      out.x.push(y[3]); out.v.push(y[4]); out.V.push(Vf(tt)); out.limit.push(at);
    }
    out.hitLimitAt = hitAt;
    return out;
  }

  OMTP.model.dcmotor = { DEFAULT: DEFAULT, firstOrder: firstOrder, voltage: voltage, runAlone: runAlone,
                         runConnected: runConnected };
})();
