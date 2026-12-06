/* =============================================================================
 * ui/plot.js - small hand-written canvas plots (W-B3, W-U3, W-U4).
 *
 *   var P = new OMTP.ui.Plot(parentEl, {title, xlabel, ylabel, xlog, ylog, height, equal, onPick, extra, xfmt});
 *   P.setData([{name, x, y, kind, unit, hidden, hollow, marker, width, dash, color, bars, labels}]);
 *   P.setCursor(x)     vertical cursor (animation time)
 *   P.setMarks([x...]) vertical marks (selected frequencies)
 *
 * Series kinds (one legend convention everywhere, W-U3):
 *   sim       simulated            solid accent line
 *   meas      measured rig data    dark line (or dots with marker)
 *   theory    model / estimate     dashed line
 *   sensor    virtual sensor       second colour
 *   filtered  filtered signal      third colour
 *   aux, aux2 additional cases     further colours, distinct dashes
 * Interaction: hover crosshair with values and units; drag to zoom (box, or x only for a flat
 * drag); double-click to reset; click a legend item to hide/show; PNG and CSV buttons.
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.ui = OMTP.ui || {};

  var KIND = {
    sim: { c: '--accent', w: 2, dash: [] },
    meas: { c: '--meas', w: 1.25, dash: [] },
    theory: { c: '--theory', w: 1.5, dash: [6, 4] },
    sensor: { c: '--sensor', w: 1.5, dash: [] },
    filtered: { c: '--filtered', w: 2, dash: [] },
    aux: { c: '--aux1', w: 1.5, dash: [2, 3] },
    aux2: { c: '--aux2', w: 1.5, dash: [9, 3, 2, 3] },
    aux3: { c: '--aux3', w: 1.5, dash: [] },
    band: { c: '--band', w: 1, dash: [] }
  };
  var all = [];

  function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888'; }

  function fmt(v, digits) {
    if (v === null || v === undefined || !isFinite(v)) return '–';
    var a = Math.abs(v);
    if (a !== 0 && (a < 1e-3 || a >= 1e5)) return v.toExponential(2);
    var d = digits !== undefined ? digits : (a >= 100 ? 1 : a >= 10 ? 2 : 3);
    return v.toFixed(d);
  }

  function niceTicks(lo, hi, n) {
    var span = hi - lo;
    if (!(span > 0)) return [lo];
    var step = Math.pow(10, Math.floor(Math.log10(span / n))), err = span / n / step;
    if (err >= 7.5) step *= 10; else if (err >= 3.5) step *= 5; else if (err >= 1.5) step *= 2;
    var out = [], v = Math.ceil(lo / step) * step;
    for (; v <= hi + step * 1e-9; v += step) out.push(Math.abs(v) < step * 1e-9 ? 0 : v);
    return out;
  }
  function logTicks(lo, hi) {
    var out = [], minor = [];
    for (var e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) {
      for (var k = 1; k < 10; k++) {
        var v = k * Math.pow(10, e);
        if (v < lo * 0.999 || v > hi * 1.001) continue;
        (k === 1 ? out : minor).push(v);
      }
    }
    if (out.length < 2) { out = out.concat(minor.filter(function (v, i) { return i % 3 === 0; })); out.sort(function (a, b) { return a - b; }); }
    return { major: out, minor: minor };
  }

  function Plot(parent, opts) {
    this.o = opts || {};
    this.series = [];
    this.view = null;           // {x0, x1, y0, y1} when zoomed
    this.cursor = null; this.marks = [];
    var el = this.el = document.createElement('div');
    el.className = 'plot';
    var head = document.createElement('div'); head.className = 'plot-head';
    var title = document.createElement('div'); title.className = 'plot-title'; title.textContent = this.o.title || '';
    this.legend = document.createElement('div'); this.legend.className = 'plot-legend';
    var tools = document.createElement('div'); tools.className = 'plot-tools';
    var self = this;
    [['PNG', 'Download this plot as a PNG image', function () { self.exportPNG(); }],
     ['CSV', 'Download the plotted data as CSV', function () { self.exportCSV(); }],
     ['⟲', 'Reset zoom (or double-click the plot)', function () { self.view = null; self.draw(); }]].forEach(function (b) {
      var btn = document.createElement('button'); btn.className = 'mini'; btn.textContent = b[0]; btn.title = b[1];
      btn.addEventListener('click', b[2]); tools.appendChild(btn);
    });
    head.appendChild(title); head.appendChild(this.legend); head.appendChild(tools);
    this.note = document.createElement('div'); this.note.className = 'plot-note';
    var wrap = this.wrap = document.createElement('div'); wrap.className = 'plot-canvas';
    wrap.style.height = (this.o.height || 220) + 'px';
    this.cv = document.createElement('canvas'); this.ov = document.createElement('canvas'); this.ov.className = 'overlay';
    this.tip = document.createElement('div'); this.tip.className = 'plot-tip'; this.tip.style.display = 'none';
    wrap.appendChild(this.cv); wrap.appendChild(this.ov); wrap.appendChild(this.tip);
    el.appendChild(head); el.appendChild(wrap); el.appendChild(this.note);
    parent.appendChild(el);
    this.bind();
    all.push(this);
  }

  Plot.prototype.setTitle = function (t) { this.el.querySelector('.plot-title').textContent = t; };
  Plot.prototype.setNote = function (html) { this.note.innerHTML = html || ''; };

  Plot.prototype.setData = function (series, keepView) {
    var hidden = {};
    this.series.forEach(function (s) { if (s.hidden) hidden[s.name] = true; });
    this.series = series.filter(Boolean);
    this.series.forEach(function (s) { if (hidden[s.name] && s.hidden === undefined) s.hidden = true; });
    if (!keepView) this.view = null;
    this.buildLegend();
    this.draw();
  };

  Plot.prototype.buildLegend = function () {
    var self = this;
    this.legend.innerHTML = '';
    this.series.forEach(function (s) {
      if (s.nolegend) return;
      var st = self.style(s), item = document.createElement('span');
      item.className = 'leg' + (s.hidden ? ' off' : '');
      item.title = 'Click to ' + (s.hidden ? 'show' : 'hide');
      var sw = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      sw.setAttribute('width', '22'); sw.setAttribute('height', '10');
      if (s.marker || s.bars) {
        var c = document.createElementNS(sw.namespaceURI, s.bars ? 'rect' : 'circle');
        if (s.bars) { c.setAttribute('x', 5); c.setAttribute('y', 1); c.setAttribute('width', 12); c.setAttribute('height', 8); }
        else { c.setAttribute('cx', 11); c.setAttribute('cy', 5); c.setAttribute('r', 3.5); }
        c.setAttribute('fill', s.hollow ? 'none' : st.color); c.setAttribute('stroke', st.color); sw.appendChild(c);
      } else {
        var l = document.createElementNS(sw.namespaceURI, 'line');
        l.setAttribute('x1', 1); l.setAttribute('x2', 21); l.setAttribute('y1', 5); l.setAttribute('y2', 5);
        l.setAttribute('stroke', st.color); l.setAttribute('stroke-width', st.w);
        if (st.dash.length) l.setAttribute('stroke-dasharray', st.dash.join(' '));
        sw.appendChild(l);
      }
      item.appendChild(sw);
      item.appendChild(document.createTextNode(s.name));
      item.addEventListener('click', function () { s.hidden = !s.hidden; self.buildLegend(); self.draw(); });
      self.legend.appendChild(item);
    });
  };

  Plot.prototype.style = function (s) {
    var k = KIND[s.kind || 'sim'] || KIND.sim;
    return { color: s.color || css(k.c), w: s.width || k.w, dash: s.dash || k.dash };
  };

  Plot.prototype.extent = function () {
    var o = this.o, x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    this.series.forEach(function (s) {
      if (s.hidden || s.noscale) return;
      for (var i = 0; i < s.x.length; i++) {
        var x = s.x[i], y = s.y[i];
        if (!isFinite(x) || !isFinite(y)) continue;
        if (o.xlog && !(x > 0)) continue;
        if (o.ylog && !(y > 0)) continue;
        if (x < x0) x0 = x; if (x > x1) x1 = x;
        if (y < y0) y0 = y; if (y > y1) y1 = y;
      }
    });
    if (o.xrange) { x0 = o.xrange[0]; x1 = o.xrange[1]; }
    if (!isFinite(x0)) { x0 = 0; x1 = 1; y0 = 0; y1 = 1; }
    if (o.yrange) { y0 = o.yrange[0]; y1 = o.yrange[1]; }
    if (o.yzero) { y0 = Math.min(y0, 0); y1 = Math.max(y1, 0); }
    if (y1 - y0 < (o.yminSpan || 1e-12)) { var m = 0.5 * (y0 + y1), hs = 0.5 * (o.yminSpan || Math.max(Math.abs(m) * 0.1, 1e-9)); y0 = m - hs; y1 = m + hs; }
    if (!o.ylog && !o.yrange) { var pad = 0.06 * (y1 - y0); y0 -= pad; y1 += pad; }
    if (o.ylog) { y0 /= 1.3; y1 *= 1.3; }
    if (x1 === x0) { x0 -= 0.5; x1 += 0.5; }
    return { x0: x0, x1: x1, y0: y0, y1: y1 };
  };

  /* y range of the visible series inside an x window (for x-only zoom) */
  Plot.prototype.yIn = function (x0, x1) {
    var y0 = Infinity, y1 = -Infinity, o = this.o;
    this.series.forEach(function (s) {
      if (s.hidden || s.noscale) return;
      for (var i = 0; i < s.x.length; i++) {
        if (s.x[i] < x0 || s.x[i] > x1 || !isFinite(s.y[i]) || (o.ylog && !(s.y[i] > 0))) continue;
        if (s.y[i] < y0) y0 = s.y[i]; if (s.y[i] > y1) y1 = s.y[i];
      }
    });
    if (!isFinite(y0)) return null;
    if (o.ylog) return [y0 / 1.3, y1 * 1.3];
    var pad = 0.06 * ((y1 - y0) || Math.abs(y0) || 1);
    return [y0 - pad, y1 + pad];
  };

  Plot.prototype.geom = function (W, H) {
    var o = this.o, e = this.view || this.extent();
    var L = 62, R = 14, T = 10, B = o.xlabel ? 38 : 22;
    var pw = W - L - R, ph = H - T - B;
    if (o.equal) {        // equal scales (s-plane)
      var sx = pw / (e.x1 - e.x0), sy = ph / (e.y1 - e.y0), s = Math.min(sx, sy);
      var cx = 0.5 * (e.x0 + e.x1), cy = 0.5 * (e.y0 + e.y1);
      e = { x0: cx - pw / s / 2, x1: cx + pw / s / 2, y0: cy - ph / s / 2, y1: cy + ph / s / 2 };
    }
    var fx = o.xlog ? function (v) { return L + pw * (Math.log10(v) - Math.log10(e.x0)) / (Math.log10(e.x1) - Math.log10(e.x0)); }
                    : function (v) { return L + pw * (v - e.x0) / (e.x1 - e.x0); };
    var fy = o.ylog ? function (v) { return T + ph * (1 - (Math.log10(v) - Math.log10(e.y0)) / (Math.log10(e.y1) - Math.log10(e.y0))); }
                    : function (v) { return T + ph * (1 - (v - e.y0) / (e.y1 - e.y0)); };
    var ix = o.xlog ? function (px) { return Math.pow(10, Math.log10(e.x0) + (px - L) / pw * (Math.log10(e.x1) - Math.log10(e.x0))); }
                    : function (px) { return e.x0 + (px - L) / pw * (e.x1 - e.x0); };
    var iy = o.ylog ? function (py) { return Math.pow(10, Math.log10(e.y0) + (1 - (py - T) / ph) * (Math.log10(e.y1) - Math.log10(e.y0))); }
                    : function (py) { return e.y0 + (1 - (py - T) / ph) * (e.y1 - e.y0); };
    return { e: e, L: L, R: R, T: T, B: B, pw: pw, ph: ph, W: W, H: H, fx: fx, fy: fy, ix: ix, iy: iy };
  };

  Plot.prototype.size = function () {
    var r = this.wrap.getBoundingClientRect();
    return { w: Math.max(50, Math.floor(r.width)), h: Math.max(50, Math.floor(r.height)) };
  };

  Plot.prototype.draw = function () {
    if (!this.el.isConnected) return;
    var sz = this.size(), dpr = window.devicePixelRatio || 1;
    if (this.el.offsetParent === null) { this.dirty = true; return; }   // hidden tab: draw when shown
    this.dirty = false;
    [this.cv, this.ov].forEach(function (c) {
      c.width = Math.round(sz.w * dpr); c.height = Math.round(sz.h * dpr);
      c.style.width = sz.w + 'px'; c.style.height = sz.h + 'px';
    });
    var ctx = this.cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.g = this.render(ctx, sz.w, sz.h, false);
    this.drawOverlay();
  };

  Plot.prototype.render = function (ctx, W, H, forExport) {
    var o = this.o, g = this.geom(W, H), e = g.e, self = this;
    var bg = css('--plot-bg'), grid = css('--plot-grid'), axis = css('--plot-axis'), text = css('--text-dim');
    ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
    ctx.font = '11px ' + css('--mono');
    ctx.lineWidth = 1;
    // grid + ticks
    var xt = o.xticks ? { major: o.xticks, minor: [] } : o.xlog ? logTicks(e.x0, e.x1) : { major: niceTicks(e.x0, e.x1, Math.max(3, Math.floor(g.pw / 90))), minor: [] };
    var yt = o.ylog ? logTicks(e.y0, e.y1) : { major: niceTicks(e.y0, e.y1, Math.max(3, Math.floor(g.ph / 45))), minor: [] };
    ctx.strokeStyle = grid; ctx.beginPath();
    xt.major.concat(xt.minor).forEach(function (v) { var X = Math.round(g.fx(v)) + 0.5; ctx.moveTo(X, g.T); ctx.lineTo(X, g.T + g.ph); });
    yt.major.concat(yt.minor).forEach(function (v) { var Y = Math.round(g.fy(v)) + 0.5; ctx.moveTo(g.L, Y); ctx.lineTo(g.L + g.pw, Y); });
    ctx.stroke();
    ctx.fillStyle = text; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
    xt.major.forEach(function (v) { ctx.fillText(o.xfmt ? o.xfmt(v) : fmt(v), g.fx(v), g.T + g.ph + 4); });
    ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
    yt.major.forEach(function (v) { ctx.fillText(o.yfmt ? o.yfmt(v) : fmt(v), g.L - 5, g.fy(v)); });
    // zero line
    if (!o.ylog && e.y0 < 0 && e.y1 > 0) { ctx.strokeStyle = axis; ctx.globalAlpha = 0.5; ctx.beginPath(); ctx.moveTo(g.L, Math.round(g.fy(0)) + 0.5); ctx.lineTo(g.L + g.pw, Math.round(g.fy(0)) + 0.5); ctx.stroke(); ctx.globalAlpha = 1; }
    if (o.equal && e.x0 < 0 && e.x1 > 0) { ctx.strokeStyle = axis; ctx.globalAlpha = 0.5; ctx.beginPath(); ctx.moveTo(Math.round(g.fx(0)) + 0.5, g.T); ctx.lineTo(Math.round(g.fx(0)) + 0.5, g.T + g.ph); ctx.stroke(); ctx.globalAlpha = 1; }
    // labels
    ctx.fillStyle = text; ctx.textAlign = 'center'; ctx.textBaseline = 'bottom';
    if (o.xlabel) ctx.fillText(o.xlabel, g.L + g.pw / 2, H - 2);
    if (o.ylabel) { ctx.save(); ctx.translate(12, g.T + g.ph / 2); ctx.rotate(-Math.PI / 2); ctx.textBaseline = 'middle'; ctx.fillText(o.ylabel, 0, 0); ctx.restore(); }
    // series
    ctx.save(); ctx.beginPath(); ctx.rect(g.L, g.T, g.pw, g.ph); ctx.clip();
    if (o.extraBelow) o.extraBelow(ctx, g);
    this.series.forEach(function (s) { if (!s.hidden) self.drawSeries(ctx, g, s); });
    if (o.extra) o.extra(ctx, g);
    ctx.restore();
    ctx.strokeStyle = axis; ctx.strokeRect(g.L + 0.5, g.T + 0.5, g.pw, g.ph);
    if (forExport) {
      ctx.textAlign = 'left'; ctx.textBaseline = 'top'; ctx.font = '12px ' + css('--sans');
      var lx = g.L + 6, ly = g.T + 4;
      ctx.fillStyle = css('--text'); ctx.fillText(o.title || '', lx, ly); ly += 16;
      this.series.forEach(function (s) {
        if (s.hidden || s.nolegend) return;
        var st = self.style(s);
        ctx.strokeStyle = st.color; ctx.lineWidth = st.w; ctx.setLineDash(st.dash);
        ctx.beginPath(); ctx.moveTo(lx, ly + 6); ctx.lineTo(lx + 20, ly + 6); ctx.stroke(); ctx.setLineDash([]);
        ctx.fillStyle = css('--text'); ctx.fillText(s.name, lx + 26, ly); ly += 15;
      });
    }
    return g;
  };

  Plot.prototype.drawSeries = function (ctx, g, s) {
    var st = this.style(s), o = this.o, n = s.x.length, i;
    ctx.strokeStyle = st.color; ctx.fillStyle = st.color; ctx.lineWidth = st.w; ctx.setLineDash(st.dash);
    if (s.bars) {
      var unit = n > 1 ? Math.abs(g.fx(s.x[1]) - g.fx(s.x[0])) : g.pw / 4, bw = Math.max(4, 0.32 * unit), off = (s.barOffset || 0) * bw, base = g.fy(o.ylog ? g.e.y0 : Math.min(g.e.y1, Math.max(g.e.y0, 0)));
      ctx.setLineDash([]);
      for (i = 0; i < n; i++) {
        if (!isFinite(s.y[i])) continue;
        var X = g.fx(s.x[i]) - bw / 2 + off, Y = g.fy(s.y[i]);
        ctx.globalAlpha = s.hollow ? 1 : 0.85;
        if (s.hollow) ctx.strokeRect(X, Math.min(Y, base), bw, Math.abs(base - Y)); else ctx.fillRect(X, Math.min(Y, base), bw, Math.abs(base - Y));
      }
      ctx.globalAlpha = 1; return;
    }
    if (s.marker) {
      ctx.setLineDash([]);
      for (i = 0; i < n; i++) {
        if (!isFinite(s.x[i]) || !isFinite(s.y[i])) continue;
        if ((o.xlog && s.x[i] <= 0) || (o.ylog && s.y[i] <= 0)) continue;
        var px = g.fx(s.x[i]), py = g.fy(s.y[i]), r = s.size || 3.5, hollow = s.hollowAt ? s.hollowAt[i] : s.hollow;
        ctx.beginPath();
        if (s.marker === 'x') { ctx.moveTo(px - r, py - r); ctx.lineTo(px + r, py + r); ctx.moveTo(px + r, py - r); ctx.lineTo(px - r, py + r); ctx.lineWidth = 2; ctx.stroke(); ctx.lineWidth = st.w; continue; }
        if (s.marker === 'o-ring') { ctx.arc(px, py, r, 0, 2 * Math.PI); ctx.lineWidth = 2; ctx.stroke(); ctx.lineWidth = st.w; continue; }
        if (s.marker === 'dot') { ctx.fillRect(px - 1, py - 1, 2, 2); continue; }
        ctx.arc(px, py, r, 0, 2 * Math.PI);
        if (hollow) { ctx.fillStyle = css('--plot-bg'); ctx.fill(); ctx.stroke(); ctx.fillStyle = st.color; } else ctx.fill();
      }
      return;
    }
    // line with min/max decimation per pixel column for long monotonic series
    var x0 = g.e.x0, x1 = g.e.x1, step = 1;
    var lo = 0, hi = n - 1;
    if (!o.xlog && n > 2 && s.x[n - 1] > s.x[0]) {       // visible window by binary search
      lo = Math.max(0, bsearch(s.x, x0) - 1); hi = Math.min(n - 1, bsearch(s.x, x1) + 1);
    }
    var cnt = hi - lo + 1;
    ctx.beginPath();
    var started = false;
    if (cnt > 6 * g.pw && !o.xlog) {
      // per pixel column: first, min and max (in the order they occur), last
      var col = -1, mn = 0, mx = 0, imn = 0, imx = 0, fst = 0, lst = 0, cx = 0;
      var flush = function () {
        var pts = [[-1, fst], [imn, mn], [imx, mx], [1e15, lst]].sort(function (a, b) { return a[0] - b[0]; });
        for (var q = 0; q < 4; q++) { var Y = g.fy(pts[q][1]); if (!started) { ctx.moveTo(cx, Y); started = true; } else ctx.lineTo(cx, Y); }
      };
      for (i = lo; i <= hi; i++) {
        var y = s.y[i];
        if (!isFinite(y)) continue;
        var c = Math.floor(g.fx(s.x[i]));
        if (c !== col) {
          if (col >= 0) flush();
          col = c; cx = c + 0.5; mn = mx = fst = lst = y; imn = imx = i;
        } else { if (y < mn) { mn = y; imn = i; } if (y > mx) { mx = y; imx = i; } lst = y; }
      }
      if (col >= 0) flush();
    } else {
      for (i = lo; i <= hi; i += step) {
        var xv = s.x[i], yv = s.y[i];
        if (!isFinite(xv) || !isFinite(yv) || (o.xlog && xv <= 0) || (o.ylog && yv <= 0)) { started = false; continue; }
        var X2 = g.fx(xv), Y2 = g.fy(yv);
        if (!started) { ctx.moveTo(X2, Y2); started = true; } else ctx.lineTo(X2, Y2);
      }
    }
    ctx.stroke(); ctx.setLineDash([]);
  };

  function bsearch(a, v) {
    var lo = 0, hi = a.length - 1;
    if (v <= a[0]) return 0; if (v >= a[hi]) return hi;
    while (hi - lo > 1) { var m = (lo + hi) >> 1; if (a[m] <= v) lo = m; else hi = m; }
    return lo;
  }

  Plot.prototype.drawOverlay = function () {
    var g = this.g; if (!g) return;
    var ctx = this.ov.getContext('2d'), dpr = window.devicePixelRatio || 1;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, g.W, g.H);
    var self = this;
    ctx.save(); ctx.beginPath(); ctx.rect(g.L, g.T, g.pw, g.ph); ctx.clip();
    this.marks.forEach(function (m) {
      var X = g.fx(m.x !== undefined ? m.x : m);
      ctx.strokeStyle = css('--accent'); ctx.setLineDash([3, 3]); ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(X, g.T); ctx.lineTo(X, g.T + g.ph); ctx.stroke(); ctx.setLineDash([]);
      if (m.label) { ctx.fillStyle = css('--accent'); ctx.font = '10px ' + css('--mono'); ctx.textAlign = 'left'; ctx.fillText(m.label, X + 3, g.T + 10); }
    });
    if (this.cursor !== null && isFinite(this.cursor)) {
      var X = Math.round(g.fx(this.cursor)) + 0.5;
      ctx.strokeStyle = css('--cursor'); ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(X, g.T); ctx.lineTo(X, g.T + g.ph); ctx.stroke();
    }
    if (this.hover) {
      ctx.strokeStyle = css('--text-dim'); ctx.lineWidth = 1; ctx.setLineDash([2, 2]);
      ctx.beginPath(); ctx.moveTo(this.hover.px + 0.5, g.T); ctx.lineTo(this.hover.px + 0.5, g.T + g.ph);
      ctx.moveTo(g.L, this.hover.py + 0.5); ctx.lineTo(g.L + g.pw, this.hover.py + 0.5); ctx.stroke(); ctx.setLineDash([]);
      (this.hover.pts || []).forEach(function (p) { ctx.fillStyle = p.color; ctx.beginPath(); ctx.arc(p.px, p.py, 3, 0, 2 * Math.PI); ctx.fill(); });
    }
    if (this.drag) {
      ctx.fillStyle = css('--accent'); ctx.globalAlpha = 0.12;
      var d = this.drag, flat = Math.abs(d.y1 - d.y0) < 8;
      if (flat) ctx.fillRect(Math.min(d.x0, d.x1), g.T, Math.abs(d.x1 - d.x0), g.ph);
      else ctx.fillRect(Math.min(d.x0, d.x1), Math.min(d.y0, d.y1), Math.abs(d.x1 - d.x0), Math.abs(d.y1 - d.y0));
      ctx.globalAlpha = 1;
    }
    ctx.restore();
    void self;
  };

  Plot.prototype.setCursor = function (x) { this.cursor = x; if (this.g && this.el.offsetParent !== null) this.drawOverlay(); };
  Plot.prototype.setMarks = function (m) { this.marks = m || []; this.drawOverlay(); };

  Plot.prototype.bind = function () {
    var self = this, ov = this.ov;
    function pos(ev) { var r = ov.getBoundingClientRect(); return { x: ev.clientX - r.left, y: ev.clientY - r.top }; }
    ov.addEventListener('mousemove', function (ev) {
      var p = pos(ev), g = self.g; if (!g) return;
      if (self.drag) { self.drag.x1 = p.x; self.drag.y1 = p.y; self.drawOverlay(); return; }
      if (p.x < g.L || p.x > g.L + g.pw || p.y < g.T || p.y > g.T + g.ph) { self.hover = null; self.tip.style.display = 'none'; self.drawOverlay(); return; }
      self.showTip(p);
    });
    ov.addEventListener('mouseleave', function () { self.hover = null; self.tip.style.display = 'none'; self.drag = null; self.drawOverlay(); });
    ov.addEventListener('mousedown', function (ev) { if (ev.button !== 0) return; var p = pos(ev); self.drag = { x0: p.x, y0: p.y, x1: p.x, y1: p.y }; });
    ov.addEventListener('mouseup', function (ev) {
      var d = self.drag, g = self.g; self.drag = null;
      if (!d || !g) return;
      if (Math.abs(d.x1 - d.x0) < 5 && Math.abs(d.y1 - d.y0) < 5) {        // a click
        if (self.o.onPick) self.o.onPick(g.ix(d.x0), g.iy(d.y0), ev);
        self.drawOverlay(); return;
      }
      var xa = g.ix(Math.min(d.x0, d.x1)), xb = g.ix(Math.max(d.x0, d.x1));
      if (Math.abs(d.y1 - d.y0) < 8) {
        var yr = self.yIn(xa, xb) || [g.e.y0, g.e.y1];
        self.view = { x0: xa, x1: xb, y0: yr[0], y1: yr[1] };
      } else self.view = { x0: xa, x1: xb, y0: g.iy(Math.max(d.y0, d.y1)), y1: g.iy(Math.min(d.y0, d.y1)) };
      self.draw();
    });
    ov.addEventListener('dblclick', function () { self.view = null; self.draw(); });
  };

  Plot.prototype.showTip = function (p) {
    var g = this.g, xv = g.ix(p.x), self = this, rows = [], pts = [], o = this.o;
    var best = null;
    this.series.forEach(function (s) {
      if (s.hidden || !s.x.length) return;
      var st = self.style(s), i, unit = s.unit || o.yunit || '';
      if (s.marker || s.bars || !(s.x[s.x.length - 1] > s.x[0])) {   // nearest point on screen
        var bd = 1e9, bi = -1;
        for (i = 0; i < s.x.length; i++) {
          if (!isFinite(s.x[i]) || !isFinite(s.y[i])) continue;
          var dx = g.fx(s.x[i]) - p.x, dy = g.fy(s.y[i]) - p.y, d = dx * dx + dy * dy;
          if (d < bd) { bd = d; bi = i; }
        }
        if (bi >= 0 && bd < 400) {
          var lab = s.labels ? s.labels[bi] + ': ' : '';
          rows.push('<span style="color:' + st.color + '">■</span> ' + esc(s.name) + ' ' + lab + fmt(s.y[bi]) + ' ' + unit + (s.x !== undefined && s.marker ? ' @ ' + fmt(s.x[bi]) + ' ' + (o.xunit || '') : ''));
          pts.push({ px: g.fx(s.x[bi]), py: g.fy(s.y[bi]), color: st.color });
          if (s.info) best = s.info(bi);
        }
        return;
      }
      i = bsearch(s.x, xv);
      if (i < s.x.length - 1 && Math.abs(s.x[i + 1] - xv) < Math.abs(s.x[i] - xv)) i++;
      if (!isFinite(s.y[i])) return;
      rows.push('<span style="color:' + st.color + '">■</span> ' + esc(s.name) + ' ' + fmt(s.y[i]) + ' ' + unit);
      pts.push({ px: g.fx(s.x[i]), py: g.fy(s.y[i]), color: st.color });
    });
    var head = (o.xname || 'x') + ' = ' + fmt(xv) + ' ' + (o.xunit || '') + (o.equal ? ', ' + (o.yname || 'y') + ' = ' + fmt(g.iy(p.y)) + ' ' + (o.yunit || '') : '');
    this.tip.innerHTML = '<b>' + head + '</b>' + (best ? '<br>' + best : '') + (rows.length ? '<br>' + rows.join('<br>') : '');
    this.tip.style.display = 'block';
    var tw = this.tip.offsetWidth, left = p.x + 14;
    if (left + tw > g.W - 4) left = p.x - tw - 14;
    this.tip.style.left = Math.max(2, left) + 'px'; this.tip.style.top = Math.max(2, p.y - 10) + 'px';
    this.hover = { px: p.x, py: p.y, pts: pts };
    this.drawOverlay();
  };

  function esc(s) { return String(s).replace(/[&<>]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]; }); }

  function fileName(t) { return 'OMTP_' + (t || 'plot').replace(/[^A-Za-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 60); }

  Plot.prototype.toCanvas = function (scale) {
    var sz = this.size(), c = document.createElement('canvas');
    scale = scale || 2;
    c.width = sz.w * scale; c.height = sz.h * scale;
    var ctx = c.getContext('2d'); ctx.setTransform(scale, 0, 0, scale, 0, 0);
    this.render(ctx, sz.w, sz.h, true);
    return c;
  };
  Plot.prototype.exportPNG = function () {
    var c = this.toCanvas(2), name = fileName(this.o.title) + '.png';
    if (c.toBlob) c.toBlob(function (b) { download(b, name); }); else download(dataURLtoBlob(c.toDataURL('image/png')), name);
  };
  Plot.prototype.csv = function () {
    var o = this.o, ser = this.series.filter(function (s) { return !s.hidden; });
    if (!ser.length) return '';
    var shared = ser.every(function (s) { return s.x === ser[0].x || (s.x.length === ser[0].x.length && s.x[0] === ser[0].x[0] && s.x[s.x.length - 1] === ser[0].x[ser[0].x.length - 1]); });
    var xh = (o.xname || 'x') + (o.xunit ? ' [' + o.xunit + ']' : '');
    var lines = ['# ' + (o.title || 'OMTP plot') + ' - exported from OMTP_Digital_Twin.html'];
    function yh(s) { return '"' + s.name.replace(/"/g, "'") + (s.unit || o.yunit ? ' [' + (s.unit || o.yunit) + ']' : '') + '"'; }
    if (shared) {
      lines.push([xh].concat(ser.map(yh)).join(','));
      for (var i = 0; i < ser[0].x.length; i++) lines.push([ser[0].x[i]].concat(ser.map(function (s) { return s.y[i]; })).join(','));
    } else {
      lines.push(ser.map(function (s) { return xh + ',' + yh(s); }).join(','));
      var n = Math.max.apply(null, ser.map(function (s) { return s.x.length; }));
      for (var j = 0; j < n; j++) lines.push(ser.map(function (s) { return j < s.x.length ? s.x[j] + ',' + s.y[j] : ','; }).join(','));
    }
    return lines.join('\n') + '\n';
  };
  Plot.prototype.exportCSV = function () { download(new Blob([this.csv()], { type: 'text/csv' }), fileName(this.o.title) + '.csv'); };

  function dataURLtoBlob(u) { var b = atob(u.split(',')[1]), a = new Uint8Array(b.length); for (var i = 0; i < b.length; i++) a[i] = b.charCodeAt(i); return new Blob([a], { type: 'image/png' }); }
  function download(blob, name) {
    var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  }

  function redrawAll() { all.forEach(function (p) { if (p.el.isConnected) p.draw(); }); }
  function redrawDirty() { all.forEach(function (p) { if (p.dirty && p.el.isConnected && p.el.offsetParent !== null) p.draw(); }); }
  var rt = null;
  window.addEventListener('resize', function () { clearTimeout(rt); rt = setTimeout(redrawAll, 80); });

  OMTP.ui.Plot = Plot;
  OMTP.ui.plots = { all: all, redrawAll: redrawAll, redrawDirty: redrawDirty, fmt: fmt, download: download, css: css, fileName: fileName, esc: esc };
})();
