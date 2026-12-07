/* =============================================================================
 * model/frf.js - frequency response (checkpoint 3, brief §7; report §6).
 *
 * Each subsystem is a transfer function H(s); the FRF is H(j w), w = 2 pi f:
 *   cart, wall input   X/X_w = k1 / (m s^2 + c s + k1 + k2)            (Eq. 6)
 *   cart, force input  X/F   = 1  / (m s^2 + c s + k1 + k2)  [m/N]     (Eq. 7)
 *   DC motor speed     W/V   = K_m / (tau_m s + 1)  [rad/s/V]          (Eq. 11)
 *   DC motor angle     Th/V  = K_m / (s (tau_m s + 1))  [rad/V]
 *   accelerometer      A^/A  = w_a^2 / (s^2 + 2 zeta_a w_a s + w_a^2)  (Eq. 14)
 *   RC filter          Y/U   = 1 / (tau_f s + 1)                        (Eq. 15)
 * Pointwise identification (brief §7.3, Eq. 8) from a point (w, |H|, phi):
 *   M = |H| / G0, a = cos(phi)/M, r^2 = 1 - a, w_n = w / r, zeta = -sin(phi) / (2 M r);
 *   only where 1 - a > 0, and ONLY for the ideal normalised second-order model.
 * Describing function with Coulomb friction (Eq. 9): c_eq = c + 4 F_c / (pi w X);
 *   for a wall amplitude X_w the response amplitude X solves
 *   [(k - m w^2) X]^2 + [c w X + 4 F_c / pi]^2 = (k1 X_w)^2   (a quadratic in X; stuck if 4F_c/pi >= k1 X_w).
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.model = OMTP.model || {};
  var params = OMTP.model.params;

  /* minimal complex arithmetic: {re, im} */
  function C(re, im) { return { re: re, im: im || 0 }; }
  function cdiv(a, b) { var d = b.re * b.re + b.im * b.im; return C((a.re * b.re + a.im * b.im) / d, (a.im * b.re - a.re * b.im) / d); }
  function cmul(a, b) { return C(a.re * b.re - a.im * b.im, a.re * b.im + a.im * b.re); }
  function cabs(a) { return Math.hypot(a.re, a.im); }
  function carg(a) { return Math.atan2(a.im, a.re); }

  var VALIDITY = 'valid only for the ideal normalised second-order model; not for actuator- or sensor-inclusive FRFs';

  /* Subsystem transfer functions as numerator/denominator polynomials in s (highest power first),
   * plus the static gain G0 used for normalising. */
  function subsystem(name, p, motor, sens) {
    var m = params.totalMass(p), k = p.k1 + p.k2;
    switch (name) {
      case 'cart': return { num: [p.k1], den: [m, p.c, k], G0: p.k1 / k, unit: 'mm/mm', label: 'Cart X/Xₓ (wall input)' };
      case 'cartForce': return { num: [1], den: [m, p.c, k], G0: 1 / k, unit: 'm/N', label: 'Cart X/F (force input)' };
      case 'motorSpeed': return { num: [motor.Km], den: [motor.tau, 1], G0: motor.Km, unit: 'rad/s/V', label: 'DC motor ω/V' };
      case 'motorAngle': return { num: [motor.Km], den: [motor.tau, 1, 0], G0: null, unit: 'rad/V', label: 'DC motor θ/V' };
      case 'accel': { var wa = 2 * Math.PI * sens.fa; return { num: [wa * wa], den: [1, 2 * sens.zetaA * wa, wa * wa], G0: 1, unit: '–', label: 'Accelerometer â/a' }; }
      case 'rc': return { num: [1], den: [sens.R * sens.C, 1], G0: 1, unit: '–', label: 'RC filter y/u' };
    }
    throw new Error('unknown subsystem ' + name);
  }

  function polyval(c, s) {          // c: real coefficients, s: complex
    var r = C(0, 0);
    for (var i = 0; i < c.length; i++) r = C(r.re * s.re - r.im * s.im + c[i], r.re * s.im + r.im * s.re);
    return r;
  }

  /* H(j w) at frequencies f [Hz]: {f, re[], im[], mag[], dB[], phaseDeg[]} (phase unwrapped) */
  function bode(sys, f) {
    var out = { f: f, mag: [], dB: [], phaseDeg: [], re: [], im: [] }, prev = null;
    for (var i = 0; i < f.length; i++) {
      var s = C(0, 2 * Math.PI * f[i]), H = cdiv(polyval(sys.num, s), polyval(sys.den, s));
      var ph = carg(H) * 180 / Math.PI;
      if (prev !== null) { while (ph - prev > 180) ph -= 360; while (ph - prev < -180) ph += 360; }
      prev = ph;
      out.re.push(H.re); out.im.push(H.im); out.mag.push(cabs(H)); out.dB.push(20 * Math.log10(cabs(H))); out.phaseDeg.push(ph);
    }
    return out;
  }

  /* Roots of the denominator (order <= 2 here): poles in rad/s {re, im}. */
  function poles(sys) {
    var d = sys.den.slice();
    while (d.length && d[d.length - 1] === 0) { d.pop(); }      // factor out s = 0
    var zeroPoles = sys.den.length - d.length, out = [];
    for (var z = 0; z < zeroPoles; z++) out.push(C(0, 0));
    if (d.length === 2) out.push(C(-d[1] / d[0], 0));
    else if (d.length === 3) {
      var a = d[0], b = d[1], c = d[2], disc = b * b - 4 * a * c;
      if (disc >= 0) { out.push(C((-b + Math.sqrt(disc)) / (2 * a), 0)); out.push(C((-b - Math.sqrt(disc)) / (2 * a), 0)); }
      else { out.push(C(-b / (2 * a), Math.sqrt(-disc) / (2 * a))); out.push(C(-b / (2 * a), -Math.sqrt(-disc) / (2 * a))); }
    }
    return out;
  }

  /* sigma, w_d, w_n, zeta of a pole */
  function poleInfo(pl) {
    var wn = Math.hypot(pl.re, pl.im);
    return { sigma: pl.re, wd: Math.abs(pl.im), wn: wn, zeta: wn > 0 ? -pl.re / wn : NaN };
  }

  /* Pointwise zeta, w_n at one point (Eq. 8). phaseDeg is the measured phase; delay [s] removed first. */
  function pointwise(fHz, mag, phaseDeg, G0, delay) {
    var w = 2 * Math.PI * fHz, phi = (phaseDeg + 360 * fHz * (delay || 0)) * Math.PI / 180;
    var M = mag / G0, a = Math.cos(phi) / M, out = { f: fHz, w: w, M: M, phaseDeg: phi * 180 / Math.PI, a: a, validity: VALIDITY };
    if (!(M > 0)) { out.status = 'not_identifiable'; out.reason = 'zero magnitude'; return out; }
    if (1 - a <= 0) { out.status = 'not_identifiable'; out.reason = '1 − cosφ/M ≤ 0: no real r (not valid here)'; return out; }
    var r = Math.sqrt(1 - a);
    out.r = r; out.wn = w / r; out.fn = out.wn / (2 * Math.PI); out.zeta = -Math.sin(phi) / (2 * M * r); out.status = 'ok';
    return out;
  }

  /* Likely order (brief §7.2) from a Bode set: high-frequency slope [dB/decade], phase change, pole count. */
  function likelyOrder(b, nPoles) {
    var n = b.f.length, i0 = Math.floor(n * 0.8), slope = null;
    if (n > 4 && b.f[n - 1] > b.f[i0]) slope = (b.dB[n - 1] - b.dB[i0]) / Math.log10(b.f[n - 1] / b.f[i0]);
    var ph0 = b.phaseDeg[0], ph1 = b.phaseDeg[n - 1], span = ph0 - ph1, verdict;
    if (ph1 < -200) verdict = 'extra dynamics (phase beyond −180°)';
    else if (slope !== null && slope < -30) verdict = 'consistent with 2nd order (−40 dB/decade, phase toward −180°)';
    else if (slope !== null && slope < -10) verdict = 'consistent with 1st order (−20 dB/decade, phase toward −90°)';
    else verdict = 'phase/slope change too small over this range to say';
    return { slope: slope, phaseStart: ph0, phaseEnd: ph1, phaseChange: span, poles: nPoles, verdict: verdict,
             caution: 'phase alone does not fix the order: check the magnitude slope (−20 dB/decade per pole) and the range covered' };
  }

  /* Describing-function steady state for a wall sine of amplitude Xw [m] at f [Hz] (Eq. 9). */
  function dfResponse(p, fHz, Xw, Fc) {
    var w = 2 * Math.PI * fHz, m = params.totalMass(p), k = p.k1 + p.k2, c = p.c, D = 4 * Fc / Math.PI;
    var re = k - m * w * w, A = re * re + c * c * w * w, B = 2 * c * w * D, Cc = D * D - Math.pow(p.k1 * Xw, 2);
    if (Cc >= 0) return { f: fHz, X: 0, ratio: 0, phaseDeg: null, stuck: true, ceq: null };
    var X = (-B + Math.sqrt(B * B - 4 * A * Cc)) / (2 * A), ceq = c + D / (w * X);
    return { f: fHz, X: X, ratio: X / Xw, phaseDeg: -Math.atan2(ceq * w, re) * 180 / Math.PI, stuck: false, ceq: ceq };
  }

  /* Least-squares sine fit at a known f: y = a sin(wt) + b cos(wt) + c0 + d (t - tm). Returns {amp, phaseDeg, offset}. */
  function sineFit(t, y, fHz) {
    var w = 2 * Math.PI * fHz, n = t.length, tm = 0.5 * (t[0] + t[n - 1]), N = 4, ATA = [], ATy = [0, 0, 0, 0], i, j;
    for (i = 0; i < N; i++) ATA.push([0, 0, 0, 0]);
    for (var r = 0; r < n; r++) {
      var row = [Math.sin(w * t[r]), Math.cos(w * t[r]), 1, t[r] - tm];
      for (i = 0; i < N; i++) { ATy[i] += row[i] * y[r]; for (j = 0; j < N; j++) ATA[i][j] += row[i] * row[j]; }
    }
    var sol = solve(ATA, ATy);
    return { amp: Math.hypot(sol[0], sol[1]), phaseDeg: Math.atan2(sol[1], sol[0]) * 180 / Math.PI, offset: sol[2], drift: sol[3] };
  }

  function solve(A, b) {               // small dense Gauss-Jordan, partial pivoting
    var n = b.length, M = A.map(function (r, i) { return r.concat([b[i]]); }), i, j, k;
    for (i = 0; i < n; i++) {
      var p = i;
      for (k = i + 1; k < n; k++) if (Math.abs(M[k][i]) > Math.abs(M[p][i])) p = k;
      var t = M[i]; M[i] = M[p]; M[p] = t;
      for (k = 0; k < n; k++) if (k !== i) { var f = M[k][i] / M[i][i]; for (j = i; j <= n; j++) M[k][j] -= f * M[i][j]; }
    }
    return M.map(function (r, i) { return r[n] / r[i]; });
  }

  function logspace(a, b, n) { var out = []; for (var i = 0; i < n; i++) out.push(Math.pow(10, Math.log10(a) + (Math.log10(b) - Math.log10(a)) * i / (n - 1))); return out; }
  function linspace(a, b, n) { var out = []; for (var i = 0; i < n; i++) out.push(a + (b - a) * i / (n - 1)); return out; }

  OMTP.model.frf = { VALIDITY: VALIDITY, subsystem: subsystem, bode: bode, poles: poles, poleInfo: poleInfo,
                     pointwise: pointwise, likelyOrder: likelyOrder, dfResponse: dfResponse, sineFit: sineFit,
                     solve: solve, logspace: logspace, linspace: linspace, C: C, cmul: cmul, cdiv: cdiv };
})();
