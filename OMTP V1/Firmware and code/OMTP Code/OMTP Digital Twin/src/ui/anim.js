/* =============================================================================
 * ui/anim.js - side-view schematic of the rig, to scale in x (W-A1, W-A4-A6).
 *
 * Geometry [mm] along x (equilibrium positions): fixed wall | k2 | cart | k1 | moving wall,
 * the wall clamped to the belt's upper run; the belt loops round an idler (between the cart and the wall) and the motor
 * pulley (r_p = 40 mm / 2 pi). Displacements are drawn x exaggeration (labelled when not 1x).
 * The wheels turn by x / r_wheel, the pulley by x_w / r_p (or by the motor angle theta).
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.ui = OMTP.ui || {};
  var css = function (n) { return OMTP.ui.plots.css(n); };

  var G = { wallT: 12, L2: 170, cartW: 90, L1: 170, wallW: 12, beltGap: 120, rWheel: 8, idlerBack: 115 };

  function Anim(canvas) { this.cv = canvas; this.state = null; this.colors = null; }

  Anim.prototype.refreshColors = function () {
    this.colors = { bg: css('--anim-bg'), line: css('--text'), dim: css('--text-dim'), accent: css('--accent'),
                    meas: css('--meas'), warn: css('--warn'), grid: css('--plot-grid'), fill: css('--anim-fill'),
                    sensor: css('--sensor'), mono: css('--mono'), sans: css('--sans'), theory: css('--theory') };
  };

  Anim.prototype.draw = function (s) {
    var cv = this.cv, dpr = window.devicePixelRatio || 1, r = cv.getBoundingClientRect();
    var W = Math.max(300, Math.floor(r.width)), H = Math.max(100, Math.floor(r.height));
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
    if (!this.colors) this.refreshColors();
    var C = this.colors, ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = C.bg; ctx.fillRect(0, 0, W, H);
    var ex = s.exag || 1;
    // layout along x [mm]
    var X0 = 0, xWallFace = X0 + G.wallT, xCart0 = xWallFace + G.L2, xCartR0 = xCart0 + G.cartW;
    var xMW0 = xCartR0 + G.L1, xPulley = xMW0 + G.wallW + G.beltGap, total = xPulley + 70;
    var pad = 24, S = (W - 2 * pad) / total;                      // px per mm
    function X(mm) { return pad + mm * S; }
    var ground = H - 30, cartTop = ground - 62, cartBot = ground - 16, springY = (cartTop + cartBot) / 2;
    var x = (s.x || 0) * 1e3 * ex, xw = (s.xw || 0) * 1e3 * ex;   // displayed displacements [mm]
    var cartL = xCart0 + x, cartR = xCartR0 + x, mwL = xMW0 + xw, mwR = mwL + G.wallW;
    ctx.lineWidth = 1.25; ctx.strokeStyle = C.line; ctx.fillStyle = C.fill;
    ctx.font = '11px ' + C.sans;
    // ground and rail
    ctx.beginPath(); ctx.moveTo(X(X0), ground + 0.5); ctx.lineTo(X(total), ground + 0.5); ctx.stroke();
    hatch(ctx, X(X0), ground, X(total) - X(X0), 6, C.dim, 8);
    // fixed wall
    ctx.fillStyle = C.fill; ctx.fillRect(X(X0), cartTop - 28, G.wallT * S, ground - cartTop + 28);
    hatch(ctx, X(X0), cartTop - 28, G.wallT * S, ground - cartTop + 28, C.dim, 6);
    ctx.strokeRect(X(X0) + 0.5, cartTop - 28 + 0.5, G.wallT * S, ground - cartTop + 28);
    // springs
    var dimSub = s.mode === 'motor' || s.mode === 'sensor';
    ctx.strokeStyle = C.line;
    zigzag(ctx, X(xWallFace), X(cartL), springY - 8, 12, 7);
    label(ctx, 'k₂', (X(xWallFace) + X(cartL)) / 2, springY - 22, C.dim);
    var connected = s.mode === 'cart' && s.engaged;
    ctx.globalAlpha = connected || s.mode === 'cart' ? 1 : 0.35;
    zigzag(ctx, X(cartR), X(mwL), springY - 8, 12, 7);
    label(ctx, 'k₁', (X(cartR) + X(mwL)) / 2, springY - 22, C.dim);
    ctx.globalAlpha = 1;
    // damper magnets and copper plate
    if (s.damperOn) {
      ctx.fillStyle = '#c47a3a'; ctx.fillRect(X(xCart0 - 30), ground - 5, (G.cartW + 60) * S, 4);
      for (var mgi = 0; mgi < 2; mgi++) {
        var mx = X(cartL + 18 + mgi * 40);
        ctx.fillStyle = '#d04040'; ctx.fillRect(mx, cartBot + 1, 8, 4); ctx.fillStyle = '#4060d0'; ctx.fillRect(mx + 8, cartBot + 1, 8, 4);
      }
      label(ctx, 'eddy-current damper', X(cartL + G.cartW / 2), ground + 16, C.dim);
    }
    // cart body
    ctx.fillStyle = C.fill; ctx.strokeStyle = s.stuck ? C.warn : C.line; ctx.lineWidth = s.stuck ? 2 : 1.25;
    ctx.fillRect(X(cartL), cartTop, G.cartW * S, cartBot - cartTop);
    if (s.stuck) hatch(ctx, X(cartL), cartTop, G.cartW * S, cartBot - cartTop, C.warn, 7);
    ctx.strokeRect(X(cartL) + 0.5, cartTop + 0.5, G.cartW * S, cartBot - cartTop);
    ctx.lineWidth = 1.25;
    ctx.fillStyle = C.line; ctx.textAlign = 'center';
    ctx.fillText(s.stuck ? 'm · STUCK' : 'm', X(cartL + G.cartW / 2), cartTop + 13);
    // wheels (rotate by x / r_wheel)
    var wr = Math.min(7, (cartBot - ground) * -0.5 + 7), ang = (s.x || 0) * 1e3 * ex / G.rWheel;
    [0.2, 0.8].forEach(function (f) { wheel(ctx, X(cartL + f * G.cartW), ground - wr, wr, ang, C); });
    // proof mass of the virtual accelerometer (z exaggerated)
    if (s.showProof) {
      var bx = X(cartL + G.cartW / 2), by = cartBot - 14, zpx = Math.max(-14, Math.min(14, (s.z || 0) * s.zGain * 1e3 * S));
      ctx.strokeStyle = C.sensor; ctx.strokeRect(bx - 18, by - 7, 36, 14);
      ctx.fillStyle = C.sensor; ctx.fillRect(bx - 4 + zpx, by - 5, 8, 10);
      ctx.font = '9px ' + C.mono; ctx.fillText('z ×' + fmtGain(s.zGain), bx, by + 18);
      ctx.font = '11px ' + C.sans;
    }
    // ghost cart (measured position)
    if (s.ghost !== null && s.ghost !== undefined && isFinite(s.ghost)) {
      var gl = xCart0 + s.ghost * 1e3 * ex;
      ctx.setLineDash([5, 3]); ctx.strokeStyle = C.meas; ctx.lineWidth = 1.5;
      ctx.strokeRect(X(gl) + 0.5, cartTop - 6 + 0.5, G.cartW * S, cartBot - cartTop + 12);
      ctx.setLineDash([]); ctx.lineWidth = 1.25;
      ctx.fillStyle = C.meas; ctx.fillText('measured', X(gl + G.cartW / 2), cartTop - 10);
    }
    // moving wall on its rail
    var wallTop = cartTop - 28, wallCol = s.lim ? C.warn : C.line;
    ctx.globalAlpha = dimSub ? 0.4 : 1;
    ctx.fillStyle = s.lim ? C.warn : C.fill; ctx.globalAlpha *= s.lim ? 0.35 : 1;
    ctx.fillRect(X(mwL), wallTop, G.wallW * S, ground - 14 - wallTop);
    ctx.globalAlpha = dimSub ? 0.4 : 1;
    ctx.strokeStyle = wallCol; ctx.lineWidth = s.lim ? 2.5 : 1.25;
    ctx.strokeRect(X(mwL) + 0.5, wallTop + 0.5, G.wallW * S, ground - 14 - wallTop);
    ctx.lineWidth = 1.25; ctx.fillStyle = wallCol;
    ctx.fillText(s.lim ? 'END STOP' : 'x_w', X(mwL + G.wallW / 2), wallTop - 6);
    // end stops (travel limit, drawn at the exaggerated scale when it fits)
    var tr = (s.travel || 0.035) * 1e3 * ex;
    [-tr, tr].forEach(function (d) {
      var sx = X(xMW0 + d + (d > 0 ? G.wallW : 0));
      if (sx < X(xCartR0) || sx > X(xPulley - 20)) return;
      ctx.fillStyle = C.dim; ctx.fillRect(sx - 1.5, ground - 22, 3, 22);
    });
    // belt loop: idler just past the cart's right-hand side (clear of its travel), motor pulley at the far right;
    // the wall clamps to the upper run
    var beltY = ground - 9, idlerX = X(xMW0 - G.idlerBack), pX = X(xPulley), pr = 7;
    ctx.globalAlpha = 1;
    ctx.strokeStyle = C.dim; ctx.lineWidth = 2;
    ctx.setLineDash([3, 2]); ctx.lineDashOffset = -((s.beltPos || 0) * 1e3 * ex * S);
    ctx.beginPath(); ctx.moveTo(idlerX, beltY - pr); ctx.lineTo(pX, beltY - pr); ctx.stroke();
    ctx.lineDashOffset = ((s.beltPos || 0) * 1e3 * ex * S);
    ctx.beginPath(); ctx.moveTo(idlerX, beltY + pr); ctx.lineTo(pX, beltY + pr); ctx.stroke();
    ctx.setLineDash([]); ctx.lineDashOffset = 0; ctx.lineWidth = 1.25;
    if (!dimSub) { ctx.fillStyle = C.line; ctx.fillRect(X(mwL + G.wallW / 2) - 2, beltY - pr - 6, 4, 6); }
    wheel(ctx, idlerX, beltY, pr, (s.pulleyAngle || 0), C);
    // motor block and pulley (rotates by theta)
    ctx.fillStyle = C.fill; ctx.strokeStyle = C.line;
    ctx.fillRect(pX + 6, ground - 46, 46, 40); ctx.strokeRect(pX + 6.5, ground - 45.5, 46, 40);
    ctx.fillStyle = C.line; ctx.fillText(s.motorLabel || 'stepper', pX + 29, ground - 50);
    wheel(ctx, pX, beltY, pr + 2, (s.pulleyAngle || 0), C, true);
    if (s.mode === 'motor') label(ctx, 'DC motor alone: belt free, wall not driven', (idlerX + pX) / 2, wallTop - 4, C.accent);
    if (s.mode === 'sensor') label(ctx, 'sensor chain alone: cart shaken by a prescribed acceleration', X(xCart0 + 40), wallTop - 4, C.accent);
    if (s.mode === 'cart' && !s.engaged) label(ctx, 'disengaged: wall locked (x_w = 0)', X(xMW0), wallTop - 18, C.dim);
    // force arrows
    if (s.showForces && s.mode === 'cart') {
      var fy = cartTop - 12, cx = X(cartL + G.cartW / 2), scale = 18;           // px per N
      arrow(ctx, cx + 3, fy, (s.F1 || 0) * scale, C.accent, 'k₁(x_w−x) ' + (s.F1 || 0).toFixed(2) + ' N');
      arrow(ctx, cx - 3, fy - 13, (s.F2 || 0) * scale, C.theory, '−k₂x ' + (s.F2 || 0).toFixed(2) + ' N');
    }
    // scale bar
    var bar = 10, bx0 = X(X0) + 4, by0 = H - 9;
    ctx.strokeStyle = C.line; ctx.beginPath(); ctx.moveTo(bx0, by0); ctx.lineTo(bx0 + bar * S, by0);
    ctx.moveTo(bx0, by0 - 3); ctx.lineTo(bx0, by0 + 3); ctx.moveTo(bx0 + bar * S, by0 - 3); ctx.lineTo(bx0 + bar * S, by0 + 3); ctx.stroke();
    ctx.textAlign = 'left'; ctx.fillStyle = C.dim; ctx.font = '10px ' + C.mono;
    ctx.fillText(ex === 1 ? '10 mm' : '10 mm drawn (' + (10 / ex).toPrecision(2) + ' mm of motion at ×' + ex + ')', bx0 + bar * S + 6, by0 + 3);
    if (ex !== 1) { ctx.fillStyle = C.warn; ctx.font = 'bold 11px ' + C.sans; ctx.fillText('DISPLACEMENTS ×' + ex, X(X0) + 4, 14); }
  };

  function fmtGain(g) { return g >= 1000 ? (g / 1000).toFixed(0) + 'k' : g.toFixed(0); }

  function zigzag(ctx, x0, x1, y, coils, amp) {
    var lead = Math.min(8, Math.abs(x1 - x0) * 0.1), a = x0 + lead, b = x1 - lead, n = coils * 2;
    ctx.beginPath(); ctx.moveTo(x0, y + amp); ctx.lineTo(a, y + amp);
    for (var i = 1; i <= n; i++) ctx.lineTo(a + (b - a) * (i - 0.5) / n, y + amp + (i % 2 ? -amp : amp));
    ctx.lineTo(b, y + amp); ctx.lineTo(x1, y + amp); ctx.stroke();
  }
  function hatch(ctx, x, y, w, h, color, gap) {
    ctx.save(); ctx.beginPath(); ctx.rect(x, y, w, h); ctx.clip();
    ctx.strokeStyle = color; ctx.globalAlpha = 0.55; ctx.lineWidth = 1; ctx.beginPath();
    for (var d = -h; d < w; d += gap) { ctx.moveTo(x + d, y + h); ctx.lineTo(x + d + h, y); }
    ctx.stroke(); ctx.restore();
  }
  function wheel(ctx, cx, cy, r, ang, C, filled) {
    ctx.beginPath(); ctx.arc(cx, cy, r, 0, 2 * Math.PI);
    ctx.fillStyle = filled ? C.fill : C.bg; ctx.fill(); ctx.strokeStyle = C.line; ctx.stroke();
    ctx.beginPath();
    for (var k = 0; k < 3; k++) { var a = ang + k * Math.PI * 2 / 3; ctx.moveTo(cx, cy); ctx.lineTo(cx + r * Math.cos(a), cy + r * Math.sin(a)); }
    ctx.stroke();
  }
  function label(ctx, t, x, y, c) { ctx.fillStyle = c; ctx.textAlign = 'center'; ctx.fillText(t, x, y); }
  function arrow(ctx, x, y, len, color, text) {
    if (Math.abs(len) < 1) return;
    len = Math.max(-260, Math.min(260, len));
    var d = len > 0 ? 1 : -1;
    ctx.strokeStyle = color; ctx.fillStyle = color; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + len, y); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x + len, y); ctx.lineTo(x + len - d * 7, y - 4); ctx.lineTo(x + len - d * 7, y + 4); ctx.closePath(); ctx.fill();
    ctx.lineWidth = 1.25; ctx.font = '10px ' + OMTP.ui.plots.css('--mono'); ctx.textAlign = d > 0 ? 'left' : 'right';
    ctx.fillText(text, x + len + d * 6, y + 3);
  }

  OMTP.ui.Anim = Anim;
  OMTP.ui.animGeometry = G;
})();
