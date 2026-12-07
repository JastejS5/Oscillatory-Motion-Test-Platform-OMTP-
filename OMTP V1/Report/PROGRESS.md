# OMTP final report — progress file (for resuming)

Repo location of this folder: `OMTP V1/Report/`. Deliverable: `OMTP_Final_Report.docx` (Word, Lab 1–3 formatting:
Times New Roman, title page with name placeholders, Prepared for Dr. Farid Golnaraghi). Target 50–70 pages.

## User requirements (2026-12-07 01:15)
- Prof. Golnaraghi gave the group (names = placeholders) permission to deviate from the two standard project ideas
  (OSCAR Digital Twin, OSCAR Analog Twin).
- Include design philosophy, why components were chosen, overall idea; software philosophy.
- Give the path of the digital twin in the repo:
  `OMTP V1/Firmware and code/OMTP Code/OMTP Digital Twin/OMTP_Digital_Twin.html` (sources in `src/`).
- BOM: add magnets (DIYMAG 40x10x5 mm N52, 4 pcs, $10.49 CAD, all used) and copper bars (uxcell C110 3x12x230 mm,
  2 pcs, $21.99 CAD, all used). BOM PDF total was $335.19 used / $400.51 spend -> +$32.48 -> $367.67 / $433.00.
- Data may be cleaned (filters, outliers, drift). Magnet mass may be re-estimated.

## Data and method (analysis in the cloud kernel; raw data in data/runs, 100 files)
- Mouse data are sample-and-hold (~125 Hz PC polling): x interpolated between report instants, then zero-phase
  4th-order Butterworth low-pass at 25 Hz for the decay analysis.
- Decays (steps after the wall stops; free after release): alternating extrema; fd from linear fit of extremum
  times; regression x_{i+1} = a + b x_i + g s_i  ->  r = -b (half-cycle viscous ratio), e = equilibrium,
  Delta = Fc/k (Coulomb half-cycle shift). Runs with rms residual > 0.5 mm excluded (mouse slips / hard contact).

## Key results so far
- Mass scaling (24 decays, 4 configs, LSQ on 1/wn^2 = (m0+dm)/k):
  k = 399 ± 3 N/m, moving mass m0 = 229 ± 2 g (parts estimate 228 g), magnets+holders = 58 ± 1 g
  (N52 40x10x5 by density 2 x 15 g = 30 g; rest holders/fasteners). Added-mass (not negative-stiffness) hypothesis
  supported: (f_mag/f)^2 = 0.794 (light cart) vs 0.853 (heavy cart), as m/(m+dm) predicts.
- fd: nominal 6.65, +100 g 5.54, magnets 5.93, magnets+100 g 5.11 Hz.
- G = 0.511 ± 0.017 -> k1 ≈ 204, k2 ≈ 195 N/m.
- Coulomb Fc ≈ 0.14–0.20 N (k·Delta); viscous zeta 0.002–0.010 (eddy damper adds little viscous damping:
  c ≈ 0.14–0.21 N s/m with magnets vs 0.04–0.07 without). Linear envelope R² ≈ 0.998 >> exponential.
- Resonance amplitude explained by energy balance: X = (k1 Xin − 4Fc/π)/(c ω): P3 at 1.2 mm is below the
  Coulomb threshold (k1·1.2 mm ≈ 0.25 N vs 4Fc/π ≈ 0.26 N) -> peak 2.5; at 1.5 mm above -> peak 6.8.
- Commissioning-era params (omtp_nominal.json, k1+k2 = 276 with m = 0.228 ASSUMED) disagree; commissioning fn
  5.56–5.61 Hz matches the +100 g cart -> likely ballast on the cart then (ask user).

## Status (2026-12-07, draft 1 complete, 56 pages in LibreOffice, + TOC in Word)
- Report: `OMTP_Final_Report.docx`. Rebuild: copy `build/` (s0..s8 sections, common.js, results.json, runlist.txt,
  fig/ = figures/ + concept/wiring/render/twin screenshots, logo/p-000.png from the Lab 1 PDF) and run `node build.js`.
- Parameter set for the twin: `OMTP Code/host/params/omtp_paper_20261207.json` (committed).
- Open for the team: names/student numbers/section/date placeholders; re-pack the web twin with the paper runs;
  confirm the commissioning cart carried ~100 g ballast; weigh the magnet holders; equations are Word OMML
  (LibreOffice does not render them, Word does).

## Old status
- [x] sources gathered (brief, BOM, concept Rev 4, repo docs)  - [x] ringing/mass analysis
- [ ] FRF (sweeps, ramps), sines, twin replays  - [ ] figures  - [ ] report text + docx build  - [ ] check
