/* =============================================================================
 * ui/widgets.js - DOM helpers: parameter rows (slider + number + unit + source badge
 * + reset, W-U5), selects, switches, segmented buttons, tables, inline notes (W-U9).
 * ============================================================================= */
(function () {
  'use strict';
  var OMTP = (window.OMTP = window.OMTP || {});
  OMTP.ui = OMTP.ui || {};

  function el(tag, attrs, kids) {
    var e = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v === undefined || v === null || v === false) return;
      if (k === 'class') e.className = v;
      else if (k === 'text') e.textContent = v;
      else if (k === 'html') e.innerHTML = v;
      else if (k.slice(0, 2) === 'on') e.addEventListener(k.slice(2), v);
      else if (k === 'style') e.style.cssText = v;
      else e.setAttribute(k, v === true ? '' : v);
    });
    (kids || []).forEach(function (c) { if (c === null || c === undefined) return; e.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return e;
  }

  var BADGE = { measured: 'measured', identified: 'identified', assumed: 'assumed', bench: 'estimate', preset: 'preset',
                default: 'default', illustrative: 'illustrative', manual: 'edited', emulator: 'emulator', simulated: 'simulated' };
  function badge(src) {
    var s = src || 'preset';
    return el('span', { class: 'badge b-' + s, title: 'source: ' + s + (s === 'bench' ? ' (estimate from parts, not yet measured)' : ''), text: BADGE[s] || s });
  }

  /* Parameter row. o: {label, unit, min, max, step, log, get(), set(v), source(), reset(), tip, digits, scale}
   * scale: displayed value = SI value * scale (e.g. 1e3 for mH). */
  function numRow(parent, o) {
    var scale = o.scale || 1, row = el('div', { class: 'prow', title: o.tip || '' });
    var lab = el('label', { class: 'plabel', html: o.label });
    var b = el('span', { class: 'bslot' });
    var slider = el('input', { type: 'range', min: 0, max: 1000, step: 1, 'aria-label': o.label.replace(/<[^>]+>/g, '') });
    var num = el('input', { type: 'number', class: 'num', step: 'any', 'aria-label': o.label.replace(/<[^>]+>/g, '') + ' value' });
    var unit = el('span', { class: 'unit', html: o.unit || '' });
    var rst = el('button', { class: 'mini ghost', title: 'Reset to the preset value', text: '↺' });
    function toPos(v) {
      if (o.log) return 1000 * (Math.log(v / o.min) / Math.log(o.max / o.min));
      return 1000 * (v - o.min) / (o.max - o.min);
    }
    function fromPos(p) {
      if (o.log) return o.min * Math.pow(o.max / o.min, p / 1000);
      var v = o.min + (o.max - o.min) * p / 1000;
      return o.step ? Math.round(v / o.step) * o.step : v;
    }
    function fmt(v) {
      if (!isFinite(v)) return '';
      var d = o.digits !== undefined ? o.digits : (Math.abs(v) >= 100 ? 1 : Math.abs(v) >= 1 ? 3 : 4);
      if (Math.abs(v) > 0 && (Math.abs(v) < 1e-3)) return v.toExponential(3);
      return (+v.toFixed(d)).toString();
    }
    function show() {
      var v = o.get() * scale;
      slider.value = Math.max(0, Math.min(1000, toPos(v)));
      if (document.activeElement !== num) num.value = fmt(v);
      if (o.source) { b.innerHTML = ''; b.appendChild(badge(o.source())); }
    }
    slider.addEventListener('input', function () { o.set(fromPos(+slider.value) / scale); num.value = fmt(o.get() * scale); if (o.source) { b.innerHTML = ''; b.appendChild(badge(o.source())); } });
    num.addEventListener('change', function () {
      var v = parseFloat(num.value);
      if (!isFinite(v)) { show(); return; }
      if (o.hardMin !== undefined) v = Math.max(o.hardMin, v);
      if (o.hardMax !== undefined) v = Math.min(o.hardMax, v);
      o.set(v / scale); show();
    });
    rst.addEventListener('click', function () { if (o.reset) { o.reset(); show(); } });
    if (!o.reset) rst.style.visibility = 'hidden';
    var top = el('div', { class: 'ptop' }, [lab, b]);
    var bot = el('div', { class: 'pbot' }, [slider, num, unit, rst]);
    row.appendChild(top); row.appendChild(bot);
    parent.appendChild(row);
    row._show = show;
    row._disable = function (reason) {
      var off = !!reason;
      [slider, num, rst].forEach(function (c) { c.disabled = off; });
      row.classList.toggle('disabled', off);
      row.title = off ? reason : (o.tip || '');
    };
    show();
    return row;
  }

  /* Select row. o: {label, options [[value, text, disabledReason?]], get(), set(v), tip} */
  function selectRow(parent, o) {
    var row = el('div', { class: 'srow', title: o.tip || '' });
    var sel = el('select', { 'aria-label': o.label.replace(/<[^>]+>/g, '') });
    function fill() {
      sel.innerHTML = '';
      (typeof o.options === 'function' ? o.options() : o.options).forEach(function (op) {
        var opt = el('option', { value: op[0], text: op[1] });
        if (op[2]) { opt.disabled = true; opt.title = op[2]; opt.textContent = op[1] + ' (unavailable)'; }
        sel.appendChild(opt);
      });
    }
    fill();
    sel.addEventListener('change', function () { o.set(sel.value); });
    row.appendChild(el('label', { html: o.label })); row.appendChild(sel);
    parent.appendChild(row);
    row._show = function () { if (typeof o.options === 'function') fill(); sel.value = o.get(); };
    row._disable = function (reason) { sel.disabled = !!reason; row.classList.toggle('disabled', !!reason); row.title = reason || o.tip || ''; };
    row._show();
    return row;
  }

  /* Switch row. o: {label, get(), set(bool), tip} */
  function toggleRow(parent, o) {
    var id = 'tg' + Math.random().toString(36).slice(2, 8);
    var row = el('div', { class: 'trow', title: o.tip || '' });
    var inp = el('input', { type: 'checkbox', id: id, role: 'switch' });
    inp.addEventListener('change', function () { o.set(inp.checked); });
    row.appendChild(inp); row.appendChild(el('label', { for: id, html: o.label }));
    parent.appendChild(row);
    row._show = function () { inp.checked = !!o.get(); };
    row._disable = function (reason) { inp.disabled = !!reason; row.classList.toggle('disabled', !!reason); row.title = reason || o.tip || ''; };
    row._show();
    return row;
  }

  /* Segmented buttons. o: {label, options [[value, text, tip]], get(), set(v)} */
  function segRow(parent, o) {
    var row = el('div', { class: 'segrow' });
    if (o.label) row.appendChild(el('label', { html: o.label }));
    var seg = el('div', { class: 'seg', role: 'group' }), btns = {};
    o.options.forEach(function (op) {
      var b = el('button', { text: op[1], title: op[2] || '', 'data-v': op[0] });
      b.addEventListener('click', function () { if (!b.disabled) { o.set(op[0]); row._show(); } });
      btns[op[0]] = b; seg.appendChild(b);
    });
    row.appendChild(seg); parent.appendChild(row);
    row._show = function () { var v = o.get(); Object.keys(btns).forEach(function (k) { btns[k].classList.toggle('on', String(v) === k); }); };
    row._disable = function (reason, which) {
      Object.keys(btns).forEach(function (k) {
        var off = which ? (which.indexOf(k) >= 0 && !!reason) : !!reason;
        btns[k].disabled = off; btns[k].title = off ? reason : (o.options.filter(function (q) { return q[0] === k; })[0][2] || '');
      });
    };
    row._show();
    return row;
  }

  /* Table from rows (arrays of cells; a cell may be a string (HTML), a number, or {html, cls}). */
  function table(head, rows, cls) {
    var t = el('table', { class: 'tbl ' + (cls || '') }), thead = el('thead'), tr = el('tr');
    head.forEach(function (h) { tr.appendChild(el('th', { html: h })); });
    thead.appendChild(tr); t.appendChild(thead);
    var tb = el('tbody');
    rows.forEach(function (r) {
      var row = el('tr');
      if (r._cls) row.className = r._cls;
      r.forEach(function (c) {
        var td = el('td');
        if (c && typeof c === 'object') { td.innerHTML = c.html; if (c.cls) td.className = c.cls; if (c.title) td.title = c.title; }
        else td.innerHTML = c === undefined || c === null ? '–' : String(c);
        row.appendChild(td);
      });
      if (r._onclick) { row.addEventListener('click', r._onclick); row.style.cursor = 'pointer'; }
      tb.appendChild(row);
    });
    t.appendChild(tb);
    return t;
  }

  function note(kind, html) { return el('div', { class: 'note n-' + (kind || 'info'), html: html }); }
  var NI = 'not reliably identifiable';
  function niCell(reason) { return { html: '<span class="ni">' + NI + '</span>', title: reason || '', cls: 'nicell' }; }

  function num(v, d, unit) {
    if (v === null || v === undefined || !isFinite(v)) return '–';
    var s = Math.abs(v) > 0 && (Math.abs(v) < 1e-3 || Math.abs(v) >= 1e6) ? v.toExponential(2) : v.toFixed(d === undefined ? 3 : d);
    return s + (unit ? '&nbsp;' + unit : '');
  }

  OMTP.ui.w = { el: el, badge: badge, numRow: numRow, selectRow: selectRow, toggleRow: toggleRow, segRow: segRow,
                table: table, note: note, NI: NI, niCell: niCell, num: num };
})();
