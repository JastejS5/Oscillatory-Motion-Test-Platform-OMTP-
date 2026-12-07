const C = require('./common');
const { R, fx, pm, F, T, P, PL, H1, H2, H3, bullet, FIG, TAB } = C;

module.exports = () => {
  const b = [];
  b.push(H1('1. Introduction'));
  b.push(H2('1.1 Motivation'));
  b.push(P('Free response, step response and frequency response are the three experiments at the centre of MSE 281. In lectures they appear as closed-form curves: an exponential envelope set by ζ, an overshoot that depends only on ζ, and a resonance peak of height 1/(2ζ). In the labs, the OSCAR apparatus showed that the real curves are rarely that clean. Coulomb friction, backlash in the cable drive and a power supply that sagged under load made it hard to tell which features of a measurement came from the dynamics and which came from the apparatus.'));
  b.push(P('This project started from that experience. If the second-order model is to be tested against reality, the apparatus has to be simple enough that the model *should* fit, and well enough instrumented that any misfit can be traced to a cause. Building it ourselves let us choose every component with that goal in mind, measure the hardware instead of assuming it, and log every run with the settings that produced it.'));

  b.push(H2('1.2 Project scope and permission to deviate from the standard projects'));
  b.push(P('The course offered two standard project ideas: the **OSCAR Digital Twin** [2], a MATLAB model of the assigned OSCAR unit validated against our own Lab 1 and Lab 2 data, and the **OSCAR Analog Twin** [3], an op-amp analog computer that solves the same equation. **Dr. Farid Golnaraghi gave our group ([Name 1], [Name 2], [Name 3] and [Name 4]) permission to carry out a project that deviates from these two ideas.** We proposed to design and build our own base-excited spring–mass–damper rig, the Oscillatory Motion Test Platform (OMTP), and to build its digital twin following the structure of the Digital Twin brief. The brief\'s checkpoints, rubric items and validation table therefore still organise this report and the twin\'s interface; only the physical system changed.'));
  b.push(P('The scope is larger than the standard project in three ways: the mechanical, electrical and firmware design of the rig; a scripted test system that can run a full test session unattended; and a digital twin that is driven by the same recorded wall motion as the real cart. It is narrower in one way: OMTP has no DC motor and no accelerometer. Because the brief requires both, the twin models them as clearly labelled virtual subsystems (Section 4.5).'));

  b.push(H2('1.3 Central question'));
  b.push(P('Our thesis is that a digital twin is most useful where it *fails*. A twin that reproduces the rig because its parameters were tuned to each run says little. A twin built from a small set of physically identified parameters, and then asked to predict runs it was not tuned on, shows exactly which assumptions of the textbook model do not hold. The report therefore asks three questions:'));
  b.push(bullet('**Which parameters can be identified, and how reliably?** Stiffness, moving mass, static gain, viscous damping and Coulomb friction, each by more than one method.'));
  b.push(bullet('**Where does the ideal second-order model fail, and why?** Friction, the sensor, the actuator and the test procedure are examined one at a time.'));
  b.push(bullet('**How much of the failure can a better model recover?** The twin\'s model ladder (M0 to M3, Section 4.4) adds one physical effect at a time and measures the improvement.'));

  b.push(H2('1.4 Where things are in the repository'));
  b.push(P('The whole project is one Git repository, `Oscillatory-Motion-Test-Platform-OMTP-`. The items a grader is most likely to need are listed in ' + T('repo') + '. **The web digital twin is the file `OMTP V1/Firmware and code/OMTP Code/OMTP Digital Twin/OMTP_Digital_Twin.html`.** It opens by double-clicking in any current browser, without installation, Python or an internet connection. Appendix C gives the full folder map.'));
  b.push(...TAB('repo', 'Key locations in the repository (paths relative to the repository root).', [
    ['Item', 'Path'],
    ['**Web digital twin (open this)**', '`OMTP V1/Firmware and code/OMTP Code/OMTP Digital Twin/OMTP_Digital_Twin.html`'],
    ['Web twin sources and tests', '`…/OMTP Digital Twin/src/`, `…/build/`, `…/tests/`'],
    ['Python digital twin (reference engine)', '`OMTP V1/Firmware and code/OMTP Code/host/omtp/twin/` and `host/omtp_twin.py`'],
    ['Firmware (ESP32-S3, Arduino)', '`OMTP V1/Firmware and code/OMTP Code/firmware/OMTP_Firmware/`'],
    ['Host UI, scripting CLI, simulator', '`OMTP V1/Firmware and code/OMTP Code/host/`'],
    ['Recorded runs used in this report', '`OMTP V1/Firmware and code/OMTP Code/data/runs/` (index: `INDEX.md`)'],
    ['Parameter set identified here', '`…/OMTP Code/host/params/omtp_paper_20261207.json`'],
    ['This report, its figures and analysis tables', '`OMTP V1/Report/`'],
    ['CAD (SolidWorks), STL/STEP/DXF exports', '`OMTP V1/CAD/`'],
    ['Concept document, bill of materials', '`OMTP V1/Concept, Parts, and Bill of Materials/`'],
    ['Wiring diagram (current: V3)', '`…/OMTP Code/docs/reference/WiringDiagram_V3.pdf`'],
  ], [3000, 6360], { size: 18 }));

  b.push(H2('1.5 Organisation of the report'));
  b.push(P('Section 2 derives the model and the identification methods, including the friction theory needed later. Section 3 describes the design philosophy and the hardware, with the reasons behind each component and the bill of materials. Section 4 covers the software philosophy, the firmware, the host and the two digital twins. Section 5 describes the test campaign and how the data were cleaned. Section 6 presents the results, Section 7 discusses where the model\'s assumptions fall short, and Section 8 concludes. The appendices hold the run index, the identified parameter set and the repository map.'));
  return b;
};
