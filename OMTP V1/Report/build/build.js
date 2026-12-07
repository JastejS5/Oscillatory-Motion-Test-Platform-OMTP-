const fs = require('fs');
const C = require('./common');
const d = C.d;
const { Document, Packer, Paragraph, TextRun, Header, Footer, PageNumber, ImageRun, TabStopType, AlignmentType, LevelFormat } = d;
// declare numbering order of figures and tables (order of appearance)
C.declare(
  ['fbd', 'render', 'concept_side', 'concept_end', 'blocks', 'wiring', 'tw1', 'tw3', 'tw4', 'tw5', 'sensor', 'raw', 'mass', 'decay', 'friction', 'frf', 'pointwise', 'sine_amp', 'amplitude', 'chirp', 'ladder', 'twin_step', 'twin_sine', 'free_sim'],
  ['repo', 'reqs', 'components', 'revisions', 'massbudget', 'bom', 'fwtasks', 'limits', 'cli', 'ladder_def', 'coverage', 'configs', 'tests', 'deviations', 'fd', 'decay', 'steps', 'frffit', 'sines', 'ladder', 'validation', 'assumptions', 'runindex', 'paramset'],
  ['eom', 'tf', 'params', 'state', 'regress', 'ceq', 'resonance', 'mass', 'pointwise']);
const body = [];
for (const s of ['s0_front', 's1_intro', 's2_theory', 's3_design', 's4_software', 's5_method', 's6_results', 's7_discussion', 's8_back']) body.push(...require('./' + s)());
const FONT = 'Times New Roman', GREY = '7F7F7F', W = C.W;
const logo = fs.readFileSync(__dirname + '/logo/p-000.png');
const hdr = 'MSE 281 | OMTP Final Project Report';
const doc = new Document({
  creator: 'OMTP team', title: 'OMTP Final Project Report', features: { updateFields: true },
  styles: { default: { document: { run: { font: FONT, size: 24 } } },
    paragraphStyles: [
      { id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { size: 32, bold: true, font: FONT, color: '000000' }, paragraph: { spacing: { before: 240, after: 160 }, outlineLevel: 0, keepNext: true } },
      { id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { size: 26, bold: true, font: FONT, color: '000000' }, paragraph: { spacing: { before: 220, after: 120 }, outlineLevel: 1, keepNext: true } },
      { id: 'Heading3', name: 'Heading 3', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { size: 24, bold: true, font: FONT, color: '000000', underline: {} }, paragraph: { spacing: { before: 160, after: 100 }, outlineLevel: 2, keepNext: true } }] },
  numbering: { config: [
    { reference: 'bul', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
    ...C.numRefs.map(ref => ({ reference: ref, levels: [{ level: 0, format: LevelFormat.DECIMAL, text: '%1.', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] }))] },
  sections: [{ properties: { titlePage: true, page: { size: { width: 12240, height: 15840 }, margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } } },
    headers: {
      first: new Header({ children: [new Paragraph({ tabStops: [{ type: TabStopType.RIGHT, position: W }], children: [new TextRun({ text: hdr, color: GREY, size: 20 }), new TextRun('\t'),
        new ImageRun({ type: 'png', data: logo, transformation: { width: 76, height: 38 }, altText: { title: 'SFU logo', description: 'Simon Fraser University logo', name: 'sfu' } })] })] }),
      default: new Header({ children: [new Paragraph({ children: [new TextRun({ text: hdr, color: GREY, size: 20 })] })] }) },
    footers: { first: new Footer({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [new TextRun({ children: [PageNumber.CURRENT], size: 20 })] })] }),
      default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [new TextRun({ children: [PageNumber.CURRENT], size: 20 })] })] }) },
    children: body }] });
Packer.toBuffer(doc).then(b => { fs.mkdirSync('out', { recursive: true }); fs.writeFileSync('out/OMTP_Final_Report.docx', b); console.log('written', b.length); });
