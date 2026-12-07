const C = require('./common');
const { R, fx, pm, F, T, P, PC, H1n, BR, table, d } = C;
const { Paragraph, TextRun, AlignmentType, TableOfContents } = d;
const p = R.par, cf = R.cfg;

module.exports = () => {
  const b = [];
  b.push(new Paragraph({ spacing: { before: 1100, after: 200 }, alignment: AlignmentType.CENTER, children: [new TextRun({ text: 'The Oscillatory Motion Test Platform (OMTP)', bold: true, size: 36 })] }));
  b.push(new Paragraph({ spacing: { after: 500 }, alignment: AlignmentType.CENTER, children: [new TextRun({ text: 'Design, build and validation of a spring–mass–damper rig and its digital twin: where the model falls short of reality', italics: true, size: 26 })] }));
  b.push(PC('MSE 281', { after: 40 }), PC('Modelling of Mechatronic Systems', { after: 40 }), PC('Final Project Report', { after: 500 }), PC('Prepared by', { after: 200 }));
  b.push(table([['[Name 1]', '**[Student number]**'], ['[Name 2]', '**[Student number]**'], ['[Name 3]', '**[Student number]**'], ['[Name 4]', '**[Student number]**']], [3000, 2400], { noHeader: true, size: 24 }));
  b.push(PC('**[Lab section], Group [#]**', { before: 400, after: 400 }));
  b.push(PC('Prepared for', { after: 40 }), PC('**Dr. Farid Golnaraghi**', { after: 600 }));
  b.push(PC('Experimental sessions: 2026-12-05 to 2026-12-07 (paper data: sessions P1–P3, 2026-12-06/07)', { after: 40 }), PC('Submission date: [date]', { after: 0 }));
  b.push(BR());

  b.push(H1n('Abstract'));
  b.push(P(`The OSCAR Digital Twin brief asks students to build a model of a lab apparatus, identify its parameters from measurements and explain where the model and the experiment disagree. With the permission of Dr. Farid Golnaraghi, our group took a different route: we designed and built our own apparatus, the Oscillatory Motion Test Platform (OMTP), and then built its digital twin. OMTP is a single-axis cart between two extension springs. A NEMA 23 stepper moves the far end of one spring (base excitation), copper bars and neodymium magnets provide contactless eddy-current damping, and a gaming mouse reads the cart position at 800 counts per inch. An ESP32-S3 runs the motion and a 1 kHz sampler; a Python host scripts the tests, and two digital twins (a Python reference and a self-contained web page for grading) model the rig.`));
  b.push(P(`We recorded ${R.n_runs} accepted runs in three configurations (nominal cart, cart + 100 g, and cart + 100 g + one magnet per side), each tested twice: steps, sines, stepped-sine sweeps, frequency ramps and hand-released free responses. Mass scaling across four configurations gave a total spring stiffness of k = ${pm(p.k_N_m, p.k_sd, 0)} N/m, a moving mass of ${pm(p.m0_kg * 1000, p.m0_sd * 1000, 0)} g (the parts estimate was 228 g) and a magnet-assembly mass of ${pm(p.m_mag_kg * 1000, p.m_mag_sd * 1000, 0)} g. The static gain is G = ${pm(p.G, p.G_sd, 3)}, which splits k into k_{1} ≈ ${fx(p.k1_N_m, 0)} N/m and k_{2} ≈ ${fx(p.k2_N_m, 0)} N/m. The damped frequencies (${fx(cf.nominal.fd, 2)}, ${fx(cf.plus100.fd, 2)} and ${fx(cf.damper_on_plus100.fd, 2)} Hz) are predicted within 0.1 % by these values.`));
  b.push(P(`The main finding is that the textbook linear model is the wrong model for this rig at the amplitudes it can safely run. Every decay falls on a straight line (median R² ≈ 0.998 for a linear envelope against ≈ 0.83 for an exponential one): Coulomb friction of about 0.14–0.20 N dominates, while the viscous damping ratio is only 0.002–0.03 even with the magnets on. Friction explains a 50–60° phase lag well below resonance, a resonant magnification that depends strongly on drive amplitude, a percent-overshoot damping ratio (0.08–0.15) that is ten to forty times the viscous value, and pointwise FRF estimates of ζ that vary by two orders of magnitude across frequency. Adding a describing-function Coulomb term to the identified linear model raises the median replay R² of the steps from 0.86 to 0.99, and cuts the sweep gain error from 6.1 dB to 1.1 dB and the phase error from 50° to 11°. The eddy-current damper works, but with one magnet per side it adds only about 0.06–0.5 N·s/m. The remaining disagreement comes mostly from friction that changes from run to run with the height of the mouse, which was meant to be contactless but in practice touched the sensor plate.`));
  b.push(BR());
  b.push(H1n('Table of Contents'));
  b.push(new TableOfContents('Table of Contents', { hyperlink: true, headingStyleRange: '1-2' }));
  b.push(P('*If the table above is empty, right-click it in Word and choose Update Field.*', { align: AlignmentType.LEFT }));
  return b;
};
