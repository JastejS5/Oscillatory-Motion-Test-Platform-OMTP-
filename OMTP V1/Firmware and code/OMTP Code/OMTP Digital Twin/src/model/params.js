/* =============================================================================
 * model/params.js - parameter sets and derived quantities (no DOM).
 *
 * All values SI: kg, N/m, N*s/m, N. A parameter object p is flat:
 *   p.m_cart, p.m_added, p.m_damper, p.m_hidden   [kg]   moving-mass breakdown
 *   p.k1   [N/m]  spring between the moving wall and the cart  (OSCAR: k_c)
 *   p.k2   [N/m]  spring between the cart and the fixed wall   (OSCAR: k)
 *   p.c    [N*s/m] viscous damping (incl. the eddy-current damper when on)
 *   p.Fc   [N]    Coulomb (kinetic) friction,  p.FsRatio = Fs/Fc (static/kinetic)
 * Presets come from the Python twin's parameter sets (host/params/*.json),
 * copied in by build/pack_data.py with their provenance - never typed by hand.
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.model = OMTP.model || {};

  /* Editable parameters: key, label, unit, slider range, step, display factor. */
  var META = [
    { key: 'm_cart', label: 'Cart mass', sym: 'm_cart', unit: 'kg', min: 0.05, max: 2.0, step: 0.001 },
    { key: 'm_added', label: 'Added mass', sym: 'm_added', unit: 'kg', min: -0.2, max: 0.5, step: 0.001 },
    { key: 'm_hidden', label: 'Hidden mass', sym: 'm_hidden', unit: 'kg', min: 0, max: 0.2, step: 0.001 },
    { key: 'k1', label: 'Spring k₁ (wall side)', sym: 'k1', unit: 'N/m', min: 10, max: 1500, step: 0.1 },
    { key: 'k2', label: 'Spring k₂ (fixed side)', sym: 'k2', unit: 'N/m', min: 0, max: 1500, step: 0.1 },
    { key: 'c', label: 'Viscous damping c', sym: 'c', unit: 'N·s/m', min: 0, max: 60, step: 0.001 },
    { key: 'Fc', label: 'Coulomb friction F_c', sym: 'Fc', unit: 'N', min: 0, max: 1.0, step: 0.001 },
    { key: 'FsRatio', label: 'Static/kinetic F_s/F_c', sym: 'Fs/Fc', unit: '–', min: 1, max: 2, step: 0.01 }
  ];

  /* Total moving mass m = m_cart + m_added + m_damper + m_hidden  [kg] */
  function totalMass(p) {
    return p.m_cart + (p.m_added || 0) + (p.m_damper || 0) + (p.m_hidden || 0);
  }

  /* Derived quantities of the linear cart (report Eq. 3-5):
   *   k = k1 + k2,  wn = sqrt(k/m) [rad/s],  fn = wn/(2 pi) [Hz]
   *   zeta = c / (2 sqrt(k m)),  c_cr = 2 sqrt(k m) [N*s/m]
   *   G0 = k1/(k1 + k2) (static gain x/x_w),  wd = wn sqrt(1 - zeta^2),  Q = 1/(2 zeta)
   *   dead band = +-Fs/k [m] (friction holds the cart anywhere inside it) */
  function derived(p) {
    var m = totalMass(p), k = p.k1 + p.k2;
    var wn = Math.sqrt(k / m), ccr = 2 * Math.sqrt(k * m), z = p.c / ccr;
    return {
      m: m, k: k, wn: wn, fn: wn / (2 * Math.PI), zeta: z, c_cr: ccr, G0: p.k1 / k,
      wd: z < 1 ? wn * Math.sqrt(1 - z * z) : NaN, Q: z > 0 ? 1 / (2 * z) : Infinity,
      deadBand: (p.Fc * (p.FsRatio || 1)) / k
    };
  }

  /* A parameter object from a packed Python parameter set and configuration.
   * The source of every value is kept for the badges (measured / identified /
   * assumed / preset). */
  function fromPythonSet(set, configName) {
    var P = set.params, cfg = (set.configs || {})[configName] || {};
    function val(key, def) { return P[key] && P[key].value !== undefined ? P[key].value : def; }
    function src(key) { return P[key] ? (P[key].source || 'preset') : 'default'; }
    var damper = (P.damper || {})[cfg.damper || 'off'] || { c_N_s_m: 0, mass_g: 0 };
    var p = {
      m_cart: val('m_cart_kg', 0.5), m_added: (cfg.added_mass_g || 0) / 1000, m_damper: (damper.mass_g || 0) / 1000,
      m_hidden: val('m_hidden_kg', 0), k1: val('k1_N_m', 100), k2: val('k2_N_m', 100),
      c: val('c_N_s_m', 0) + (damper.c_N_s_m || 0), Fc: val('Fc_N', 0), FsRatio: val('Fs_over_Fc', 1),
      damperOn: (cfg.damper || 'off') !== 'off'
    };
    p.sources = {
      m_cart: src('m_cart_kg'), m_added: 'preset', m_hidden: src('m_hidden_kg'), k1: src('k1_N_m'),
      k2: src('k2_N_m'), c: (damper.c_N_s_m ? 'assumed' : src('c_N_s_m')), Fc: src('Fc_N'), FsRatio: src('Fs_over_Fc')
    };
    p.notes = {};
    Object.keys(P).forEach(function (k) { if (P[k] && P[k].note) p.notes[k] = P[k].note; });
    return p;
  }

  /* OSCAR ID 1 (MSE 281 Lab 1 values): m = 0.750 kg, k = 824.19 N/m, c = 3.465 N*s/m.
   * Lab 1 gives only the total stiffness; the k1/k2 split is ASSUMED 50/50. */
  var OSCAR_ID1 = {
    m_cart: 0.750, m_added: 0, m_damper: 0, m_hidden: 0, k1: 412.095, k2: 412.095, c: 3.465, Fc: 0, FsRatio: 1,
    damperOn: false,
    sources: { m_cart: 'measured', m_added: 'preset', m_hidden: 'preset', k1: 'assumed', k2: 'assumed', c: 'measured',
               Fc: 'preset', FsRatio: 'preset' },
    notes: { k1_N_m: 'Lab 1 gives k = 824.19 N/m total; split 50/50 assumed' }
  };

  function clone(p) { return JSON.parse(JSON.stringify(p)); }

  OMTP.model.params = { META: META, totalMass: totalMass, derived: derived, fromPythonSet: fromPythonSet,
                        OSCAR_ID1: OSCAR_ID1, clone: clone };
})();
