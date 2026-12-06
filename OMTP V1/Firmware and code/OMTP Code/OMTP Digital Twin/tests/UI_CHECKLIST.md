# OMTP Digital Twin: manual UI checklist (W-T9)

Open `OMTP_Digital_Twin.html` by double-clicking it, with Wi-Fi off. Tick each item once per browser
(Chrome, Edge, Firefox; Safari if available). `tests/run_browser_tests.py` automates the items marked (A).

| Browser / version | Date | Tester | Result |
|---|---|---|---|
| | | | |

## Opening
- [ ] (A) Opens from disk with no network and no console errors (F12 → Console), in under 2 s
- [ ] The animation plays at 0.25× and the fps meter shows about 60
- [ ] About shows the provenance, the team placeholder and the supported-browser line

## Top bar
- [ ] Preset: OMTP nominal, +100 g, −100 g, damper on (magnets appear), OSCAR ID 1; derived values update
- [ ] (A) Every built-in scenario applies without errors
- [ ] Scenario save (JSON downloads) → change something → load the file → state restored
- [ ] (A) Theme button cycles system → light → dark; plots and animation recolour
- [ ] (A) Export downloads the current tab's plots (PNG) and `OMTP_validation_table.csv`

## Animation band
- [ ] Play / pause, reset, scrub (paused), speed 0.05×–2×, exaggeration 1–20× (label "DISPLACEMENTS ×N")
- [ ] Force arrows toggle shows k₁(x_w − x) and −k₂x with values in N
- [ ] The belt idler sits just right of the cart (between the cart and the moving wall)
- [ ] Wheels and pulley rotate; the cart turns hatched red while stuck (friction on); the readout shows STUCK
- [ ] DC motor runaway scenario: the wall turns red at END STOP; the note explains the speed source
- [ ] Replay a rig run: the dashed "measured" cart moves beside the simulated one; "measured x" readout appears
- [ ] (A) Keyboard: Space, R, ← → (paused), 1–6, Esc

## Left column
- [ ] Subsystem cart / DC motor / sensor chain; disabled rows explain why on hover; with DC motor or sensor chain
      selected, the Cart parameters and Friction sections are greyed out with the reason shown
- [ ] Engaged / disengaged; actuator selector statement changes (prescribed / load feedback)
- [ ] Step (A, B, speed, accel, ideal), sine (amp, f, envelope), chirp (f₀, f₁, rate), replay (run list)
- [ ] An out-of-range input (e.g. accel 15000 toward −x) is clamped with an inline note
- [ ] Every parameter: slider, number entry, unit, source badge, ↺ reset; "Reset all to preset"
- [ ] Underdamped / Critical / Overdamped buttons
- [ ] Friction ON/OFF; equivalent viscous (X field appears, c_eq shown), Coulomb, smooth; F_c slider
- [ ] Sensor f_a, ζ_a, RC on/off, R, C (f_c readout); motor R, L, K_t, K_b, J, B (K_m, τ_m readout)
- [ ] Record auto length / manual T; Run button recomputes

## Tabs
- [ ] 1: RK4 vs closed-form check line and max |Δx|; damping cases free/step toggle and pole table
- [ ] 2: wall/cart plot, step table with "not reliably identifiable" for PO, torque check, rotor model plot,
      DC motor alone (ω, θ, FRFs), connected demo
- [ ] 3: subsystem selector, ratio/dB, log/linear, rig points (filled/hollow), click → pointwise readout,
      shift-click → table, likely order, s-plane hover info, describing function amplitude, simulated sweep
- [ ] 4: accelerometer/RC time and FRF, trade-off table, measured acceleration (central / SG, window),
      real-vs-reported demonstration (both selectors), friction study (simulated and rig), amplitude plots
- [ ] 5: run table (click selects), (A) import CSV, level M0–M3, overlay + residual + metrics with the Python
      column, ladder bars, validation table + discrepancies, cross-validation selectors, mass scaling
      (fill with model values), estimation table
- [ ] ƒ: FBDs, MathML renders (dots over x), substituted values follow the sliders

## Plots (any plot)
- [ ] Hover crosshair with values and units; drag zoom (flat drag = x only); double-click resets
- [ ] Legend click hides/shows a series; PNG and CSV buttons download

## Tour
- [ ] (A) "? Tour" runs through all steps, highlights each control, Back/Next/Skip work, Esc closes
