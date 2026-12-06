/* =============================================================================
 * model/identify.js - parameter identification and model-vs-rig metrics
 * (brief §5, §9, Appendix A; ports of host/omtp/twin/identify.py and compare.py).
 *
 * Damping from a decay record (peaks X_i measured about the final value x_f):
 *   log decrement   delta = (1/N) ln(X_0 / X_N),  zeta = delta / sqrt(4 pi^2 + delta^2)     (Eq. 17)
 *   percent overshoot  PO = (x_max - x_f)/(x_f - x_0) 100 %,  zeta = -ln(PO/100)/sqrt(pi^2 + ln^2(PO/100))
 *                   valid ONLY for a fast step (wall move < T_n/10) that overshoots (0 < PO < 100 %)  (Eq. 18)
 *   viscous + friction fit  X_{i+1} = r X_i - d,  r = exp(-delta_viscous),  d = 4 F_c / k      (Eq. 19)
 *                   fitted on the positive and negative peak sequences separately (an offset of the
 *                   centre line cancels), with r <= 1 (r > 1 means viscous damping below resolution).
 *   envelope test   R^2 of exp(fit of ln X_i) vs a straight line: which mechanism dominates.
 * Mass scaling (Eq. 20): 1/w_n^2 = (m_known + m_hidden)/k  -> slope 1/k, intercept m_hidden/k.
 * Metrics (Eq. 21): RMS and max residual, NRMSE (% of the measured range), R^2.
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.model = OMTP.model || {};
  var NI = 'not reliably identifiable';

  function mean(a, i0, i1) { var s = 0; for (var i = i0; i < i1; i++) s += a[i]; return s / Math.max(1, i1 - i0); }

  /* Successive peaks of y (local maxima above thr, at least minGap samples apart) from index i0,
   * refined by a local quadratic fit. Returns {t[], v[], idx[]}. */
  function peaks(t, y, thr, i0, minGap) {
    var n = y.length, out = { t: [], v: [], idx: [] }, last = -1e9, hw = Math.max(3, Math.round(minGap / 12));
    for (var i = Math.max(i0, hw); i < n - hw; i++) {
      if (y[i] < thr) continue;
      var isMax = true;
      for (var j = 1; j <= hw; j++) if (y[i - j] > y[i] || y[i + j] >= y[i]) { isMax = false; break; }
      if (!isMax) continue;
      // plateau handling: centre of equal values
      var k = i; while (k + 1 < n && y[k + 1] === y[i]) k++;
      var ic = (i + k) >> 1;
      if (ic - last < minGap) continue;
      var q = quadPeak(t, y, ic, hw);
      out.t.push(q[0]); out.v.push(q[1]); out.idx.push(ic); last = ic; i = k;
    }
    return out;
  }

  function quadPeak(t, y, i, hw) {        // least-squares parabola through i-hw..i+hw
    var S = [0, 0, 0, 0, 0], B = [0, 0, 0];
    for (var j = -hw; j <= hw; j++) {
      var tt = t[i + j] - t[i], yy = y[i + j], p = 1;
      for (var e = 0; e < 5; e++) { S[e] += p; p *= tt; }
      B[0] += yy; B[1] += yy * tt; B[2] += yy * tt * tt;
    }
    var sol = OMTP.model.frf.solve([[S[4], S[3], S[2]], [S[3], S[2], S[1]], [S[2], S[1], S[0]]], [B[2], B[1], B[0]]);
    var a = sol[0], b = sol[1], c = sol[2];
    if (!(a < 0)) return [t[i], y[i]];
    var tv = -b / (2 * a);
    if (Math.abs(tv) > t[i + hw] - t[i]) return [t[i], y[i]];
    return [t[i] + tv, c - b * b / (4 * a)];
  }

  function fitLine(x, y) {               // y = a + b x
    var n = x.length, sx = 0, sy = 0, sxx = 0, sxy = 0;
    for (var i = 0; i < n; i++) { sx += x[i]; sy += y[i]; sxx += x[i] * x[i]; sxy += x[i] * y[i]; }
    var b = (n * sxy - sx * sy) / (n * sxx - sx * sx), a = (sy - b * sx) / n;
    return { a: a, b: b };
  }
  function r2(y, yhat) {
    var m = mean(y, 0, y.length), sr = 0, st = 0;
    for (var i = 0; i < y.length; i++) { sr += Math.pow(y[i] - yhat[i], 2); st += Math.pow(y[i] - m, 2); }
    return st > 0 ? 1 - sr / st : 1;
  }

  /* Damping analysis of a decay in x [m] at t [s] that starts at index i0 (release / wall stop).
   * Returns the three estimates with their validity. mass [kg] optional (for k, c, F_c). */
  function decay(t, x, i0, opts) {
    opts = opts || {};
    var n = t.length, dt = (t[n - 1] - t[0]) / (n - 1);
    var tail = Math.max(i0, n - Math.round(1.0 / dt)), xf = mean(x, tail, n);
    var y = [], yn = [];
    for (var i = 0; i < n; i++) { y.push(x[i] - xf); yn.push(xf - x[i]); }
    var thr = opts.threshold || 0.2e-3;
    // period from the first two maxima above the threshold (coarse), then successive peaks
    var coarse = peaks(t, y, thr, i0, Math.round(0.05 / dt));
    var T = coarse.t.length >= 2 ? coarse.t[1] - coarse.t[0] : 0.18;
    var gap = Math.max(3, Math.round(0.6 * T / dt));
    var P = peaks(t, y, thr, i0, gap), N = peaks(t, yn, thr, i0, gap);
    var out = { xf: xf, peaksPos: P, peaksNeg: N, period: T };
    if (P.v.length < 2) { out.status = NI; out.reason = 'fewer than two peaks above ' + (thr * 1e3).toFixed(2) + ' mm'; return out; }
    var Td = (P.t[P.t.length - 1] - P.t[0]) / (P.t.length - 1), wd = 2 * Math.PI / Td;
    var Nn = P.v.length - 1, delta = Math.log(P.v[0] / P.v[Nn]) / Nn, zLog = delta / Math.sqrt(4 * Math.PI * Math.PI + delta * delta);
    out.Td = Td; out.fd = 1 / Td; out.wd = wd; out.logdec = { delta: delta, zeta: zLog, N: Nn, wn: wd / Math.sqrt(1 - zLog * zLog),
      validity: 'assumes viscous damping: with Coulomb friction the value depends on the peaks used' };
    // envelope test
    var idx = P.v.map(function (_, k) { return k; });
    if (P.v.length >= 3) {
      var le = fitLine(idx, P.v.map(Math.log)), ll = fitLine(idx, P.v);
      out.envelope = { r2exp: r2(P.v, idx.map(function (k) { return Math.exp(le.a + le.b * k); })),
                       r2lin: r2(P.v, idx.map(function (k) { return ll.a + ll.b * k; })), dropPerCycle: -ll.b };
      out.envelope.dominant = out.envelope.r2lin > out.envelope.r2exp + 0.01 ? 'Coulomb friction (linear decay)' :
        (out.envelope.r2exp > out.envelope.r2lin + 0.01 ? 'viscous (exponential decay)' : 'mixed / undecided');
    }
    // viscous + friction fit on both sequences
    var fits = [], bounded = false;
    [P.v, N.v].forEach(function (s) {
      if (s.length < 3) return;
      var L = fitLine(s.slice(0, -1), s.slice(1)), r = L.b, d = -L.a;
      if (r > 1) { r = 1; d = mean(s.slice(0, -1).map(function (v, k) { return v - s[k + 1]; }), 0, s.length - 1); bounded = true; }
      fits.push([r, d, s.length - 1]);
    });
    if (fits.length) {
      var W = 0, rr = 0, dd = 0;
      fits.forEach(function (f) { W += f[2]; rr += f[0] * f[2]; dd += f[1] * f[2]; });
      rr /= W; dd /= W;
      if (rr > 0) {
        var dv = -Math.log(rr), zv = dv / Math.sqrt(4 * Math.PI * Math.PI + dv * dv), wn = wd / Math.sqrt(1 - zv * zv);
        out.fit = { r: rr, dropPerCycle: dd, zeta: zv, wn: wn, bounded: bounded,
          validity: bounded ? 'r ≤ 1 bound active: viscous damping below resolution against the friction' : 'friction + viscous model' };
        if (opts.mass) { var k = opts.mass * wn * wn; out.fit.k = k; out.fit.c = 2 * zv * opts.mass * wn; out.fit.Fc = Math.max(dd, 0) * k / 4; }
      }
    } else out.fit = { status: NI, reason: 'fewer than 3 peaks of either sign' };
    out.status = 'ok';
    return out;
  }

  /* Step response (brief §6, Eq. 18) of x [m] to the wall x_w [m]. */
  function step(t, x, xw, opts) {
    opts = opts || {};
    var n = t.length, i, moved = -1;
    for (i = 0; i < n; i++) if (Math.abs(xw[i] - xw[0]) > 1e-6) { moved = i; break; }
    if (moved < 1) return { status: NI, reason: 'the wall never moved' };
    var stop = moved;
    for (i = n - 1; i > moved; i--) if (Math.abs(xw[i] - xw[n - 1]) > 1e-6) { stop = i + 1; break; }
    var dt = (t[n - 1] - t[0]) / (n - 1), x0 = mean(x, Math.max(0, moved - Math.round(0.2 / dt)), moved);
    var d = decay(t, x, stop, opts), xf = d.xf, s = Math.sign(xf - x0) || 1;
    var xmax = -Infinity, tp = 0;
    var win = Math.min(n, stop + Math.round((d.period || 0.2) / dt) + 5);
    for (i = moved; i < win; i++) if (s * x[i] > xmax) { xmax = s * x[i]; tp = t[i] - t[moved]; }
    xmax *= s;
    var PO = 100 * (xmax - xf) / (xf - x0), moveT = t[stop] - t[moved], G = (xf - x0) / (xw[n - 1] - xw[0]);
    var Tn = d.Td || 0.18, ideal = moveT <= Tn / 10;
    var po = { PO: PO, tp: tp, ideal: ideal, moveTime: moveT };
    if (ideal && PO > 0 && PO < 100) { var L = Math.log(PO / 100); po.zeta = -L / Math.sqrt(Math.PI * Math.PI + L * L); po.status = 'ok'; }
    else { po.status = NI; po.reason = !ideal ? 'the wall move (' + (moveT * 1e3).toFixed(0) + ' ms) is not fast against Tₙ/10 (' + (Tn * 100).toFixed(0) + ' ms)' : (PO >= 100 ? 'PO ≥ 100 %: the wall move pumped the cart' : 'no overshoot'); }
    po.validity = 'textbook PO formula: ideal (instant) step input only';
    return { status: 'ok', x0: x0, xf: xf, G: G, po: po, decay: d, moved: moved, stop: stop };
  }

  /* Mass scaling (Eq. 20): mKnown[] [kg], wn[] [rad/s] -> k [N/m], m_hidden [kg] (>= 3 masses). */
  function massScaling(mKnown, wn) {
    var distinct = {}; mKnown.forEach(function (m) { distinct[m.toFixed(5)] = 1; });
    if (Object.keys(distinct).length < 3) return { status: NI, reason: 'need runs at ≥ 3 different masses' };
    var y = wn.map(function (w) { return 1 / (w * w); }), L = fitLine(mKnown, y);
    var k = 1 / L.b, mh = L.a * k;
    return { status: 'ok', k: k, mHidden: mh, slope: L.b, intercept: L.a, r2: r2(y, mKnown.map(function (m) { return L.a + L.b * m; })), y: y };
  }

  /* Model-vs-measured metrics over all samples (Eq. 21). */
  function metrics(meas, sim) {
    var n = meas.length, mmin = Infinity, mmax = -Infinity, s2 = 0, mx = 0, mm = mean(meas, 0, n), st = 0;
    for (var i = 0; i < n; i++) {
      var r = sim[i] - meas[i];
      s2 += r * r; if (Math.abs(r) > mx) mx = Math.abs(r);
      if (meas[i] < mmin) mmin = meas[i]; if (meas[i] > mmax) mmax = meas[i];
      st += Math.pow(meas[i] - mm, 2);
    }
    var rms = Math.sqrt(s2 / n);
    return { rms: rms, max: mx, nrmse: (mmax > mmin) ? 100 * rms / (mmax - mmin) : null, r2: st > 0 ? 1 - s2 / st : null };
  }

  /* FRF fit of G0 w_n^2 / (w_n^2 - w^2 + 2j zeta w_n w) to points {f, mag, phaseDeg} by Gauss-Newton
   * (relative weighting); returns {G0, fn, zeta}. */
  function frfFit(pts) {
    if (pts.length < 4) return { status: NI, reason: 'fewer than 4 points' };
    var frf = OMTP.model.frf, best = pts.reduce(function (a, b) { return b.mag > a.mag ? b : a; });
    var x = [pts[0].mag, best.f, Math.max(0.005, Math.min(0.5, pts[0].mag / (2 * best.mag)))];
    function res(q) {
      var out = [];
      pts.forEach(function (p) {
        var w = 2 * Math.PI * p.f, wn = 2 * Math.PI * q[1];
        var H = frf.cdiv(frf.C(q[0] * wn * wn, 0), frf.C(wn * wn - w * w, 2 * q[2] * wn * w));
        var ph = p.phaseDeg * Math.PI / 180, Hm = frf.C(p.mag * Math.cos(ph), p.mag * Math.sin(ph));
        out.push((H.re - Hm.re) / p.mag, (H.im - Hm.im) / p.mag);
      });
      return out;
    }
    for (var it = 0; it < 60; it++) {
      var r0 = res(x), J = [];
      for (var j = 0; j < 3; j++) { var xp = x.slice(), e = Math.max(1e-6, Math.abs(x[j]) * 1e-6); xp[j] += e; var rp = res(xp); J.push(rp.map(function (v, k) { return (v - r0[k]) / e; })); }
      var JTJ = [[0, 0, 0], [0, 0, 0], [0, 0, 0]], JTr = [0, 0, 0];
      for (var a = 0; a < 3; a++) { for (var b = 0; b < 3; b++) for (var k = 0; k < r0.length; k++) JTJ[a][b] += J[a][k] * J[b][k]; for (k = 0; k < r0.length; k++) JTr[a] += J[a][k] * r0[k]; }
      for (a = 0; a < 3; a++) JTJ[a][a] *= 1.001;
      var dx = frf.solve(JTJ, JTr);
      x = [x[0] - dx[0], x[1] - dx[1], Math.max(1e-5, x[2] - dx[2])];
      if (Math.abs(dx[1]) < 1e-9 && Math.abs(dx[2]) < 1e-10) break;
    }
    return { status: 'ok', G0: x[0], fn: x[1], zeta: x[2] };
  }

  OMTP.model.identify = { NI: NI, peaks: peaks, decay: decay, step: step, massScaling: massScaling, metrics: metrics,
                          frfFit: frfFit, fitLine: fitLine, r2: r2 };
})();
