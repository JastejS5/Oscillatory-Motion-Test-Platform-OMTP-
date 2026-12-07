// ============================================================================
//  config.h  —  OMTP FIRMWARE CONFIGURATION BLOCK
// ============================================================================
//
//  Requirements Rev 1.1, Section 3.2: "The following constants live in a
//  single, clearly marked configuration block at the top of the firmware so
//  they can be corrected after real testing."
//
//  HOW TO USE
//   * Edit the values below after calibration (Requirements Section 7), then
//     re-upload with the Arduino IDE (board: "ESP32S3 Dev Module", see the .ino for Tools settings).
//   * The host UI reads every value from the firmware when it connects
//     (GET_CONFIG, FW-16), so THIS FILE IS THE ONLY PLACE TO CHANGE THEM.
//   * Derived values (steps per mm, mm per mouse count, max motor RPM) are
//     computed in derived.h. Never enter them here.
//   * Out-of-range combinations are caught at compile time (static_assert in
//     derived.h), so a bad edit fails to build instead of misbehaving.
// ============================================================================
#pragma once
#include <Arduino.h>

// ---------------------------------------------------------------------------
//  Section 3.2 parameters (names and defaults exactly as in the requirements)
// ---------------------------------------------------------------------------

// Full steps per motor revolution (1.8 degree motor).
constexpr int MOTOR_STEPS_PER_REV = 200;

// Microstep setting. MUST match the TB6600 DIP switches SW1-SW3.
constexpr int MICROSTEPS = 16;  // changed 2026-12-05 (was 8)

// Wall travel per motor revolution: 20 teeth x 2 mm GT2 pitch.
// Calibrate (Sec. 7): command a long move, measure, scale by measured/commanded.
constexpr float MOTOR_MM_PER_REV = 40.00f;

// ---- Cart sensor: USB optical mouse (v2; the AS5600 is retired) -------------
// The mouse reads the cart directly. It can be plugged into the ESP32-S3's USB
// host pins (GPIO19/20, see pins.h) or into the PC ("PC mouse" sensor mode in
// the UI). Both modes use the values below, so calibrate once.

// Mouse resolution in counts per inch (the "DPI" printed on the mouse).
// mm per count = 25.4 / MOUSE_CPI.  Calibrate (Sec. 7): move the cart a known
// distance and scale by  MOUSE_CPI_new = MOUSE_CPI * reported / actual.
constexpr float MOUSE_CPI = 800.0f;

// Which mouse axis follows the cart: 1 = Y (forward/back, default), 0 = X.
constexpr int MOUSE_AXIS = 1;

// +1 or -1. Sign that makes the cart's +x match the wall's +x.
constexpr int SENSOR_DIRECTION = +1;

// Wall travel limit about the motor zero (+/-). Raised after testing.
constexpr float TRAVEL_LIMIT_MM = 35.0f;   // 2026-12-06: measured about the true centre (after homing), clearance included

// Wall speed limit. Raise toward ~450 mm/s once tested without skipped steps.
constexpr float MAX_SPEED_MM_S = 450.0f;   // raised 2026-12-02 (was 300); concept's usable ~0.45 m/s

// Wall acceleration limit. Set by calibration.
constexpr float MAX_ACCEL_MM_S2 = 8000.0f;  // raised 2026-12-02 (was 2000); motor handled it

// Step-response ceilings. Only the step move A -> B may go above MAX_SPEED_MM_S /
// MAX_ACCEL_MM_S2; the UI picks its speed and acceleration up to these
// (START <mm/s> <mm/s^2>). Jog, positioning moves, sine and ramp keep the MAX_ limits.
// Lost steps at these values make the wall position wrong: check the wall returns to
// its mark (Calibration 4) after trying a new speed / acceleration.
constexpr float STEP_MAX_SPEED_MM_S = 1000.0f;   // added 2026-12-05 for trial and error
constexpr float STEP_MAX_ACCEL_MM_S2 = 15000.0f;  // 2026-12-06: safe toward +x (TB6600 at 1.5 A, NEMA 23)
// Steps toward -x work against the spring: the motor skips steps at 15000 mm/s^2,
// 10000 has headroom. Ceiling for a step whose end B is below its start A.
constexpr float STEP_MAX_ACCEL_NEG_MM_S2 = 10000.0f;  // 2026-12-06

// Homing reference (not used by the firmware itself; reported to the host, whose
// scripted "home" uses it). With the driver disabled the spring pulls the wall onto
// its end stop within ~5 s; the true centre is HOME_OFFSET_MM from that stop in the
// -x direction. The host homes by: driver off, wait, driver on, zero at the stop,
// move -HOME_OFFSET_MM in moves inside the travel limit (re-zeroing after each), zero.
constexpr float HOME_OFFSET_MM = 40.0f;  // 2026-12-06: true centre chosen by the user (was 80; keeps clearance even in failure)

// Speed used by the jog arrows.
constexpr float JOG_SPEED_MM_S = 20.0f;

// Telemetry rate: x_cmd and the mouse position are sampled together at this rate.
// (The mouse itself reports at its USB polling rate, 125-1000 Hz.)
constexpr int SAMPLE_RATE_HZ = 1000;

// Logic level on the TB6600 ENA+ input that ENABLES the driver (LOW or HIGH).
// With ENA- on GND (common cathode, see wiring diagram) most TB6600s are
// enabled when ENA+ is LOW and release the motor when ENA+ is HIGH.
constexpr uint8_t ENABLE_ACTIVE_LEVEL = LOW;

// Total measurement delay between commanded wall position and measured cart
// position, used by the UI to correct phase (Sec. 6.4). Calibrate (Sec. 7).
constexpr float PHASE_DELAY_S = 0.0015f;  // mouse on the ESP32: sensor frame + USB poll; calibrate

// ---------------------------------------------------------------------------
//  Additional firmware settings (not in the Section 3.2 table)
// ---------------------------------------------------------------------------

// +1 or -1. Flips the DIR output if the wall moves the wrong way for +x.
// (Alternative to swapping a motor coil pair.)
constexpr int MOTOR_DIRECTION = +1;

// Speed and acceleration for positioning moves: to A before a step, to motor
// zero before a sine, and GOTO without an explicit speed. Jog also uses
// MOVE_ACCEL_MM_S2 to start and stop. Both are capped by the MAX_ limits.
constexpr float MOVE_SPEED_MM_S = 50.0f;
constexpr float MOVE_ACCEL_MM_S2 = 500.0f;

// Sine envelope ramp length in cycles (FW-7 requires at least 2).
constexpr int SINE_RAMP_CYCLES = 2;

// Fraction of the speed/acceleration limits a steady-state sine may use.
// The envelope ramps (including a STOP at the worst phase) add up to 4.0 %
// peak acceleration, so 0.95 keeps them inside MAX_SPEED_MM_S / MAX_ACCEL_MM_S2
// with >= 1 % to spare (FW-8, FW-18). Must be <= 0.96.
constexpr float SINE_LIMIT_MARGIN = 0.96f;  // largest allowed (ramps add <= 4.0 %)

// Highest accepted sine frequency (also the top of a frequency ramp).
constexpr float SINE_MAX_FREQ_HZ = 20.0f;

// Fastest accepted continuous frequency ramp (CHIRP), in Hz per second.
// Slow ramps (well below 0.1 Hz/s near resonance) approximate steady state.
constexpr float CHIRP_MAX_RATE_HZ_S = 5.0f;

// FW-17: if no line is received from the host for this long while the wall
// is moving, the motion is stopped (controlled). 0 disables the watchdog.
// The UI sends PING every 250 ms. (Manual testing: send "WD 0".)
constexpr uint32_t HOST_TIMEOUT_MS = 1000;

// USB serial baud rate (Requirements Sec. 8: 921600 for 1 kHz telemetry).
constexpr uint32_t SERIAL_BAUD = 921600;

// ---- Optional no-contact sensor: VL6180X time-of-flight (GPIO8/9) --------
// Selected with the UI's "ToF on ESP32" sensor mode (command SENSOR TOF).
// Range scaling: 1 = 0-255 mm... in practice 0-100 mm in 1 mm steps; 2 = up to
// ~200 mm in 2 mm steps; 3 = up to ~300 mm in 3 mm steps. Mount the sensor so
// the whole cart travel stays inside the range (+/-75 mm needs scaling 2).
constexpr int TOF_RANGE_SCALING = 2;
// Measurement period (multiple of 10 ms) and the longest time one measurement
// may take to converge (must be at least ~8 ms shorter than the period).
constexpr int TOF_PERIOD_MS = 20;
constexpr int TOF_MAX_CONVERGENCE_MS = 10;
// +1: x increases when the measured distance increases; -1: the opposite.
// Choose so the cart's +x matches the wall's +x.
constexpr int TOF_DIRECTION = +1;
// Scale correction from calibration (actual / reported travel).
constexpr float TOF_GAIN = 1.0f;
// Phase-delay correction in ToF mode (convergence + readout + averaging; calibrate).
constexpr float TOF_PHASE_DELAY_S = 0.012f;

// Phase-delay correction used instead of PHASE_DELAY_S when the mouse is on the
// PC ("PC mouse" sensor mode): adds Windows input latency and the PC/ESP32 clock
// mapping. Calibrate with the Calibration tab in that mode (Sec. 7).
constexpr float PC_MOUSE_PHASE_DELAY_S = 0.003f;
