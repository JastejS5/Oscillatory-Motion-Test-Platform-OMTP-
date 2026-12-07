const C = require('./common');
const { R, fx, pm, F, T, E, P, PL, H1, H2, H3, bullet, newList, FIG, TAB } = C;
const p = R.par;

module.exports = () => {
  const b = [];
  b.push(H1('3. Design philosophy and hardware'));
  b.push(H2('3.1 The overall idea'));
  b.push(P('OMTP was designed around one sentence: **make the textbook second-order system physically, and make every departure from it measurable.** Three consequences shaped every later choice.'));
  const n1 = newList();
  b.push(n1('**Prescribe the input, do not estimate it.** The input to the oscillator should be a displacement the controller knows exactly. A stepper motor driving a belt is a stiff position source, so the wall position x_{in}(t) is the commanded trajectory and needs no sensor. This avoids the central weakness of OSCAR, where the PWM command is not a calibrated force or displacement and the brief warns that X/U cannot be equated with X/F [2].'));
  b.push(n1('**Keep the oscillator a single degree of freedom with a clean force path.** The motor never touches the cart: it positions the far end of a spring. The cart sees only two springs, its own inertia, the damper and the friction of its wheels. Anything else that touches the cart (cables, sensor belts, a dashpot rod) adds unmodelled forces, so the design tries to remove contact wherever possible.'));
  b.push(n1('**Make the parameters adjustable and measurable.** Mass can be added in 100 g steps, damping can be switched by fitting magnets, the track height and the mouse height are adjustable, and every constant the software uses (travel, speed and acceleration limits, sensor scale, delays) lives in one firmware configuration file that is stamped into every recorded run.'));
  b.push(P('A fourth, practical goal was that the rig should be cheap and reproducible: printed PETG parts, M5 hardware in heat-set inserts, off-the-shelf motion parts and an open repository. ' + T('reqs') + ' lists the design requirements that followed from these goals and how the final rig meets them.'));
  b.push(...TAB('reqs', 'Design requirements and how the final rig meets them.', [
    ['#', 'Requirement', 'Target', 'Final design / evidence'],
    ['D1', 'Known, prescribed input', 'Wall position error ≪ cart amplitude', 'Stepper, 16 microsteps: 0.0125 mm per step; open loop within the measured acceleration limits'],
    ['D2', 'Natural frequency in a convenient band', '4–8 Hz: visible by eye, well inside the drive bandwidth', 'Measured 5.1–6.7 Hz over the configurations tested'],
    ['D3', 'Single degree of freedom, linear springs', 'Springs never slack; small lateral motion', 'Pre-tensioned extension springs; flanged wheels on the rail edge'],
    ['D4', 'Adjustable viscous damping without contact', 'Off / low / high settings', 'Eddy-current damper, 0 or 1 magnet per side (2 per side planned)'],
    ['D5', 'Position sensing', '< 0.05 mm resolution, ~1 kHz, same clock as the input', 'G502 mouse, 0.032 mm per count; host aligns reports to the controller clock'],
    ['D6', 'Travel and safety', 'Firmware limits that cannot be exceeded from the PC', '±35 mm wall travel, speed and acceleration limits in `config.h`; mandatory preflight for scripted runs'],
    ['D7', 'Adjustable mass', 'At least two masses for mass scaling', '0 and +100 g ballast; magnet assembly adds a third and fourth mass'],
    ['D8', 'Cost and reproducibility', 'Under about $400 CAD; printable parts', '$367.67 BOM cost (parts used), Section 3.7; CAD and STL files in the repository'],
  ], [500, 2300, 2700, 3860], { size: 18 }));

  b.push(H2('3.2 Architecture'));
  b.push(P(`${F('render')} shows the CAD model and ${F('concept_side')} the side schematic. The force path is NEMA 23 stepper → GT2 belt → moving wall → spring k_{1} → cart → spring k_{2} → fixed wall. The moving wall runs on its own MGN12 linear rail, mechanically separate from the oscillator, so friction in the wall's guide loads only the motor. ${F('concept_end')} shows the end view: the wheels straddle the edge of each aluminium angle, a copper bar sits on the outer face of each rail opposite a magnet on the cart, and the sensor plate hangs beneath the cart above the mouse.`));
  b.push(...FIG('render', 'fig/render.jpg', 'SolidWorks Visualize render of OMTP: stepper-driven moving wall (left), cart between two extension springs on aluminium-angle rails, copper eddy-current bars and height-adjustable end towers. (Repository: `docs/SolidWorks_Visualize_Render/`.)'));
  b.push(...FIG('concept_side', 'fig/concept_side.png', 'Side schematic (concept document, Rev. 4). The motor positions the far end of spring k_{1} (base excitation) and never drives the cart. Damping acts between the cart and the fixed rails. The sensor plate and mouse are drawn above the cart for clarity; physically they sit beneath it.'));
  b.push(...FIG('concept_end', 'fig/concept_end.png', 'End view of the track and cart (concept document, Rev. 4; not to scale). Wheels run on the 2.16 mm edge of each aluminium angle; each copper bar faces a magnet carried by the cart; the mouse sits on an adjustable mount under the sensor plate.', 470));

  b.push(H2('3.3 Component selection'));
  b.push(P(T('components') + ' summarises why each major component was chosen and what it replaced. The reasoning behind the less obvious choices follows.'));
  b.push(...TAB('components', 'Major components, the reason for each choice and the alternatives considered.', [
    ['Subsystem', 'Choice', 'Why', 'Alternatives rejected'],
    ['Actuator', 'NEMA 23 stepper (57HS112, 3 N·m) + TB6600 driver', 'Stiff position source: x_{in} known without a sensor; high holding torque against two preloaded springs', 'DC motor + encoder (needs a position loop; OSCAR\'s weakness); hobby servo (too slow, too little stroke)'],
    ['Transmission', 'GT2 belt, 20T pulley, 40 mm/rev; wall on MGN12 rail', '≈ 0.45 m/s wall speed, zero backlash under tension, cheap', 'Ball screw (Rev. 2): too slow for 8 Hz at useful amplitude'],
    ['Springs', 'Two Paulin 7/16 × 3-1/8 in extension springs, pre-tensioned', 'Linear above preload; k ≈ 200 N/m each puts f_{n} near 6–7 Hz for a 0.23 kg cart', 'Compression springs (buckle, need guides)'],
    ['Track', '3/4 in aluminium angle; four 20T toothless idlers on the 2.16 mm edge', 'Low cost, flanges guide laterally, height adjustable so the springs carry part of the weight', 'MGN12 rail under the cart (seal and ball friction, steel rail attracts the magnets); wheels on the angle apex (Rev. 2, fast wear)'],
    ['Damper', 'C110 copper bars on the rails + N52 40×10×5 mm magnets on the cart', 'Contactless, no seal friction, viscous up to ≈ 9 m/s, adjustable by magnet count and gap', 'RC shock absorber with a lever (Rev. 2): lever too large to print, seal friction'],
    ['Position sensor', 'Logitech G502 HERO mouse at 800 CPI under a printed plate', '0.032 mm resolution, up to 1 kHz, nothing attached to the cart', 'AS5600 encoder on an idler belt loop (Rev. 3): belt adds drag and mass to the cart; VL6180X ToF kept as a 2 mm / 50 Hz fallback'],
    ['Controller', 'ESP32-S3 N16R8 DevKitC-1', 'Hardware step generation (MCPWM/PCNT), two cores, native USB host for the mouse', 'Classic ESP32 (no USB host); Arduino Uno (too slow for 18–36 kHz step rates while streaming)'],
    ['Power', '36 V, 5 A supply', 'High bus voltage keeps stepper torque at speed', '12–24 V supplies (torque falls off sooner)'],
    ['Structure', 'PETG parts, M5 screws in brass heat-set inserts, pine base board', 'Printable, repairable, threads survive re-assembly', 'Self-tapping into plastic (strips)'],
  ], [1250, 2300, 3060, 2750], { size: 17 }));
  b.push(H3('3.3.1 Why a stepper and not a DC motor'));
  b.push(P('The OSCAR brief spends a whole checkpoint on the DC motor and warns that a first-order speed model "is not itself a position servo" [2]. For a base-excitation experiment the motor\'s job is to impose x_{in}(t), and a stepper does that open loop as long as it never misses a step. The cost is a hard torque limit: the motor must accelerate the wall and overcome the spring force. We measured the limits instead of assuming them. Steps toward +x (with the spring) are reliable up to 15 000 mm/s², while steps toward −x (against the spring) missed steps at 15 000 mm/s² and are limited to 10 000 mm/s² in firmware. Sines are limited to 450 mm/s and 8000 mm/s². Because the stepper is a position source, its own dynamics do not enter ' + E('eom') + '; the DC motor of the brief appears only in the twin, as a virtual module (Section 4.5).'));
  b.push(H3('3.3.2 Why eddy-current damping to ground'));
  b.push(P('A moving magnet next to a conductor induces eddy currents whose drag is proportional to velocity below a characteristic speed of roughly v_{c} ≈ 2/(μ_{0}σt), about 9 m/s for 3.2 mm copper, far above the cart\'s peak speed of about 0.3–1.5 m/s. The force scales as c ∝ σ t B² A. Placing the conductors on the fixed rails makes the damper act between the cart and ground, which keeps the transfer function free of a zero (Section 2.1). The earlier design used a hobby RC shock absorber; mapping the cart\'s 150 mm travel onto the shock\'s short stroke needed a lever too large to print, and the shock\'s seal would itself have added friction. The magnets must stay over the copper over the whole travel: 40 mm of magnet plus 150 mm of travel needs 190 mm of the 229 mm bar. Only symmetric magnet layouts are used, because a magnet on one side alone would pull the cart sideways and load the wheels.'));
  b.push(H3('3.3.3 Why a gaming mouse'));
  b.push(P('Rev. 3 measured the cart with an AS5600 magnetic encoder turned by an idler-only belt loop clamped to the cart. The loop added mass, belt drag and compliance to exactly the body we wanted to leave untouched. A gaming mouse looking up at a plate under the cart measures the cart without any attachment, at 800 counts per inch (0.03175 mm), and reports up to 1000 times per second. Its weaknesses are that it reports only when it moves, in whole counts, with a small direction-dependent bias, and that it must sit within about 1–2 mm of the plate to track. Section 6 shows that the last point turned out to matter most: in practice the mouse touched the plate, and its contact pressure became one of the largest friction sources on the cart.'));

  b.push(H2('3.4 Design revisions'));
  b.push(...TAB('revisions', 'Concept revisions and the reasons for each change.', [
    ['Revision', 'Main changes', 'Reason'],
    ['Rev. 1–2', 'Ball-screw drive; wheels on the apex of the angle; RC shock-absorber damper with lever', 'First concept ("OSCAR V3" parts list in `_Archive_`)'],
    ['Rev. 3 (Nov. 2026)', 'GT2 belt drive; wheels on the 2.16 mm rail edge with adjustable track height; eddy-current damper; AS5600 encoder on an idler belt loop', 'Speed, wear, damper size and seal friction'],
    ['Rev. 4 (Dec. 2026)', 'G502 mouse replaces the AS5600; ESP32-S3 replaces the ESP32 (USB host); pine base board', 'Remove the sensor loop\'s drag; native USB host for the mouse'],
    ['Build changes (Dec. 2026)', 'Travel limit 70 → 35 mm; homing offset 40 mm; −x step acceleration 10 000 mm/s²; mouse read on the PC during the paper tests', 'Measured clearances and missed steps; PC mode avoided extra ESP32 USB cabling'],
  ], [1900, 4200, 3260], { size: 18 }));

  b.push(H2('3.5 Mechanical details'));
  b.push(H3('3.5.1 Cart and moving mass'));
  b.push(P('Before any test, the cart mass was estimated from its parts (' + T('massbudget') + '). The estimate, 228 ± 12 g, excludes the effective inertia of the four wheels and the moving part of the springs, which we expected to add 15–30 g. Mass scaling (Section 6.2) gave an *effective* moving mass of ' + pm(p.m0_kg * 1000, p.m0_sd * 1000, 0) + ' g, so the wheel and spring contributions are at the low end of that range or the parts estimate is slightly high. The 100 g ballast is a rigid known mass fixed to the cart.'));
  b.push(...TAB('massbudget', 'Cart mass estimate from parts (before testing).', [
    ['Part', 'Mass (g)'], ['Printed PETG parts (body, offset plate, mouse plate, wheel bushings, hooks)', '154.6'], ['4 × M5 × 20 screws (wheel axles)', '≈ 16.8'], ['4 × 20T idler wheels', '≈ 28'],
    ['2 × spring hooks', '≈ 14'], ['2 × M5 × 10 screws', '≈ 5.4'], ['6 × brass heat-set inserts', '≈ 8–9'], ['**Total (estimate)**', '**228 ± 12**'], ['**Effective moving mass from mass scaling (Section 6.2)**', '**' + pm(p.m0_kg * 1000, p.m0_sd * 1000, 0) + '**'],
  ], [6800, 2560], { size: 18 }));
  b.push(H3('3.5.2 Springs, preload and travel'));
  b.push(P('Each spring must stay above its initial tension over the whole travel, or it becomes a rigid link in one direction. The homing routine therefore defines the operating point: with the driver disabled, spring k_{1} pulls the wall onto its end stop; the firmware zeroes there and moves 40 mm back, which sets the preload of both springs identically for every session. The wall may then move ±35 mm about that centre. The static gain G ≈ 0.51 means a ±30 mm step moves the cart about ±15 mm, and near resonance a 1.5 mm wall amplitude can produce 10 mm of cart motion. These limits, not the 75 mm design travel, set the amplitudes used in Section 5.'));
  b.push(H3('3.5.3 Track height and friction'));
  b.push(P('The rail carriers can be raised or lowered relative to the spring anchors. Setting the track slightly low lets the springs carry a small part of the cart\'s weight, which reduces the normal force on the wheels and therefore their rolling friction. The adjustment must stay small so that all four wheels keep contact. The mouse mount must be re-set whenever the track height changes, because the mouse only tracks within a small gap below the plate.'));

  b.push(H2('3.6 Electronics'));
  b.push(P(F('blocks') + ' shows the signal and power paths, and ' + F('wiring') + ' the wiring (V3). The ESP32-S3 generates STEP, DIR and ENABLE for the TB6600 in hardware, reads the mouse through its native USB host port (GPIO19/20) or lets the PC read it, and streams position telemetry at 1 kHz over its UART bridge at 921 600 baud. The TB6600\'s optocoupled inputs are wired common-cathode to the 3.3 V outputs. The ESP32-S3 and the mouse take 5 V from the PC\'s USB cable; the 36 V supply powers only the driver. The LM2596S buck converter in the BOM was meant to supply 5 V from the 36 V bus; it is not used in the V3 wiring and is kept as an option for running without a PC connection.'));
  b.push(...FIG('blocks', 'fig/fig_blocks.png', 'Signal and power paths. In the paper tests the mouse was read on the PC (USB HID) and its reports were mapped onto the ESP32 clock; the firmware can also read it directly as a USB host.'));
  b.push(...FIG('wiring', 'fig/wiring_v3.png', 'Wiring diagram V3 (`OMTP Code/docs/reference/WiringDiagram_V3.pdf`). The drawing labels the motor "NEMA 17"; the rig uses the NEMA 23 (57HS112) with the same four-wire connection.'));

  b.push(H2('3.7 Bill of materials and cost'));
  b.push(P(T('bom') + ' lists every purchased part. The line cost counts only the share of each pack the rig uses, except where the whole pack was consumed. The magnets and copper bars (items 20 and 21) are not yet in the repository\'s BOM PDF and are added here. All prices are in CAD before tax.'));
  const bom = [
    ['#', 'Part', 'Supplier', 'Pack price', 'Qty', 'Line cost'],
    ['1', 'BNTECHGO 16 AWG silicone wire, red/black, 10 ft', 'Amazon.ca', '$14.15', '1', '$14.15'],
    ['2', 'Logitech G502 HERO gaming mouse (position sensor)', 'Best Buy', '$39.99', '1', '$39.99'],
    ['3', 'FULARR LM2596S DC-DC buck converter (7 pcs)', 'Amazon.ca', '$13.99', '1', '$2.00'],
    ['4', 'ESP32-S3 N16R8 DevKitC-1 (2 pcs)', 'Amazon.ca', '$29.99', '1', '$15.00'],
    ['5', 'TB6600 stepper motor driver', 'Amazon.ca', '$13.98', '1', '$13.98'],
    ['6', 'NEMA 23 stepper motor, 3 A, 3 N·m (57HS112)', 'Amazon.ca', '$49.88', '1', '$49.88'],
    ['7', 'DEEPLEE PETG filament 1.75 mm, 3 kg (full value)', 'Amazon.ca', '$37.84', '1', '$37.84'],
    ['8', 'M5 hex socket screw assortment, 306 pcs (full value)', 'Amazon.ca', '$17.99', '1', '$17.99'],
    ['9', 'HANGLIFE M5 brass heat-set inserts, 50 pcs (full value)', 'Amazon.ca', '$10.99', '1', '$10.99'],
    ['10', 'MGN12 350 mm linear rail with MGN12H carriage', 'Amazon.ca', '$27.69', '1', '$27.69'],
    ['11', 'Facmogu 36 V 5 A power supply, 180 W', 'Amazon.ca', '$33.99', '1', '$33.99'],
    ['12', '2GT idler pulley 20T, 5 mm bore, 6 mm W (5 pcs)', 'Amazon.ca', '$10.99', '1', '$2.20'],
    ['13', '2GT idler pulley 20T, 5 mm bore, 10 mm W (5 pcs)', 'Amazon.ca', '$9.99', '1', '$2.00'],
    ['14', '2GT timing pulley 20T, 8 mm bore, 15 mm W (drive)', 'AliExpress', '$4.51', '1', '$4.51'],
    ['15', 'GT2 timing belt, 410 mm closed loop, 6 mm W (5 pcs)', 'Amazon.ca', '$15.99', '2', '$6.40'],
    ['16', 'DC power connector 5.5 × 2.5 mm (20 pcs)', 'Amazon.ca', '$12.59', '1', '$0.63'],
    ['17', 'Paulin 7/16 × 3-1/8 in utility extension spring', 'Home Depot', '$3.14', '2', '$6.28'],
    ['18', 'Alexandria Moulding 3/4 × 3/4 in × 8 ft aluminium angle (track)', 'Home Depot', '$26.20', '1', '$26.20'],
    ['19', 'Alexandria Moulding laminated pine board 3/4 × 16 × 36 in (base)', 'Home Depot', '$23.48', '1', '$23.48'],
    ['20', '**DIYMAG N52 bar magnets 40 × 10 × 5 mm, 4 pcs (all used)**', 'Amazon.ca', '$10.49', '1', '**$10.49**'],
    ['21', '**uxcell C110 copper flat bar 3 × 12 × 230 mm, 2 pcs (all used)**', 'Amazon.ca', '$21.99', '1', '**$21.99**'],
    ['', '**BOM cost (parts used)**', '', '', '', '**$367.67**'],
    ['', '**Total purchase spend (whole packs)**', '', '', '', '**$432.99**'],
  ];
  b.push(...TAB('bom', 'Bill of materials (CAD, before tax). Items 20 and 21 are added to the repository BOM (whose totals were $335.19 used and $400.51 spent).', bom, [450, 4300, 1250, 1150, 550, 1660], { size: 17, hl: (ri) => ri === 20 || ri === 21 }));
  b.push(P('The motor, mouse, power supply and filament account for almost half of the cost. Because the twin and the identification need only a position record, a cheaper build could replace the G502 with any optical mouse that supports a 1000 Hz polling rate and a fixed CPI. Section 7.5 argues that the money would be better spent on a non-contact linear encoder.'));

  b.push(H2('3.8 Build notes'));
  b.push(bullet('**Magnet handling.** The N52 magnets snap together hard enough to chip; one of the four broke. As a result the 2 + 2 (high damping) layout could not be tested, and 2 + 1 was ruled out because it would pull the cart sideways.'));
  b.push(bullet('**Mouse mounting.** The mouse must be close enough to track and far enough not to touch. Vibration moved it between runs, and different tests worked best at different heights, so the operator re-adjusted it between most runs (Section 5.3). This made friction vary from run to run.'));
  b.push(bullet('**Homing by spring.** Using the preloaded spring to pull the disabled wall onto its end stop gave a repeatable zero without a limit switch.'));
  b.push(bullet('**Missed steps.** Fast steps toward −x missed steps at 15 000 mm/s², which first showed up as a wall position that no longer matched the command. The fix was a direction-dependent acceleration limit in firmware rather than a larger motor.'));
  return b;
};
