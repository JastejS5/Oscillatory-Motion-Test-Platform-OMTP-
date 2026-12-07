// Shared helpers for the OMTP final report (docx-js). Formatting follows the team's Lab 1-3 reports.
const fs = require('fs');
const d = require('docx');
const { Paragraph, TextRun, ImageRun, Table, TableRow, TableCell, WidthType, ShadingType, AlignmentType,
  HeadingLevel, BorderStyle, PageBreak, TabStopType, Math: OMath, MathRun, MathFraction, MathRadical,
  MathSubScript, MathSuperScript, VerticalAlign } = d;

const R = JSON.parse(fs.readFileSync(__dirname + '/results.json'));
const W = 9360; // text width (DXA) for Letter with 1 in margins

const fx = (v, n) => { const s = Number(v).toFixed(n); return s.startsWith('-') ? '−' + s.slice(1) : s; };
const pm = (v, s, n) => `${fx(v, n)} ± ${fx(s, n)}`;

// ---------- numbering registries (figures, tables, equations are numbered in order of declaration) ----------
const FIG_ORDER = [], TAB_ORDER = [], EQ_ORDER = [];
const reg = (arr, key) => { if (!arr.includes(key)) arr.push(key); return arr.indexOf(key) + 1; };
// declare order up front so cross references work before the object appears
function declare(figs, tabs, eqs) { figs.forEach(k => reg(FIG_ORDER, k)); tabs.forEach(k => reg(TAB_ORDER, k)); (eqs || []).forEach(k => reg(EQ_ORDER, k)); }
const F = k => { if (!FIG_ORDER.includes(k)) throw new Error('undeclared figure ' + k); return 'Figure ' + (FIG_ORDER.indexOf(k) + 1); };
const T = k => { if (!TAB_ORDER.includes(k)) throw new Error('undeclared table ' + k); return 'Table ' + (TAB_ORDER.indexOf(k) + 1); };
const E = k => { if (!EQ_ORDER.includes(k)) throw new Error('undeclared eq ' + k); return '(' + (EQ_ORDER.indexOf(k) + 1) + ')'; };

// ---------- inline markup: **bold**, *italic*, _{sub}, ^{sup} ----------
function runs(str, base = {}) {
  const out = []; let i = 0, buf = ''; const st = { bold: !!base.bold, italics: !!base.italics };
  const mk = (text, extra = {}) => new TextRun({ text, bold: st.bold, italics: st.italics, size: base.size, color: base.color, font: base.font, ...extra });
  const flush = () => { if (buf) { out.push(mk(buf)); buf = ''; } };
  while (i < str.length) {
    if (str.startsWith('**', i)) { flush(); st.bold = !st.bold; i += 2; continue; }
    if (str[i] === '*' ) { flush(); st.italics = !st.italics; i += 1; continue; }
    if (str.startsWith('_{', i) || str.startsWith('^{', i)) {
      flush(); const sub = str[i] === '_'; const j = str.indexOf('}', i);
      out.push(mk(str.slice(i + 2, j), { subScript: sub, superScript: !sub })); i = j + 1; continue;
    }
    if (str.startsWith('`', i)) { flush(); const j = str.indexOf('`', i + 1); out.push(new TextRun({ text: str.slice(i + 1, j), font: 'Consolas', size: (base.size || 24) - 3, bold: st.bold })); i = j + 1; continue; }
    buf += str[i]; i++;
  }
  flush(); return out;
}
const P = (s, o = {}) => new Paragraph({ children: runs(s, o), alignment: o.align ?? AlignmentType.JUSTIFIED, spacing: { after: o.after ?? 160, before: o.before ?? 0, line: 276 }, indent: o.indent, keepNext: o.keepNext });
const PC = (s, o = {}) => P(s, { ...o, align: AlignmentType.CENTER });
const PL = (s, o = {}) => P(s, { ...o, align: AlignmentType.LEFT });
const H1 = s => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(s)], pageBreakBefore: true });
const H1n = s => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(s)] });
const H2 = s => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(s)] });
const H3 = s => new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun(s)] });
const BR = () => new Paragraph({ children: [new PageBreak()] });
const bullet = (s, lvl = 0) => new Paragraph({ children: runs(s), numbering: { reference: 'bul', level: lvl }, spacing: { after: 80, line: 276 }, alignment: AlignmentType.LEFT });
let numRefCount = 0; const numRefs = [];
function newList() { const ref = 'n' + (++numRefCount); numRefs.push(ref); return s => new Paragraph({ children: runs(s), numbering: { reference: ref, level: 0 }, spacing: { after: 80, line: 276 }, alignment: AlignmentType.LEFT }); }

// ---------- images ----------
function imgSize(b) {
  if (b[0] === 0x89) return { w: b.readUInt32BE(16), h: b.readUInt32BE(20), t: 'png' };
  let i = 2; while (i < b.length) { const m = b[i + 1]; const len = b.readUInt16BE(i + 2);
    if (m >= 0xC0 && m <= 0xC3) return { h: b.readUInt16BE(i + 5), w: b.readUInt16BE(i + 7), t: 'jpg' }; i += 2 + len; }
}
function imgRun(path, widthPx) {
  const buf = fs.readFileSync(__dirname + '/' + path); const s = imgSize(buf);
  return new ImageRun({ type: s.t, data: buf, transformation: { width: widthPx, height: Math.round(widthPx * s.h / s.w) }, altText: { title: path, description: path, name: path } });
}
// figure: image + numbered caption. widthPx: 624 = full text width (6.5 in at 96 px/in)
function FIG(key, path, caption, widthPx = 624) {
  const n = reg(FIG_ORDER, key);
  return [new Paragraph({ alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 160, after: 60 }, children: [imgRun(path, widthPx)] }),
    new Paragraph({ children: [new TextRun({ text: `Figure ${n}. `, bold: true, size: 20 }), ...runs(caption, { size: 20 })], alignment: AlignmentType.JUSTIFIED, spacing: { before: 40, after: 240 } })];
}
// ---------- tables ----------
const bd = { style: BorderStyle.SINGLE, size: 4, color: 'A6A6A6' }, borders = { top: bd, bottom: bd, left: bd, right: bd };
function table(rows, widths, o = {}) {
  const total = widths.reduce((a, b) => a + b, 0);
  return new Table({ width: { size: total, type: WidthType.DXA }, columnWidths: widths, alignment: AlignmentType.CENTER,
    rows: rows.map((r, ri) => new TableRow({ tableHeader: ri === 0 && !o.noHeader, cantSplit: true,
      children: r.map((c, ci) => new TableCell({ borders, width: { size: widths[ci], type: WidthType.DXA },
        shading: ((ri === 0 && !o.noHeader) || (o.firstColShade && ci === 0)) ? { fill: 'F2F2F2', type: ShadingType.CLEAR, color: 'auto' }
          : (o.hl && o.hl(ri, ci)) ? { fill: 'E2EFDA', type: ShadingType.CLEAR, color: 'auto' } : undefined,
        margins: { top: 40, bottom: 40, left: 80, right: 80 }, verticalAlign: VerticalAlign.CENTER,
        children: String(c).split('\n').map(line => new Paragraph({ children: runs(line, { bold: (ri === 0 && !o.noHeader), size: o.size || 19 }),
          alignment: (ci === 0 || o.left) ? AlignmentType.LEFT : AlignmentType.CENTER, spacing: { after: 0 } })) })) })) });
}
function TAB(key, caption, rows, widths, o = {}) {
  const n = reg(TAB_ORDER, key);
  return [new Paragraph({ children: [new TextRun({ text: `Table ${n}. `, bold: true, size: 20 }), ...runs(caption, { size: 20 })], spacing: { before: 160, after: 80 }, keepNext: true, alignment: AlignmentType.LEFT }),
    table(rows, widths, o), new Paragraph({ spacing: { after: 120 }, children: [] })];
}
// ---------- equations ----------
const r = s => new MathRun(s);
const sub = (b, s) => new MathSubScript({ children: typeof b === 'string' ? [r(b)] : b, subScript: typeof s === 'string' ? [r(s)] : s });
const sup = (b, s) => new MathSuperScript({ children: typeof b === 'string' ? [r(b)] : b, superScript: typeof s === 'string' ? [r(s)] : s });
const frac = (n, dd) => new MathFraction({ numerator: typeof n === 'string' ? [r(n)] : n, denominator: typeof dd === 'string' ? [r(dd)] : dd });
const sqrt = c => new MathRadical({ children: typeof c === 'string' ? [r(c)] : c });
function EQ(key, children) {
  const n = reg(EQ_ORDER, key);
  return new Paragraph({ spacing: { before: 80, after: 120 }, keepNext: false,
    children: [new TextRun('\t'), new OMath({ children }), new TextRun('\t(' + n + ')')],
    tabStops: [{ type: TabStopType.CENTER, position: W / 2 }, { type: TabStopType.RIGHT, position: W }] });
}
const xd = r('ẋ'), xdd = r('ẍ');

module.exports = { R, W, fx, pm, declare, F, T, E, runs, P, PC, PL, H1, H1n, H2, H3, BR, bullet, newList, numRefs, imgRun, FIG, table, TAB,
  r, sub, sup, frac, sqrt, EQ, xd, xdd, d };
