/* =============================================================================
 * model/solvers.js - the team's own integrators (brief §2, §5; report §4).
 *
 *  rk4Step        generic fixed-step 4th-order Runge-Kutta for ydot = f(t, y)
 *  cartRK4        the cart (Eq. 2) on a sampled wall trajectory: fixed-step RK4,
 *                 4 sub-steps per sample by default (h = 0.25 ms at 1 kHz), with
 *                 stick-slip handling identical to the Python twin (omtp/twin/solvers.py)
 *  cartExact      exact zero-order-hold solution (matrix exponential) - a CHECK only
 *  freeAnalytic   closed-form linear free response - a CHECK only
 *  substepsFor    h never larger than 1 / (50 f_max)                       (W-N1)
 *
 * Stick-slip (W-N2): Coulomb friction is constant over a sub-step with the sign of
 * v (or of the net spring force when v = 0). When v changes sign inside a sub-step
 * the cart stops at the instant v reaches 0 (linear interpolation of v); there
 * static friction holds it while |k1 u - k x| <= F_s, otherwise it moves off the
 * other way for the rest of the sub-step. Deterministic (W-N3).
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.model = OMTP.model || {};

  var V_EPS = 1e-7; // [m/s] "not moving"

  /* One RK4 step of ydot = f(t, y):
   *   k1 = f(t, y), k2 = f(t + h/2, y + h/2 k1), k3 = f(t + h/2, y + h/2 k2), k4 = f(t + h, y + h k3)
   *   y(t + h) = y + h/6 (k1 + 2 k2 + 2 k3 + k4)                         */
  function rk4Step(f, t, y, h) {
    var n = y.length, i, y2 = new Array(n), y3 = new Array(n), y4 = new Array(n), out = new Array(n);
    var a = f(t, y);
    for (i = 0; i < n; i++) y2[i] = y[i] + 0.5 * h * a[i];
    var b = f(t + 0.5 * h, y2);
    for (i = 0; i < n; i++) y3[i] = y[i] + 0.5 * h * b[i];
    var c = f(t + 0.5 * h, y3);
    for (i = 0; i < n; i++) y4[i] = y[i] + h * c[i];
    var d = f(t + h, y4);
    for (i = 0; i < n; i++) out[i] = y[i] + h / 6 * (a[i] + 2 * b[i] + 2 * c[i] + d[i]);
    return out;
  }

  /* Integrate ydot = f(t, y) from t0 over n steps of h; returns {t[], y[][]}. */
  function rk4Integrate(f, y0, t0, h, n) {
    var t = [t0], y = [y0.slice()], cur = y0.slice();
    for (var i = 1; i <= n; i++) { cur = rk4Step(f, t0 + (i - 1) * h, cur, h); t.push(t0 + i * h); y.push(cur); }
    return { t: t, y: y };
  }

  /* W-N1: sub-steps per sample so that h <= 1/(50 f_max), at least `def` (4). */
  function substepsFor(dt, fmax, def) {
    var need = fmax > 0 ? Math.ceil(dt * 50 * fmax) : 1;
    return Math.max(def || 4, need);
  }

  /* One RK4 sub-step of Eq. 2 with a constant friction force ff [N] and the wall
   * moving linearly from ua to ub [m] over the step h [s]. Returns [x, v]. */
  function rk4Const(x, v, ua, ub, h, ff, K) {
    var um = 0.5 * (ua + ub), h2 = 0.5 * h, im = 1 / K.m;
    var a1 = (K.k1 * ua - K.k * x - K.c * v - ff) * im;
    var xb = x + h2 * v, vb = v + h2 * a1;
    var a2 = (K.k1 * um - K.k * xb - K.c * vb - ff) * im;
    var xc = x + h2 * vb, vc = v + h2 * a2;
    var a3 = (K.k1 * um - K.k * xc - K.c * vc - ff) * im;
    var xd = x + h * vc, vd = v + h * a3;
    var a4 = (K.k1 * ub - K.k * xd - K.c * vd - ff) * im;
    return [x + h / 6 * (v + 2 * vb + 2 * vc + vd), v + h / 6 * (a1 + 2 * a2 + 2 * a3 + a4)];
  }

  /* One sub-step of the cart with the stick-slip rule. Returns {x, v, stuck}.
   * K = cart.constants(...): {m, k1, k, c, Fc, Fs, mode, vs}. */
  function cartSubstep(x, v, ua, ub, h, K) {
    var um = 0.5 * (ua + ub), ff, r, tau, ut, xt, fs, ff2;
    if (K.mode === 'coulomb' && K.Fc > 0) {
      if (v > -V_EPS && v < V_EPS) {
        fs = K.k1 * um - K.k * x;
        if (fs >= -K.Fs && fs <= K.Fs) return { x: x, v: 0, stuck: true };
        ff = fs > 0 ? K.Fc : -K.Fc;
      } else {
        ff = v > 0 ? K.Fc : -K.Fc;
      }
      r = rk4Const(x, v, ua, ub, h, ff, K);
      if (v !== 0 && r[1] * v < 0) {
        tau = v / (v - r[1]);                    // fraction of the step where v = 0
        ut = ua + (ub - ua) * tau;
        xt = rk4Const(x, v, ua, ut, tau * h, ff, K)[0];
        fs = K.k1 * ut - K.k * xt;
        if (fs >= -K.Fs && fs <= K.Fs) return { x: xt, v: 0, stuck: true };
        ff2 = fs > 0 ? K.Fc : -K.Fc;
        r = rk4Const(xt, 0, ut, ub, (1 - tau) * h, ff2, K);
        if (r[1] * fs < 0) r[1] = 0;
      }
      return { x: r[0], v: r[1], stuck: false };
    }
    if (K.mode === 'smooth' && K.Fc > 0) {      // F_f = F_c tanh(v / v_s) inside each RK4 stage
      var f = function (t, y) {
        var u = ua + (ub - ua) * (t / h);
        return [y[1], (K.k1 * u - K.k * y[0] - K.c * y[1] - K.Fc * Math.tanh(y[1] / K.vs)) / K.m];
      };
      var y = rk4Step(f, 0, [x, v], h);
      return { x: y[0], v: y[1], stuck: false };
    }
    r = rk4Const(x, v, ua, ub, h, 0, K);
    return { x: r[0], v: r[1], stuck: false };
  }

  /* Acceleration at a state (Eq. 2), with the friction the solver would use. */
  function cartAccel(K, x, v, u, stuck) {
    if (stuck) return 0;
    var fs = K.k1 * u - K.k * x, ff = 0;
    if (K.mode === 'coulomb' && K.Fc > 0) ff = v > 0 ? K.Fc : (v < 0 ? -K.Fc : (fs > 0 ? K.Fc : -K.Fc));
    else if (K.mode === 'smooth') ff = K.Fc * Math.tanh(v / K.vs);
    return (fs - K.c * v - ff) / K.m;
  }

  /* The cart on a sampled wall trajectory (whole record, W-N4 "Compute" mode).
   * t [s], u = x_w [m] (same length), x0 [m], v0 [m/s]; nsub sub-steps per sample.
   * Returns {x[], v[], a[], stuck[]} in SI. Port of omtp/twin/solvers.py rk4(). */
  function cartRK4(t, u, K, x0, v0, nsub) {
    var n = t.length, X = new Float64Array(n), V = new Float64Array(n), A = new Float64Array(n);
    var S = new Uint8Array(n), x = x0, v = v0, i, s, h, du, st;
    nsub = nsub || 4;
    X[0] = x; V[0] = v; A[0] = cartAccel(K, x, v, u[0], false);
    for (i = 1; i < n; i++) {
      h = (t[i] - t[i - 1]) / nsub;
      du = (u[i] - u[i - 1]) / nsub;
      var stuck = false;
      for (s = 0; s < nsub; s++) {
        st = cartSubstep(x, v, u[i - 1] + du * s, u[i - 1] + du * (s + 1), h, K);
        x = st.x; v = st.v; stuck = st.stuck;
      }
      X[i] = x; V[i] = v; S[i] = stuck ? 1 : 0; A[i] = cartAccel(K, x, v, u[i], stuck);
    }
    return { x: X, v: V, a: A, stuck: S };
  }

  /* Exact ZOH matrices for x' = A x + B w over h, A = [[0, 1], [-k/m, -c/m]] (CHECK only):
   * Phi = expm(A h) via the closed form for a 2x2 matrix; Gamma = A^-1 (Phi - I) [0, 1]^T. */
  function zohMatrices(m, c, k, h) {
    var a = 0, b = 1, cc = -k / m, d = -c / m;
    var tr = a + d, det = a * d - b * cc, s = tr / 2, q = s * s - det, e = Math.exp(s * h), f0, f1;
    if (q > 1e-14) { var r = Math.sqrt(q); f0 = e * (Math.cosh(r * h) - s * Math.sinh(r * h) / r); f1 = e * Math.sinh(r * h) / r; }
    else if (q < -1e-14) { var w = Math.sqrt(-q); f0 = e * (Math.cos(w * h) - s * Math.sin(w * h) / w); f1 = e * Math.sin(w * h) / w; }
    else { f0 = e * (1 - s * h); f1 = e * h; }
    // expm(A h) = f0 I + f1 A
    var p00 = f0 + f1 * a, p01 = f1 * b, p10 = f1 * cc, p11 = f0 + f1 * d;
    // Gamma = A^-1 (Phi - I) e2
    var m00 = p00 - 1, m01 = p01, m10 = p10, m11 = p11 - 1;
    var inv = 1 / det;                     // A^-1 = 1/det [[d, -b], [-cc, a]]
    var g0 = inv * (d * m01 - b * m11), g1 = inv * (-cc * m01 + a * m11);
    return [p00, p01, p10, p11, g0, g1];
  }

  /* Linear cart by the exact ZOH (input held at each sub-step midpoint) - CHECK only. */
  function cartExact(t, u, K, x0, v0, nsub) {
    var n = t.length, X = new Float64Array(n), x = x0, v = v0, M = null, lastH = -1;
    nsub = nsub || 4;
    X[0] = x;
    for (var i = 1; i < n; i++) {
      var h = (t[i] - t[i - 1]) / nsub;
      if (Math.abs(h - lastH) > 1e-15) { M = zohMatrices(K.m, K.c, K.k, h); lastH = h; }
      var du = (u[i] - u[i - 1]) / nsub;
      for (var s = 0; s < nsub; s++) {
        var w = K.k1 * (u[i - 1] + du * (s + 0.5)) / K.m;
        var xn = M[0] * x + M[1] * v + M[4] * w, vn = M[2] * x + M[3] * v + M[5] * w;
        x = xn; v = vn;
      }
      X[i] = x;
    }
    return X;
  }

  /* Closed-form linear free response x(t) from x0 [m], v0 [m/s] (under/critical/over). */
  function freeAnalytic(t, m, k, c, x0, v0) {
    var wn = Math.sqrt(k / m), z = c / (2 * Math.sqrt(k * m)), out = new Float64Array(t.length);
    for (var i = 0; i < t.length; i++) {
      var tt = t[i] - t[0];
      if (z < 1) {
        var wd = wn * Math.sqrt(1 - z * z);
        out[i] = Math.exp(-z * wn * tt) * (x0 * Math.cos(wd * tt) + (v0 + z * wn * x0) / wd * Math.sin(wd * tt));
      } else if (z === 1) {
        out[i] = Math.exp(-wn * tt) * (x0 + (v0 + wn * x0) * tt);
      } else {
        var r = Math.sqrt(z * z - 1), s1 = -wn * (z - r), s2 = -wn * (z + r);
        var C1 = (v0 - s2 * x0) / (s1 - s2);
        out[i] = C1 * Math.exp(s1 * tt) + (x0 - C1) * Math.exp(s2 * tt);
      }
    }
    return out;
  }

  OMTP.model.solvers = { V_EPS: V_EPS, rk4Step: rk4Step, rk4Integrate: rk4Integrate, substepsFor: substepsFor,
                         cartSubstep: cartSubstep, cartAccel: cartAccel, cartRK4: cartRK4, cartExact: cartExact,
                         zohMatrices: zohMatrices, freeAnalytic: freeAnalytic };
})();
