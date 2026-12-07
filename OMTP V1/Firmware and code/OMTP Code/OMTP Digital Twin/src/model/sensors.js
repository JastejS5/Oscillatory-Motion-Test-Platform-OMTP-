/* =============================================================================
 * model/sensors.js - virtual sensors and the RC filter (checkpoint 4, brief §8.2-8.3).
 *
 * Virtual accelerometer (a seismic mass on the cart, report Eq. 14):
 *   zddot + 2 zeta_a w_a zdot + w_a^2 z = -xddot_cart,   a_hat = -w_a^2 z
 *   (unity static gain: a_hat -> xddot at low frequency). SIMULATED sensor-model
 *   parameters - the rig has no accelerometer.
 * RC low-pass filter (report Eq. 15):  tau_f y_f' + y_f = a_hat,  tau_f = R C,  f_c = 1/(2 pi R C).
 *   A virtual analog block, not a circuit on the mouse.
 * Both are integrated by the same RK4 as the cart, driven by the cart's true
 * acceleration (linear between sub-steps): sensorStep().
 *
 * The rig's own "accelerometer": double differentiation of the mouse position
 * (central difference or Savitzky-Golay). Noise floor of the central second
 * difference of a signal quantised to q (q = 25.4/CPI mm) at sample period T_s:
 *   sigma_a ~ sqrt(6) (q / sqrt(12)) / T_s^2                                 (Eq. 16)
 * Mouse model (for the M3 level): pure delay tau + quantisation to q.
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.model = OMTP.model || {};
  var solvers = OMTP.model.solvers;

  var DEFAULT = { fa: 100, zetaA: 0.7, R: 10e3, C: 1.0e-6 }; // fa [Hz]; R [ohm]; C [F] -> f_c = 15.9 Hz

  /* RK4 step of [z, zdot, y_f] over h with the cart acceleration a(t) linear a0 -> a1 [m/s^2].
   * filterOn: integrate the RC stage (else y_f follows a_hat directly). */
  function sensorStep(s, a0, a1, h, S, filterOn) {
    var wa = 2 * Math.PI * S.fa, za = S.zetaA, tau = S.R * S.C;
    function f(t, y) {
      var a = a0 + (a1 - a0) * (t / h);
      var ahat = -wa * wa * y[0];
      return [y[1], -a - 2 * za * wa * y[1] - wa * wa * y[0], filterOn ? (ahat - y[2]) / tau : 0];
    }
    var y = solvers.rk4Step(f, 0, s, h);
    if (!filterOn) y[2] = -wa * wa * y[0];
    return y;
  }

  /* Accelerometer output a_hat = -w_a^2 z  [m/s^2] */
  function aHat(S, z) { var wa = 2 * Math.PI * S.fa; return -wa * wa * z; }

  /* Run accelerometer + RC filter over a whole record of true acceleration a[] at times t[]
   * (nsub sub-steps per sample). Returns {ahat[], filt[], z[]}. */
  function runChain(t, a, S, filterOn, nsub) {
    var n = t.length, s = [0, 0, 0], A = new Float64Array(n), F = new Float64Array(n), Z = new Float64Array(n);
    nsub = nsub || solvers.substepsFor((t[1] - t[0]) || 1e-3, S.fa, 4);
    // start at rest with the sensor already reading a[0] (static deflection z = -a/w_a^2)
    var wa = 2 * Math.PI * S.fa;
    s = [-a[0] / (wa * wa), 0, a[0]];
    A[0] = a[0]; F[0] = a[0]; Z[0] = s[0];
    for (var i = 1; i < n; i++) {
      var h = (t[i] - t[i - 1]) / nsub, da = (a[i] - a[i - 1]) / nsub;
      for (var k = 0; k < nsub; k++) s = sensorStep(s, a[i - 1] + da * k, a[i - 1] + da * (k + 1), h, S, filterOn);
      Z[i] = s[0]; A[i] = aHat(S, s[0]); F[i] = s[2];
    }
    return { ahat: A, filt: F, z: Z };
  }

  /* RC stage alone on a signal y[] (for the measured-acceleration path): tau y_f' + y_f = y. */
  function rcFilter(t, y, S) {
    var tau = S.R * S.C, out = new Float64Array(y.length), yf = y[0];
    out[0] = yf;
    for (var i = 1; i < y.length; i++) {
      var h = t[i] - t[i - 1], y0 = y[i - 1], y1 = y[i];
      var f = function (tt, s) { return [((y0 + (y1 - y0) * tt / h) - s[0]) / tau]; };
      yf = solvers.rk4Step(f, 0, [yf], h)[0];
      out[i] = yf;
    }
    return out;
  }

  /* Central second difference:  a_i = (x_{i+1} - 2 x_i + x_{i-1}) / T_s^2 */
  function centralSecond(x, Ts) {
    var n = x.length, a = new Float64Array(n);
    for (var i = 1; i < n - 1; i++) a[i] = (x[i + 1] - 2 * x[i] + x[i - 1]) / (Ts * Ts);
    a[0] = a[1]; a[n - 1] = a[n - 2];
    return a;
  }

  /* Savitzky-Golay coefficients for derivative d of a polynomial of order po fitted over a
   * window of 2M+1 samples: least squares (A^T A)^-1 A^T, A_ij = j^... (i = -M..M). */
  function sgCoeffs(M, po, d) {
    var n = 2 * M + 1, m = po + 1, ATA = [], i, j, k;
    for (i = 0; i < m; i++) { ATA.push(new Array(m).fill(0)); }
    for (var r = -M; r <= M; r++) for (i = 0; i < m; i++) for (j = 0; j < m; j++) ATA[i][j] += Math.pow(r, i + j);
    // solve ATA * c = e_d for the d-th row of the pseudo-inverse (symmetric)
    var b = new Array(m).fill(0); b[d] = 1;
    var A = ATA.map(function (row, idx) { return row.concat([b[idx]]); });
    for (i = 0; i < m; i++) {                       // Gauss-Jordan
      var piv = i;
      for (k = i + 1; k < m; k++) if (Math.abs(A[k][i]) > Math.abs(A[piv][i])) piv = k;
      var tmp = A[i]; A[i] = A[piv]; A[piv] = tmp;
      for (k = 0; k < m; k++) if (k !== i) { var fct = A[k][i] / A[i][i]; for (j = i; j <= m; j++) A[k][j] -= fct * A[i][j]; }
    }
    var cvec = []; for (i = 0; i < m; i++) cvec.push(A[i][m] / A[i][i]);
    var fact = 1; for (i = 2; i <= d; i++) fact *= i;
    var coef = [];
    for (r = -M; r <= M; r++) { var s = 0; for (i = 0; i < m; i++) s += cvec[i] * Math.pow(r, i); coef.push(s * fact); }
    return coef;
  }

  /* Savitzky-Golay derivative d of x at sample period Ts (window w odd, order po). */
  function savgol(x, Ts, w, po, d) {
    var M = (w - 1) >> 1, c = sgCoeffs(M, po, d), n = x.length, out = new Float64Array(n);
    for (var i = 0; i < n; i++) {
      var s = 0;
      for (var j = -M; j <= M; j++) { var idx = Math.min(n - 1, Math.max(0, i + j)); s += c[j + M] * x[idx]; }
      out[i] = s / Math.pow(Ts, d);
    }
    return out;
  }

  /* sigma_a ~ sqrt(6) (q / sqrt(12)) / T_s^2  [m/s^2], q [m] */
  function noiseFloor(q, Ts) { return Math.sqrt(6) * (q / Math.sqrt(12)) / (Ts * Ts); }

  /* Mouse model: x_meas(t) = q round(x(t - tau) / q)  (delay tau [s], quantum q [m]) */
  function mouse(t, x, tau, q) {
    var n = t.length, out = new Float64Array(n), j = 0;
    for (var i = 0; i < n; i++) {
      var tt = t[i] - tau, v;
      if (tt <= t[0]) v = x[0];
      else { while (j < n - 2 && t[j + 1] < tt) j++; v = x[j] + (x[j + 1] - x[j]) * (tt - t[j]) / (t[j + 1] - t[j]); }
      out[i] = q > 0 ? Math.round(v / q) * q : v;
    }
    return out;
  }

  OMTP.model.sensors = { DEFAULT: DEFAULT, sensorStep: sensorStep, aHat: aHat, runChain: runChain, rcFilter: rcFilter,
                         centralSecond: centralSecond, sgCoeffs: sgCoeffs, savgol: savgol, noiseFloor: noiseFloor,
                         mouse: mouse };
})();
