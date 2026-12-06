/* =============================================================================
 * model/actuator_stepper.js - the rig's actuator: a stepper that prescribes the
 * moving-wall position x_w(t) (checkpoint 2, report §5).
 *
 * The brief's engaged model  m xddot + c xdot + k x = k_c (y_m - x)  is Eq. 1 with
 * k = k2, k_c = k1, y_m = x_w. OSCAR had to ASSUME y_m was prescribed; on OMTP the
 * stepper makes it physically true while the motor's torque suffices (torqueCheck).
 *
 * Trajectories return functions x_w(t) [m] of time t [s]:
 *   trapezoid   a ramped move A -> B: |accel| = a, |speed| <= v (firmware ramp generator)
 *   idealStep   instant jump A -> B at t0 (textbook)
 *   sine        x_w = A e(t) sin(w t), e(t) = raised-cosine ramp over N cycles (firmware envelope)
 *   chirp       the firmware's continuous frequency ramp (port of host/omtp/chirp.py)
 *   replay      a rig run's recorded x_cmd, linear between samples
 * Limits (firmware 2.5.0, read from the packed configuration): travel +-35 mm,
 * step speed <= 1000 mm/s, step accel <= 15000 mm/s^2 toward +x and <= 10000 toward -x.
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.model = OMTP.model || {};

  /* Firmware limits in SI from a packed cfg (CFG keys in mm). */
  function limits(cfg) {
    cfg = cfg || {};
    function g(k, d) { return cfg[k] !== undefined ? +cfg[k] : d; }
    return {
      travel: g('TRAVEL_LIMIT_MM', 35) / 1000, vStep: g('STEP_MAX_SPEED_MM_S', 1000) / 1000,
      aStep: g('STEP_MAX_ACCEL_MM_S2', 15000) / 1000, aStepNeg: g('STEP_MAX_ACCEL_NEG_MM_S2', 10000) / 1000,
      vMax: g('MAX_SPEED_MM_S', 450) / 1000, aMax: g('MAX_ACCEL_MM_S2', 8000) / 1000,
      margin: g('SINE_LIMIT_MARGIN', 0.96), rampCycles: g('SINE_RAMP_CYCLES', 2),
      mmPerRev: g('MOTOR_MM_PER_REV', 40) / 1000
    };
  }

  function clampTravel(x, L) { return Math.max(-L.travel, Math.min(L.travel, x)); }

  /* Ramped move A -> B [m] starting at t0 [s] with speed v [m/s] and accel a [m/s^2]
   * (triangle if the distance is too short to reach v). Returns {f, T, vPeak, notes}. */
  function trapezoid(A, B, v, a, t0, L) {
    var notes = [];
    if (L) {
      var A2 = clampTravel(A, L), B2 = clampTravel(B, L);
      if (A2 !== A || B2 !== B) notes.push('wall position clamped to the travel limit ±' + (L.travel * 1000) + ' mm');
      A = A2; B = B2;
      var aLim = B < A ? L.aStepNeg : L.aStep;
      if (a > aLim) { notes.push('acceleration clamped to ' + aLim * 1000 + ' mm/s² (' + (B < A ? '−x, against the spring' : '+x') + ')'); a = aLim; }
      if (v > L.vStep) { notes.push('speed clamped to ' + L.vStep * 1000 + ' mm/s'); v = L.vStep; }
    }
    var d = Math.abs(B - A), s = B >= A ? 1 : -1, ta, tc;
    if (d * a < v * v) { ta = Math.sqrt(d / a); v = a * ta; tc = 0; } else { ta = v / a; tc = (d - v * ta) / v; }
    var T = 2 * ta + tc;
    function f(t) {
      var tm = Math.min(Math.max(t - t0, 0), T), p;
      if (tm < ta) p = 0.5 * a * tm * tm;
      else if (tm < ta + tc) p = 0.5 * a * ta * ta + v * (tm - ta);
      else p = d - 0.5 * a * (T - tm) * (T - tm);
      return A + s * p;
    }
    return { f: f, T: T, vPeak: v, a: a, A: A, B: B, notes: notes };
  }

  function idealStep(A, B, t0) { return { f: function (t) { return t >= t0 ? B : A; }, T: 0, notes: [] }; }

  /* Largest sine amplitude the firmware permits at f (FW-8):
   *   A <= min(travel, margin vMax / w, margin aMax / w^2)  [m] */
  function maxSineAmp(fHz, L) {
    var w = 2 * Math.PI * fHz;
    return Math.min(L.travel, L.margin * L.vMax / w, L.margin * L.aMax / (w * w));
  }

  /* x_w = A e(t) sin(2 pi f (t - t0)); e = 0.5 (1 - cos(pi tau / T_r)) for tau < T_r = N/f, then 1. */
  function sine(amp, fHz, t0, L, envelope) {
    var notes = [], Amax = L ? maxSineAmp(fHz, L) : Infinity;
    if (amp > Amax) { notes.push('amplitude reduced to ' + (Amax * 1000).toFixed(3) + ' mm (firmware speed/accel limit, FW-8)'); amp = Amax; }
    var w = 2 * Math.PI * fHz, Tr = (L ? L.rampCycles : 2) / fHz;
    function f(t) {
      var tau = t - t0;
      if (tau <= 0) return 0;
      var e = (envelope === false || tau >= Tr) ? 1 : 0.5 * (1 - Math.cos(Math.PI * tau / Tr));
      return amp * e * Math.sin(w * tau);
    }
    return { f: f, amp: amp, T: Tr, notes: notes };
  }

  /* Firmware chirp profile (port of host/omtp/chirp.py ChirpProfile, all in SI). */
  function chirpProfile(amp, f0, f1, rate, L) {
    var k = f1 > f0 ? rate : -rate, df = Math.abs(f1 - f0), N = L.rampCycles;
    var blend = Math.min(N / Math.min(f0, f1), df / rate), sweep = df / rate + blend, ramp = N / f0;
    function ampAt(f) {
      var w = 2 * Math.PI * f, u = 2 * Math.PI * rate / (w * w);
      var av = L.margin * L.vMax / (w * (1 + 2 * u)), aa = L.margin * L.aMax / (w * w * (1 + 5.5 * u + 6 * u * u));
      return Math.pow(Math.pow(amp, -6) + Math.pow(L.travel, -6) + Math.pow(av, -6) + Math.pow(aa, -6), -1 / 6);
    }
    function freqPhase(t) {
      if (t < ramp) return [f0, f0 * t];
      var c0 = f0 * ramp, tau = t - ramp, tb = blend, Ts = sweep, u, v, r;
      if (tau >= Ts) return [f1, c0 + 0.5 * (f0 + f1) * Ts + f1 * (tau - Ts)];
      if (tau < tb) { u = tau / tb; return [f0 + k * tb * (u * u * u - u * u * u * u / 2), c0 + f0 * tau + k * tb * tb * (Math.pow(u, 4) / 4 - Math.pow(u, 5) / 10)]; }
      if (tau <= Ts - tb) return [f0 + k * tb / 2 + k * (tau - tb), c0 + f0 * tau + 0.15 * k * tb * tb + k * tb / 2 * (tau - tb) + k * (tau - tb) * (tau - tb) / 2];
      r = Ts - tau; v = r / tb;
      return [f1 - k * tb * (v * v * v - v * v * v * v / 2), c0 + 0.5 * (f0 + f1) * Ts - (f1 * r - k * tb * tb * (Math.pow(v, 4) / 4 - Math.pow(v, 5) / 10))];
    }
    return { ampAt: ampAt, freqPhase: freqPhase, ramp: ramp, sweep: sweep, duration: ramp + sweep + N / f1 };
  }

  /* x_w(t) of the chirp with its ramp-up envelope; ramp-down after the sweep. */
  function chirp(amp, f0, f1, rate, t0, L) {
    var P = chirpProfile(amp, f0, f1, rate, L);
    var downStart = P.ramp + P.sweep, Tdown = L.rampCycles / f1;
    function f(t) {
      var tau = t - t0;
      if (tau <= 0) return 0;
      var fp = P.freqPhase(tau), e = 1;
      if (tau < P.ramp) e = 0.5 * (1 - Math.cos(Math.PI * tau / P.ramp));
      else if (tau > downStart) e = Math.max(0, 0.5 * (1 + Math.cos(Math.PI * Math.min(1, (tau - downStart) / Tdown))));
      return P.ampAt(fp[0]) * e * Math.sin(2 * Math.PI * (fp[1] - Math.floor(fp[1])));
    }
    return { f: f, profile: P, T: P.duration, notes: [] };
  }

  /* A recorded x_cmd [m] at times t [s], linear between samples (binary search). */
  function replay(t, xw) {
    var n = t.length;
    function f(tt) {
      if (tt <= t[0]) return xw[0];
      if (tt >= t[n - 1]) return xw[n - 1];
      var lo = 0, hi = n - 1;
      while (hi - lo > 1) { var mid = (lo + hi) >> 1; if (t[mid] <= tt) lo = mid; else hi = mid; }
      return xw[lo] + (xw[hi] - xw[lo]) * (tt - t[lo]) / (t[hi] - t[lo]);
    }
    return { f: f, T: t[n - 1] - t[0], notes: [] };
  }

  /* Stepper rotor model (optional, W-M7):
   *   J_r thetaddot + B thetadot + K_h (theta - theta_cmd) = -T_load,  K_h ~ T_hold N_r (N_r = 50)
   *   rotor natural frequency f_r = sqrt(K_h / J_r) / (2 pi);  wall error = r_p (theta - theta_cmd).
   * Constants are ILLUSTRATIVE (a NEMA 23, ~1 N m holding torque). */
  var ROTOR_DEFAULT = { J: 4.8e-5, B: 1e-4, Thold: 1.0, Nr: 50 };
  function rotorInfo(R) {
    var Kh = R.Thold * R.Nr;
    return { Kh: Kh, fr: Math.sqrt(Kh / R.J) / (2 * Math.PI), zr: R.B / (2 * Math.sqrt(Kh * R.J)) };
  }

  /* Torque check (W-M7). Newton on the wall (mass m_wall, x positive to the right):
   *   m_wall x_w'' = F_belt + F_pre + k1 (x - x_w)      (F_pre: spring preload pushing the wall toward +x)
   *   => belt force  F_belt = m_wall x_w'' - F_pre + k1 (x_w - x)          [N]
   *   motor torque   T = J_r alpha + r_p F_belt,  alpha = x_w'' / r_p       [N m],  r_p = MOTOR_MM_PER_REV / (2 pi)
   * compared with the pull-out torque at the rotor speed (table [[rpm, N m], ...]); margin < 1 = missed steps.
   * The preload makes -x moves (against the spring) need more torque than +x moves.
   * ILLUSTRATIVE constants (NEMA 23 at 1.5 A), chosen to be consistent with the rig, which loses steps at
   * 15000 mm/s^2 toward -x but not at 10000 (or toward +x). Not measured values. */
  var PULLOUT_DEFAULT = [[0, 0.55], [300, 0.45], [600, 0.30], [1000, 0.17], [1500, 0.08]];
  var TORQUE_DEFAULT = { mWall: 0.30, Fpre: 4.0, J: 4.8e-5 };
  function torqueCheck(t, xw, x, p, L, opts) {
    opts = opts || {};
    var rp = L.mmPerRev / (2 * Math.PI);
    var mWall = opts.mWall !== undefined ? opts.mWall : TORQUE_DEFAULT.mWall;
    var Fpre = opts.Fpre !== undefined ? opts.Fpre : TORQUE_DEFAULT.Fpre;
    var J = opts.J !== undefined ? opts.J : TORQUE_DEFAULT.J, table = opts.table || PULLOUT_DEFAULT;
    var n = t.length, margin = new Float64Array(n), Treq = new Float64Array(n), missed = 0, minM = Infinity, at = 0;
    for (var i = 1; i < n - 1; i++) {
      var dt = t[i + 1] - t[i - 1], vw = (xw[i + 1] - xw[i - 1]) / dt;
      var aw = (xw[i + 1] - 2 * xw[i] + xw[i - 1]) / Math.pow(dt / 2, 2);
      var Fbelt = mWall * aw - Fpre + p.k1 * (xw[i] - x[i]);
      var T = Math.abs(J * aw / rp + rp * Fbelt), rpm = Math.abs(vw) / L.mmPerRev * 60;
      Treq[i] = T;
      margin[i] = T > 1e-9 ? interp(table, rpm) / T : 99;
      if (margin[i] < 1) missed++;
      if (margin[i] < minM) { minM = margin[i]; at = t[i]; }
    }
    margin[0] = margin[1]; margin[n - 1] = margin[n - 2];
    return { margin: margin, torque: Treq, minMargin: minM, atT: at, missed: missed, rp: rp,
             note: 'illustrative motor curve, wall mass and spring preload (consistent with the rig losing steps at ' +
                   '15000 mm/s² toward −x); not measured values' };
  }

  function interp(table, x) {
    if (x <= table[0][0]) return table[0][1];
    for (var i = 1; i < table.length; i++) {
      if (x <= table[i][0]) {
        var a = table[i - 1], b = table[i];
        return a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]);
      }
    }
    return table[table.length - 1][1];
  }

  OMTP.model.stepper = { limits: limits, trapezoid: trapezoid, idealStep: idealStep, sine: sine, maxSineAmp: maxSineAmp,
                         chirp: chirp, chirpProfile: chirpProfile, replay: replay, ROTOR_DEFAULT: ROTOR_DEFAULT,
                         rotorInfo: rotorInfo, torqueCheck: torqueCheck, PULLOUT_DEFAULT: PULLOUT_DEFAULT,
                         TORQUE_DEFAULT: TORQUE_DEFAULT };
})();
