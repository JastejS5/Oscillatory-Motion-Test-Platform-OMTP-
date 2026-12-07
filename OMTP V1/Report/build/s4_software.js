const C = require('./common');
const { R, fx, pm, F, T, E, P, PL, H1, H2, H3, bullet, newList, FIG, TAB } = C;

module.exports = () => {
  const b = [];
  b.push(H1('4. Software and the digital twin'));
  b.push(H2('4.1 Software philosophy'));
  b.push(P('The software has three jobs: move the wall safely, record what happened without losing anything that matters for later analysis, and model the rig well enough to explain the records. The following rules, written down in the project log before most of the code existed, drove its structure.'));
  const n = newList();
  b.push(n('**The firmware is the authority.** Every limit (travel, speed, acceleration, sine ramps) is enforced on the ESP32-S3 and defined once, in `config.h`. The PC reads the constants at connection time (`GET_CONFIG`) and never keeps its own copy, so the host cannot command a move the firmware would refuse, and no two copies of a constant can disagree.'));
  b.push(n('**One clock.** The wall command and the cart position are sampled on the same 1 kHz timer and stamped in ESP32 microseconds. When the mouse is read on the PC, its reports are timestamped with the PC\'s high-resolution counter and mapped onto the ESP32 clock before they are merged. Phase is only meaningful if input and output share a clock.'));
  b.push(n('**Provenance in every file.** A run CSV carries the test parameters, the full firmware configuration, the host version and Git commit, the sensor mode and free-form tags (session, configuration, added mass, damper, role, repetition). A parameter value carries its source (`bench`, `identified`, `assumed`…), its uncertainty and the runs it came from. Every number in Section 6 can be traced to a file.'));
  b.push(n('**Simulate before moving.** A device emulator speaks the same protocol as the firmware, with the same limits and a physical model of the rig, so the UI, the scripts and the analysis can all be tested without hardware. Scripted sessions are dry-run on the emulator first, and a mandatory *preflight* predicts each action with the twin and refuses the session (exit code 4) if a limit would be exceeded.'));
  b.push(n('**Scriptable and reviewable.** Tests are written as plain-text plans (`step 0 30 speed=1000 accel=10000 record=7 repeat=2 back=1`), so a session can be repeated exactly, reviewed before it runs and handed to another operator. During the paper tests each run was plotted and reviewed before the next one started.'));
  b.push(n('**Honest labels.** Where a method\'s assumptions do not hold, the software reports "not reliably identifiable" and the reason, never a number. Values that are estimated, assumed or virtual are badged as such in the interface.'));
  b.push(n('**Models separate from interfaces.** The Python twin core depends only on numpy and scipy; the web twin keeps its mathematics in `src/model/` with no page code. The same equations can therefore be tested on their own and compared between the two implementations.'));

  b.push(H2('4.2 Firmware'));
  b.push(P('The firmware is an Arduino sketch for the ESP32-S3 (`firmware/OMTP_Firmware/`, version 2.5.0, protocol 7). ' + T('fwtasks') + ' lists its tasks. Step pulses come from the FastAccelStepper library, which generates them in the ESP32\'s MCPWM and PCNT peripherals; a software loop could not hold the 18–36 kHz step rates needed at full speed while also sampling and streaming. Sines are streamed to the step generator as 2 ms segments evaluated on the generator\'s own tick timeline, with a raised-cosine ramp-in and a cubic Hermite ramp-out that keeps velocity continuous even if a STOP arrives mid-ramp. The ramps raise peak acceleration by at most 4 %, so sines are planned to 95 % of the limits.'));
  b.push(...TAB('fwtasks', 'Firmware tasks and their placement on the two cores.', [
    ['Task', 'Core', 'Job'],
    ['Step engine (FastAccelStepper ISR)', '1', 'Hardware step and direction pulses; ramps for steps and positioning'],
    ['Motion task', '1', 'Test state machine (step, sine, ramp, homing, jog); feeds sine segments; enforces limits'],
    ['Sensor task, 1 kHz', '1', 'Samples x_{cmd} (atomic on the stepper core) and the cart position on one timer'],
    ['USB host (mouse)', '0', 'Parses the mouse\'s HID report descriptor; accumulates counts'],
    ['Comms task', '0', 'Line-based ASCII protocol at 921 600 baud; telemetry `D,seq,t_us,xcmd,x,…`; host watchdog (1 s)'],
  ], [3000, 700, 5660], { size: 18 }));
  b.push(...TAB('limits', 'Firmware limits during the paper tests (`config.h`, stamped into every run file).', [
    ['Constant', 'Value', 'Origin'],
    ['TRAVEL_LIMIT_MM', '35 mm about the homed centre', 'Measured clearance to the end stops'],
    ['HOME_OFFSET_MM', '40 mm from the spring-pulled end stop', 'Chosen to centre the travel'],
    ['MAX_SPEED / MAX_ACCEL (sines)', '450 mm/s, 8000 mm/s²', 'Stepper pull-out torque at speed'],
    ['STEP_MAX_SPEED / STEP_MAX_ACCEL', '1000 mm/s, 15 000 mm/s² (+x)', 'Measured, TB6600 at 1.5 A'],
    ['STEP_MAX_ACCEL_NEG', '10 000 mm/s² (−x, against the spring)', 'Missed steps at 15 000 mm/s²'],
    ['MOTOR_MM_PER_REV, MICROSTEPS', '40 mm, 16 (0.0125 mm per step)', 'GT2 20T pulley'],
    ['MOUSE_CPI', '800 (0.03175 mm per count)', 'Peak speed within the 8-bit report limit'],
    ['PC_MOUSE_PHASE_DELAY_S', '3 ms', 'Initial estimate; Section 6.5 finds ≈ 5 ms more'],
    ['SAMPLE_RATE_HZ', '1000', 'Telemetry rate'],
  ], [3300, 3300, 2760], { size: 18 }));

  b.push(H2('4.3 Host application and scripting'));
  b.push(P('The host (`host/`, Python 3 with PySide6 and pyqtgraph) has a live plotting UI with tabs for free, step and sinusoidal tests, analysis panels and a Twin tab. The analysis modules implement the requirements document\'s methods: log decrement, linear-envelope friction, percent overshoot with a check that the wall move is shorter than T_{n}/10, sine fitting with a drift term, stepped sweeps that wait for a settling criterion and ramps (chirps) with windowed estimates.'));
  b.push(P('**PC-mouse mode.** The mouse can be plugged into the PC instead of the ESP32. A separate high-priority process reads it through Windows Raw Input, stamps each report with the performance counter, and the host maps those times onto the ESP32 clock (by a sliding minimum of arrival time minus sample time) before replacing x in the telemetry rows. The analysis code is the same in both modes. The paper tests used this mode; Section 6.5 shows its effective delay.'));
  b.push(P('**Command-line plans.** `host/omtp_cli.py` runs a sequence of actions from a string or a JSON plan file (' + T('cli') + '). Each recorded action writes a run CSV and, for sweeps and ramps, a table of per-frequency results to `data/runs/`. Before any real session the plan is run with `--dry-run` on the emulator and the preflight checks the predicted wall and cart excursions against the limits.'));
  b.push(...TAB('cli', 'Main plan actions of `omtp_cli.py` (full reference: `OMTP Code/docs/SCRIPTING.md`).', [
    ['Action', 'Example', 'Records'],
    ['home', '`home relax=5`', 'Spring pulls the disabled wall to its stop; zero; move to centre'],
    ['step', '`step 0 30 speed=1000 accel=10000 record=7 repeat=2 back=1`', 'Step run(s), with a return move between repeats'],
    ['sine', '`sine 3 1.1 time=10 settle=30`', 'One sine run with fitted X/X_{in} and phase'],
    ['sweep', '`sweep 5 7.4 25 1.2 lin=1 settle=30`', 'Stepped sine; table of ratio, phase, settled flag per point'],
    ['ramp', '`ramp 1.5 3 10 0.025`', 'Linear chirp at a set rate (Hz/s); windowed table'],
    ['free', '`free threshold=0.2 timeout=120`', 'Waits for a hand release and records the decay'],
    ['tag', '`tag session=P1 config=nominal added_mass_g=0`', 'Tags written into every following run'],
  ], [1100, 4500, 3760], { size: 18 }));

  b.push(H2('4.4 The Python digital twin'));
  b.push(P('The Python twin (`host/omtp/twin/`, command line `host/omtp_twin.py`, reference `docs/TWIN.md`) is the analysis engine and the reference implementation for the web page. Its central operation is **replay**: it reads a recorded run, takes the recorded wall command x_{cmd}(t), drives the chosen model with it, and compares the simulated cart with the measured one. Because the model sees exactly the input the rig saw, including ramps, settling waits and any acceleration clamps, differences come from the model and not from an idealised input.'));
  b.push(P('The models are organised as a **ladder** (' + T('ladder_def') + '), so each physical effect can be switched on alone and its contribution measured. Two solvers are available: an exact zero-order-hold matrix-exponential stepper for the linear and Coulomb plant, and the team\'s own fixed-step fourth-order Runge–Kutta integrator, which the brief requires and which handles the nonlinear blocks. Both locate a velocity reversal inside the sub-step and apply the same stick–slip rule (Section 2.1.1); an earlier version that stopped only at the end of a sub-step lengthened the period by up to 0.2 %, enough to bias mass scaling.'));
  b.push(...TAB('ladder_def', 'The twin\'s model ladder.', [
    ['Level', 'Blocks', 'Parameter values'],
    ['M0', 'Linear plant, ideal actuator and sensor', 'Bench (a-priori) values: the pre-test parameter set'],
    ['M1', 'As M0', 'Identified values (Section 6)'],
    ['M2', 'M1 + Coulomb friction with stiction', 'Identified'],
    ['M3', 'M2 + sensor delay, polling sample-and-hold, quantisation, mouse bias', 'Identified + the run\'s sensor configuration'],
  ], [900, 4800, 3660], { size: 18 }));
  b.push(P('Other commands identify parameters (`identify free|step|frf|mass|oe`), predict a planned test (`predict`, used by the preflight), compute theoretical FRFs and describing functions (`frf`), cross-validate (identify on one run set, predict another) and produce the brief\'s validation table. Parameter sets are JSON files in `host/params/`; the set identified in this report is `omtp_paper_20261207.json` (Appendix B).'));

  b.push(H2('4.5 The web digital twin (grading interface)'));
  b.push(P('The brief asks for an interactive application with an animation, controls, time and frequency plots, an s-plane and data import [2]. A MATLAB or Python application would require the grader to install software, so we built the interface as **one self-contained HTML file**:'));
  b.push(PL('`OMTP V1/Firmware and code/OMTP Code/OMTP Digital Twin/OMTP_Digital_Twin.html`', { align: 1 }));
  b.push(P('It opens by double-clicking in Chrome, Edge, Firefox or Safari, needs no installation and makes no network requests. It is a model and a viewer only; it never talks to the rig. The page is generated from readable sources in `src/` (`model/` holds the mathematics, one file per subsystem, with equation numbers in each header; `ui/` holds the plots, animation and controls) by `build/build.py`, and the team\'s rig runs and parameter set are packed into it by `build/pack_data.py`.'));
  b.push(P('The six tabs follow the brief\'s checkpoints (' + T('coverage') + '). A live animation band, always visible, draws the rig to scale and is driven by the same integrator that produces the plots: the springs stretch, the wheels turn, the cart is hatched red while static friction holds it, and a dashed "ghost" cart can replay a measured run. ' + F('tw1') + ' to ' + F('tw5') + ' show four of the tabs.'));
  b.push(...TAB('coverage', 'Where each requirement of the OSCAR Digital Twin brief [2] is met in the web twin.', [
    ['Brief requirement', 'Where in the web twin'],
    ['FBDs, ODEs, state equations, own integrator (§5)', 'Equations tab; `src/model/solvers.js` (RK4, h = 0.25 ms)'],
    ['Under-, critically and over-damped responses (§5)', 'Tab 1 (with poles)'],
    ['Lab data overlay and parameter estimation (§5)', 'Tab 5 (runs, overlay, estimation table); Tab 4 friction study'],
    ['Engaged model, actuator choice and assumptions (§6)', 'Actuator selector; Tab 2; Equations'],
    ['DC motor module, time response and FRF, connection to the cart (§6)', 'Tab 2 (virtual; OMTP has a stepper)'],
    ['Step comparison; textbook step equations only when valid (§6)', 'Tab 2 step table; Tab 4'],
    ['Theoretical FRF, poles, s-plane (§7.1)', 'Tab 3'],
    ['Likely order with caveats (§7.2)', 'Tab 3 "Likely order" panel'],
    ['Pointwise ζ and ω_{n} with checks and readout (§7.3)', 'Tab 3 (click the Bode plot)'],
    ['Comparison with the experimental FRF (§7.4)', 'Tab 3 rig points; Tab 5 validation table'],
    ['Friction ON/OFF and magnitude; equivalent viscous and Coulomb (§8.1)', 'Left column; Tabs 3 and 4'],
    ['Virtual accelerometer (§8.2) and RC filter (§8.3)', 'Left column; Tab 4 (virtual; OMTP has no accelerometer)'],
    ['Animation, controls, displays, plots, poles, import/export (§8.4)', 'Whole page; Tab 5 CSV import; Export button'],
    ['Validation table, two discrepancies, real vs reported parameter (§9)', 'Tab 5; Tab 4 demonstration'],
  ], [4700, 4660], { size: 18 }));
  b.push(P('**Covering the DC motor and the accelerometer without the hardware.** The brief cannot be satisfied by pointing out that OMTP uses a stepper and has no accelerometer, so both appear as virtual subsystems, badged as such. The DC motor can run on its own (first-order and full electrical models, ω/V and θ/V frequency responses) or drive the wall; a constant voltage then runs the wall into its end stop, which demonstrates the brief\'s point that a speed source is not a position source. The accelerometer is fed with the *true* simulated cart acceleration, and its output passes through the RC filter. Tab 4 places the required demonstration side by side: changing the friction changes the motion of the cart, whereas changing ω_{a} or RC changes only the reported acceleration. Tab 4 also shows the rig\'s *measured* acceleration, obtained by differentiating the mouse position twice, with its predicted noise floor from the quantisation, which shows why a real accelerometer would have been useful.'));
  b.push(...FIG('tw1', 'fig/tab1_unpowered.jpg', 'Web twin, Tab 1 (Unpowered): free and step responses from the team\'s RK4 integrator checked against the closed-form solution, and the under-, critically and over-damped cases with their poles. The animation band at the top is shared by all tabs.'));
  b.push(...FIG('tw3', 'fig/tab3_frequency.jpg', 'Web twin, Tab 3 (Frequency): theoretical FRF with rig sweep points, the describing-function curve with Coulomb friction, and the likely-order panel. Clicking the plot gives the pointwise ω_{n} and ζ readout. (Screenshot taken before the page was re-packed with the paper data; the preset shown is the earlier commissioning set.)'));
  b.push(...FIG('tw4', 'fig/tab4_sensors.jpg', 'Web twin, Tab 4 (Friction and sensors): virtual accelerometer and RC filter in time and frequency, the rig\'s measured acceleration, and the demonstration that friction changes the motion while sensor parameters change only the reported signal.'));
  b.push(...FIG('tw5', 'fig/tab5_rigdata.jpg', 'Web twin, Tab 5 (Rig data and validation): embedded runs with provenance, replay through the model ladder with residuals and metrics, the validation table and mass scaling.'));
  b.push(P('**Re-packing with the paper data.** The screenshots and the copy of the page currently in the repository embed the commissioning runs of 2026-12-05/06 and the earlier parameter set, whose moving mass was an estimate. The paper runs and the parameter set of this report are packed in by running `build/pack_data.py --params omtp_paper_20261207`, then `build/build.py` and `tests/run_browser_tests.py`, from the `OMTP Digital Twin` folder (team-side; the grader never needs to).'));

  b.push(H2('4.6 Verification'));
  b.push(P('The brief requires at least one time-domain simulation and one FRF calculation to be verified independently [2]. Both twins are tested against each other and against analytic results:'));
  b.push(bullet('**Python twin and host:** 88 pytest tests, including the analysis methods on synthetic data, the protocol, an end-to-end run of the UI against the emulator and an off-screen UI test.'));
  b.push(bullet('**Web twin:** 57 golden checks in `tests/tests.html`, run headless by `tests/run_browser_tests.py`. The JavaScript RK4 matches the Python RK4 to about 10^{−13}; RK4 matches the analytic linear solution to 2.6 × 10^{−9} over 10 s; the FRFs of the cart, motor, accelerometer and RC filter match Python to 10^{−16}; the RC filter gives −3.0103 dB and −45° at its corner; replay R² for every packed run agrees with Python within 0.005; the page loads with no console errors and no network requests.'));
  b.push(bullet('**Rig-side checks:** every paper run was plotted and inspected before the next was started, and 27 runs were rejected for mouse slips, a stuck cart, a wrong configuration or an aborted test (Section 5.3).'));
  b.push(H2('4.7 Use of AI tools'));
  b.push(P('As the brief allows (§12), the team used AI programming assistants (Anthropic\'s Claude, including Claude Code) for code generation, debugging, test scripting, data analysis and drafting. A typical test session was planned and dry-run with the assistant, then run on the rig one test at a time with the operator confirming the hardware state and reviewing each plot. The team designed and built the hardware, chose the tests, decided every deviation from the plan, and is responsible for the equations, code, results and interpretation in this report.'));
  return b;
};
