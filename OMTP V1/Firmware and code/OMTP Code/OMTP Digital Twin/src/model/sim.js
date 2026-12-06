/* =============================================================================
 * model/sim.js - assembles the enabled blocks into one simulation that advances
 * sample by sample (no DOM). The live animation and the "Compute" plots run this
 * SAME code: the animation calls step() per frame, the plots call run(T), so the
 * moving picture and the plotted record are identical (W-A2, W-N3, W-N4).
 *
 * Per sample period dt (1 ms) the integrator takes n inner steps of h = dt/n with
 * n = max(4, ceil(50 f_max dt)) over the enabled blocks (W-N1: h <= 1/(50 f_max)):
 *   1. the wall x_w: prescribed (stepper / ideal / replay), stepper rotor model, or DC motor
 *      (RK4 of the motor states; with load feedback T_load = r_p k1 (x_w - x))
 *   2. the cart, Eq. 2, by RK4 with the stick-slip rule (solvers.cartSubstep)
 *   3. the virtual accelerometer and RC filter, Eq. 14-15, by RK4 (sensors.sensorStep)
 * The motor and the cart are advanced one after the other within each inner step
 * (the cart sees the wall moving linearly over h); with h <= 31 us for the motor's
 * electrical pole the splitting error is far below the plotted resolution.
 *
 * Subsystems (brief §8.4 "each subsystem independently runnable"):
 *   'cart'    cart, engaged (wall follows the actuator) or disengaged (x_w = 0, free response)
 *   'motor'   DC motor alone (no load)
 *   'sensor'  accelerometer + RC filter alone, on a prescribed cart acceleration a = A sin(w t)
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.model = OMTP.model || {};
  var M = OMTP.model;

  /* DC motor state derivative (Eq. 10 / 11) for voltage V [V] and load torque Tl [N m].
   *  full:  s = [i, w, theta]:  i' = (V - R i - K_b w)/L,  w' = (K_t i - B w - T_l)/J,  theta' = w
   *  first: s = [w, theta]:     tau_m w' + w = K_m V - K_l T_l,  K_l = R / (R B + K_t K_b),  theta' = w */
  function motorDeriv(Mo, full, fo, V, Tl, s) {
    if (full) return [(V - Mo.R * s[0] - Mo.Kb * s[1]) / Mo.L, (Mo.Kt * s[0] - Mo.B * s[1] - Tl) / Mo.J, s[1]];
    return [(fo.Km * V - s[0] - fo.Kl * Tl) / fo.tau, s[0]];
  }

  /* Build the wall trajectory x_w(t) [m] for the stepper / ideal actuator from the input spec
   * (lengths in mm in the spec, converted here). Returns {f, notes, T}. */
  function wallInput(cfg) {
    var I = cfg.input, L = cfg.limits, ideal = cfg.actuator === 'ideal', mm = 1e-3;
    if (I.type === 'sine') return M.stepper.sine(I.amp_mm * mm, I.f, I.t0, ideal ? null : L, ideal ? false : I.envelope);
    if (I.type === 'chirp') return M.stepper.chirp(I.amp_mm * mm, I.f0, I.f1, I.rate, I.t0, L);
    if (I.type === 'replay' && cfg.run) {
      var R = cfg.run, n = R.t.length, t = new Float64Array(n), u = new Float64Array(n);
      for (var i = 0; i < n; i++) { t[i] = R.t[i]; u[i] = R.xcmd[i] * mm; }
      return M.stepper.replay(t, u);
    }
    if (ideal || I.ideal) return M.stepper.idealStep(I.A_mm * mm, I.B_mm * mm, I.t0);
    return M.stepper.trapezoid(I.A_mm * mm, I.B_mm * mm, I.v * mm, I.a * mm, I.t0, L);
  }

  /* cfg: {p, friction, subsystem, engaged, actuator, input, ic{x0_mm, v0_mm_s}, motor, motorModel,
   *       voltage{type, V0, f, t0}, sens, filterOn, limits, rotor{on, J, B, Thold, Nr}, run, sensorInput{A, f}, dt} */
  function Sim(cfg) {
    this.cfg = cfg;
    var dt = this.dt = cfg.dt || 1e-3;
    var p = cfg.p, K = this.K = M.cart.constants(p, cfg.friction);
    this.notes = [];
    this.sub = cfg.subsystem || 'cart';
    this.motorOn = this.sub === 'motor' || (this.sub === 'cart' && cfg.engaged && /^dc/.test(cfg.actuator));
    this.loadFb = cfg.actuator === 'dc_load';
    this.rotorOn = this.sub === 'cart' && cfg.engaged && cfg.actuator === 'stepper' && cfg.rotor && cfg.rotor.on;
    var fmax = Math.sqrt(K.k / K.m) / (2 * Math.PI);
    fmax = Math.max(fmax, cfg.sens.fa);
    this.fo = null;
    if (this.motorOn) {
      var Mo = cfg.motor, fo = M.dcmotor.firstOrder(Mo);
      fo.Kl = Mo.R / (Mo.R * Mo.B + Mo.Kt * Mo.Kb);
      this.fo = fo; this.full = cfg.motorModel === 'full';
      fmax = Math.max(fmax, 1 / (2 * Math.PI * (this.full ? Math.min(fo.tauE, fo.tau) : fo.tau)));
      this.Vf = M.dcmotor.voltage(cfg.voltage);
      this.ms = this.full ? [0, 0, 0] : [0, 0];
      this.rp = Mo.rp;
    }
    if (this.rotorOn) {
      var ri = M.stepper.rotorInfo(cfg.rotor);
      this.Kh = ri.Kh; fmax = Math.max(fmax, ri.fr);
      this.rp = cfg.limits.mmPerRev / (2 * Math.PI);
    }
    this.nInner = M.solvers.substepsFor(dt, fmax, 4);
    this.h = dt / this.nInner;
    this.travel = cfg.limits.travel;
    // wall input
    this.wall = null;
    if (this.sub === 'cart' && cfg.engaged && !this.motorOn) {
      this.wall = wallInput(cfg);
      this.notes = this.notes.concat(this.wall.notes || []);
    }
    // initial state
    this.t = 0; this.i = 0;
    var xw0 = this.wallAt(0);
    this.xw = xw0;
    if (this.sub === 'sensor') {
      var A = cfg.sensorInput.A, w = 2 * Math.PI * cfg.sensorInput.f;
      this.x = 0; this.v = -A / w;
    } else if (this.sub === 'motor') { this.x = 0; this.v = 0; }
    else if (!cfg.engaged) { this.x = cfg.ic.x0_mm * 1e-3; this.v = cfg.ic.v0_mm_s * 1e-3; }
    else if (cfg.ic && cfg.ic.x0Override !== undefined && cfg.ic.x0Override !== null) { this.x = cfg.ic.x0Override * 1e-3; this.v = 0; }
    else { this.x = K.k1 * xw0 / K.k; this.v = 0; }
    this.stuck = false;
    if (this.rotorOn) { this.th = xw0 / this.rp; this.thd = 0; }
    this.a = this.accelNow(this.t);
    var wa = 2 * Math.PI * cfg.sens.fa;
    this.ss = [-this.a / (wa * wa), 0, this.a];     // sensor starts at rest, reading a(0)
    this.lim = 0;
    this.rec = { t: [], xw: [], xcmd: [], x: [], v: [], a: [], stuck: [], z: [], ahat: [], filt: [], w: [], th: [], V: [], cur: [], lim: [] };
    this.hitLimitAt = null;
    this.record();
  }

  Sim.prototype.wallAt = function (t) {
    if (this.sub !== 'cart' || !this.cfg.engaged) return 0;
    if (this.motorOn) return this.rp * this.ms[this.full ? 2 : 1];
    if (this.rotorOn && this.th !== undefined) return this.rp * this.th;
    return this.wall.f(t);
  };

  Sim.prototype.accelNow = function (t) {
    if (this.sub === 'sensor') { var S = this.cfg.sensorInput; return S.A * Math.sin(2 * Math.PI * S.f * t); }
    if (this.sub === 'motor') return 0;
    return M.solvers.cartAccel(this.K, this.x, this.v, this.xw, this.stuck);
  };

  Sim.prototype.record = function () {
    var R = this.rec, Sx = this.cfg.sens;
    R.t.push(this.t); R.xw.push(this.xw); R.x.push(this.x); R.v.push(this.v); R.a.push(this.a);
    R.xcmd.push(this.wall ? this.wall.f(this.t) : this.xw);
    R.stuck.push(this.stuck ? 1 : 0); R.z.push(this.ss[0]); R.ahat.push(M.sensors.aHat(Sx, this.ss[0]));
    R.filt.push(this.cfg.filterOn ? this.ss[2] : M.sensors.aHat(Sx, this.ss[0]));
    if (this.motorOn) {
      var f = this.full;
      R.w.push(this.ms[f ? 1 : 0]); R.th.push(this.ms[f ? 2 : 1]); R.V.push(this.Vf(this.t)); R.cur.push(f ? this.ms[0] : NaN);
    }
    R.lim.push(this.lim);
  };

  /* Advance one sample period dt. */
  Sim.prototype.step = function () {
    var n = this.nInner, h = this.h, K = this.K, cfg = this.cfg, t0 = this.t, a0 = this.a, self = this;
    this.lim = 0;
    for (var s = 0; s < n; s++) {
      var ta = t0 + s * h, tb = ta + h, ua = this.xw, ub;
      // 1. wall
      if (this.motorOn) {
        var Tl = (this.loadFb && this.sub === 'cart') ? this.rp * K.k1 * (this.xw - this.x) : 0;
        var Mo = cfg.motor, full = this.full, fo = this.fo, Vf = this.Vf;
        this.ms = M.solvers.rk4Step(function (tt, y) { return motorDeriv(Mo, full, fo, Vf(tt), Tl, y); }, ta, this.ms, h);
        var ith = full ? 2 : 1, iw = full ? 1 : 0, thMax = this.travel / this.rp;
        if (this.sub === 'cart' && (this.ms[ith] > thMax || this.ms[ith] < -thMax)) {   // wall on its end stop
          this.ms[ith] = Math.max(-thMax, Math.min(thMax, this.ms[ith]));
          if (this.ms[iw] * this.ms[ith] > 0) this.ms[iw] = 0;
          this.lim = 1; if (this.hitLimitAt === null) this.hitLimitAt = tb;
        }
        ub = this.sub === 'cart' ? this.rp * this.ms[ith] : 0;
      } else if (this.rotorOn) {
        // J th'' + B th' + K_h (th - th_cmd) = -T_load,  T_load = r_p k1 (x_w - x)
        var R = cfg.rotor, Kh = this.Kh, rp = this.rp, xcart = this.x, wall = this.wall;
        var y = M.solvers.rk4Step(function (tt, q) {
          var Tl2 = rp * K.k1 * (rp * q[0] - xcart);
          return [q[1], (-R.B * q[1] - Kh * (q[0] - wall.f(tt) / rp) - Tl2) / R.J];
        }, ta, [this.th, this.thd], h);
        this.th = y[0]; this.thd = y[1]; ub = rp * this.th;
      } else ub = this.wallAt(tb);
      // 2. cart
      if (this.sub === 'sensor') {
        var SI = cfg.sensorInput, w = 2 * Math.PI * SI.f;
        this.x = -SI.A / (w * w) * Math.sin(w * tb); this.v = -SI.A / w * Math.cos(w * tb);
      } else if (this.sub === 'cart') {
        var st = M.solvers.cartSubstep(this.x, this.v, ua, ub, h, K);
        this.x = st.x; this.v = st.v; this.stuck = st.stuck;
      }
      this.xw = ub;
      var a1 = this.accelNow(tb);
      // 3. sensors (acceleration linear a0 -> a1 over the inner step)
      this.ss = M.sensors.sensorStep(this.ss, a0, a1, h, cfg.sens, cfg.filterOn);
      a0 = a1;
    }
    this.a = a0;
    this.i++; this.t = this.i * this.dt;
    this.record();
    void self;
  };

  /* Integrate to time T [s] (whole record, "Compute" mode). */
  Sim.prototype.run = function (T) { var n = Math.round(T / this.dt); while (this.i < n) this.step(); return this.rec; };

  /* Sample index at time t. */
  Sim.prototype.index = function (t) { return Math.max(0, Math.min(this.rec.t.length - 1, Math.round(t / this.dt))); };

  /* x0 for a replay: mean of the measured x in the pre-trigger window (<= 0.5 s before
   * the wall first moves), as the Python twin's runs.initial_state (TW-F1). t [s], x and xcmd [mm]. */
  function initialState(t, x, xcmd, pre) {
    pre = pre || 0.5;
    var i, n = t.length, mv = n;
    for (i = 0; i < n; i++) if (Math.abs(xcmd[i] - xcmd[0]) > 1e-3) { mv = i; break; }
    if (mv <= 1) return { x0: x[0], window: [t[0], t[0]] };
    var j0 = 0; while (j0 < mv - 1 && t[j0] < t[mv - 1] - pre) j0++;
    var s = 0; for (i = j0; i < mv; i++) s += x[i];
    return { x0: s / (mv - j0), window: [t[j0], t[mv - 1]] };
  }

  /* Replay a rig run through a model level (W-D3): M1 linear, M2 + Coulomb, M3 + mouse (delay, quantisation).
   * run: {t[] s, xcmd[] mm, x[] mm, cpi, phase_delay_s}. Returns {x[] mm (model as the sensor reports it), xTrue[] mm, stuck}. */
  function replayRun(run, p, level, opts) {
    opts = opts || {};
    var n = run.t.length, u = new Float64Array(n), i;
    for (i = 0; i < n; i++) u[i] = run.xcmd[i] * 1e-3;
    var friction = level === 'M0' || level === 'M1' ? { mode: 'off' } : { mode: 'coulomb' };
    if (opts.Fc !== undefined) friction.Fc = opts.Fc;
    var K = M.cart.constants(p, friction), dt = (run.t[n - 1] - run.t[0]) / (n - 1);
    var nsub = M.solvers.substepsFor(dt, Math.sqrt(K.k / K.m) / (2 * Math.PI), 4);
    var x0 = initialState(run.t, run.x, run.xcmd).x0 * 1e-3;
    var r = M.solvers.cartRK4(run.t, u, K, x0, 0, nsub), xt = new Float64Array(n), xs;
    for (i = 0; i < n; i++) xt[i] = r.x[i] * 1e3;
    xs = xt;
    if (level === 'M3') xs = M.sensors.mouse(run.t, xt, run.phase_delay_s || 0, 25.4 / (run.cpi || 800));
    return { x: xs, xTrue: xt, stuck: r.stuck, nsub: nsub, x0_mm: x0 * 1e3 };
  }

  M.sim = { Sim: Sim, wallInput: wallInput, motorDeriv: motorDeriv, initialState: initialState, replayRun: replayRun };
})();
