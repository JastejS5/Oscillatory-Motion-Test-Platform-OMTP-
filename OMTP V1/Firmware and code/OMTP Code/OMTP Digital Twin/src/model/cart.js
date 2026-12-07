/* =============================================================================
 * model/cart.js - the cart's equation of motion (checkpoint 1, report Eq. 1-2).
 *
 * Free-body diagram (x positive to the right, toward the moving wall):
 *   spring k1 (cart <-> moving wall at x_w):  +k1 (x_w - x)
 *   spring k2 (cart <-> fixed wall):           -k2 x
 *   viscous damping to ground:                 -c xdot
 *   friction (wheels + mouse plate):           -F_f
 *   =>  m xddot + c xdot + F_f + (k1 + k2) x = k1 x_w(t)            (Eq. 1)
 * First-order state equations, x1 = x [m], x2 = xdot [m/s]:
 *   x1dot = x2
 *   x2dot = [k1 x_w - (k1 + k2) x1 - c x2 - F_f] / m                (Eq. 2)
 * Disengaged (free response): x_w = 0.  OSCAR mapping: k = k2, k_c = k1, y_m = x_w.
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.model = OMTP.model || {};
  var params = OMTP.model.params;

  /* Friction models (brief §8.1):
   *  'off'      F_f = 0
   *  'eqvisc'   equivalent viscous: c_eq = c + 4 F_c / (pi w X)   (first-harmonic,
   *             amplitude-averaged; w [rad/s] and X [m] are the reference frequency and amplitude)
   *  'coulomb'  F_f = F_c sgn(xdot), stiction: stuck while |F_spring| <= F_s   (solvers.js)
   *  'smooth'   F_f = F_c tanh(xdot / v_s), v_s = 1 mm/s                    (extension) */
  var MODES = ['off', 'eqvisc', 'coulomb', 'smooth'];
  var V_SMOOTH = 1e-3; // m/s

  /* c_eq = c + 4 F_c / (pi w X)  [N*s/m] */
  function cEq(c, Fc, w, X) {
    if (!(X > 0) || !(w > 0)) return c;
    return c + 4 * Fc / (Math.PI * w * X);
  }

  /* Model constants for the solvers from p and the friction choice.
   * Returns {m, k1, k, c, Fc, Fs, mode}: what Eq. 2 needs. */
  function constants(p, friction) {
    var f = friction || { mode: 'off' };
    var m = params.totalMass(p), k = p.k1 + p.k2;
    var on = f.on !== false && f.mode !== 'off';
    var Fc = on ? (f.Fc !== undefined ? f.Fc : p.Fc) : 0;
    var c = p.c;
    var mode = on ? f.mode : 'off';
    if (mode === 'eqvisc') {
      c = cEq(p.c, Fc, f.wRef || Math.sqrt(k / m), f.XRef || 0.01);
      Fc = 0;
    }
    return { m: m, k1: p.k1, k: k, c: c, Fc: Fc, Fs: Fc * (p.FsRatio || 1), mode: mode, vs: V_SMOOTH };
  }

  /* Spring force on the cart  F_s = k1 x_w - (k1 + k2) x  [N] */
  function springForce(K, x, xw) { return K.k1 * xw - K.k * x; }

  /* Acceleration from Eq. 2 for a given friction force F_f [N]:  xddot [m/s^2] */
  function accel(K, x, v, xw, Ff) { return (K.k1 * xw - K.k * x - K.c * v - Ff) / K.m; }

  OMTP.model.cart = { MODES: MODES, cEq: cEq, constants: constants, springForce: springForce, accel: accel,
                      V_SMOOTH: V_SMOOTH };
})();
