// ============================================================================
//  derived.h  —  values computed from config.h (never edit by hand)
// ============================================================================
#pragma once
#include "config.h"

// Requirements Sec. 3.2: "Derived values (steps per mm, mm per sensor count,
// maximum motor RPM) are computed from these constants in code, never entered
// separately."

constexpr float STEPS_PER_MM =
    (float)(MOTOR_STEPS_PER_REV * MICROSTEPS) / MOTOR_MM_PER_REV;  // 80 at 16 microsteps, 40 mm/rev
constexpr float MM_PER_STEP = 1.0f / STEPS_PER_MM;                // 0.0125 mm
constexpr float MM_PER_COUNT = 25.4f / MOUSE_CPI;              // 0.03175 mm at 800 CPI
constexpr float MAX_MOTOR_RPM = MAX_SPEED_MM_S / MOTOR_MM_PER_REV * 60.0f;

// Limits expressed in steps (truncated toward zero so they never exceed the mm limit).
constexpr int32_t TRAVEL_LIMIT_STEPS = (int32_t)(TRAVEL_LIMIT_MM * STEPS_PER_MM);
constexpr uint32_t MAX_SPEED_STEPS_S = (uint32_t)(MAX_SPEED_MM_S * STEPS_PER_MM);
constexpr uint32_t MAX_ACCEL_STEPS_S2 = (uint32_t)(MAX_ACCEL_MM_S2 * STEPS_PER_MM);

constexpr uint32_t SAMPLE_PERIOD_US = 1000000UL / SAMPLE_RATE_HZ;

// ---- Compile-time sanity checks on config.h --------------------------------
static_assert(MOTOR_STEPS_PER_REV > 0, "MOTOR_STEPS_PER_REV must be > 0");
static_assert(MICROSTEPS == 1 || MICROSTEPS == 2 || MICROSTEPS == 4 || MICROSTEPS == 8 ||
                  MICROSTEPS == 16 || MICROSTEPS == 32,
              "MICROSTEPS must be a TB6600 setting (1,2,4,8,16,32)");
static_assert(MOTOR_MM_PER_REV > 0.0f, "MOTOR_MM_PER_REV must be > 0");
static_assert(MOUSE_CPI >= 100.0f && MOUSE_CPI <= 50000.0f, "MOUSE_CPI looks wrong");
static_assert(MOUSE_AXIS == 0 || MOUSE_AXIS == 1, "MOUSE_AXIS must be 0 (X) or 1 (Y)");
static_assert(PC_MOUSE_PHASE_DELAY_S >= 0.0f && PC_MOUSE_PHASE_DELAY_S < 0.1f, "PC_MOUSE_PHASE_DELAY_S looks wrong");
static_assert(SENSOR_DIRECTION == 1 || SENSOR_DIRECTION == -1, "SENSOR_DIRECTION must be +1 or -1");
static_assert(MOTOR_DIRECTION == 1 || MOTOR_DIRECTION == -1, "MOTOR_DIRECTION must be +1 or -1");
static_assert(TRAVEL_LIMIT_MM > 0.0f && TRAVEL_LIMIT_MM <= 75.0f,
              "TRAVEL_LIMIT_MM must be > 0 and inside the +/-75 mm hard stops");
static_assert(MAX_SPEED_MM_S > 0.0f, "MAX_SPEED_MM_S must be > 0");
static_assert(MAX_ACCEL_MM_S2 > 0.0f, "MAX_ACCEL_MM_S2 must be > 0");
static_assert(STEP_MAX_SPEED_MM_S >= MAX_SPEED_MM_S, "STEP_MAX_SPEED_MM_S must be >= MAX_SPEED_MM_S");
static_assert(STEP_MAX_ACCEL_MM_S2 >= MAX_ACCEL_MM_S2, "STEP_MAX_ACCEL_MM_S2 must be >= MAX_ACCEL_MM_S2");
static_assert(STEP_MAX_ACCEL_NEG_MM_S2 > 0.0f && STEP_MAX_ACCEL_NEG_MM_S2 <= STEP_MAX_ACCEL_MM_S2,
              "STEP_MAX_ACCEL_NEG_MM_S2 must be > 0 and <= STEP_MAX_ACCEL_MM_S2");
static_assert(HOME_OFFSET_MM >= 0.0f && HOME_OFFSET_MM <= 200.0f, "HOME_OFFSET_MM looks wrong");
// FastAccelStepper on the ESP32 generates at most ~200 kHz of step pulses
static_assert(STEP_MAX_SPEED_MM_S * STEPS_PER_MM <= 200000.0f, "STEP_MAX_SPEED_MM_S is beyond the step-pulse rate");
static_assert(JOG_SPEED_MM_S > 0.0f && JOG_SPEED_MM_S <= MAX_SPEED_MM_S,
              "JOG_SPEED_MM_S must be > 0 and <= MAX_SPEED_MM_S");
static_assert(MOVE_SPEED_MM_S > 0.0f && MOVE_SPEED_MM_S <= MAX_SPEED_MM_S,
              "MOVE_SPEED_MM_S must be > 0 and <= MAX_SPEED_MM_S");
static_assert(MOVE_ACCEL_MM_S2 > 0.0f && MOVE_ACCEL_MM_S2 <= MAX_ACCEL_MM_S2,
              "MOVE_ACCEL_MM_S2 must be > 0 and <= MAX_ACCEL_MM_S2");
static_assert(SAMPLE_RATE_HZ >= 100 && SAMPLE_RATE_HZ <= 2000,
              "SAMPLE_RATE_HZ must be 100..2000");
static_assert(1000000 % SAMPLE_RATE_HZ == 0, "SAMPLE_RATE_HZ must divide 1 MHz exactly");
static_assert(ENABLE_ACTIVE_LEVEL == LOW || ENABLE_ACTIVE_LEVEL == HIGH,
              "ENABLE_ACTIVE_LEVEL must be LOW or HIGH");
static_assert(PHASE_DELAY_S >= 0.0f && PHASE_DELAY_S < 0.05f, "PHASE_DELAY_S looks wrong");
static_assert(SINE_RAMP_CYCLES >= 2, "FW-7: the sine ramp must last at least two cycles");
static_assert(SINE_LIMIT_MARGIN > 0.5f && SINE_LIMIT_MARGIN <= 0.96f,
              "SINE_LIMIT_MARGIN must leave >= 4 % head-room for the envelope ramps (worst case 1.040)");
static_assert(SINE_MAX_FREQ_HZ > 0.0f && SINE_MAX_FREQ_HZ <= 50.0f, "SINE_MAX_FREQ_HZ out of range");
static_assert(TOF_RANGE_SCALING >= 1 && TOF_RANGE_SCALING <= 3, "TOF_RANGE_SCALING must be 1, 2 or 3");
static_assert(TOF_PERIOD_MS >= 10 && TOF_PERIOD_MS <= 2550 && TOF_PERIOD_MS % 10 == 0,
              "TOF_PERIOD_MS must be a multiple of 10 ms (10..2550)");
static_assert(TOF_MAX_CONVERGENCE_MS >= 1 && TOF_MAX_CONVERGENCE_MS + 8 <= TOF_PERIOD_MS,
              "TOF_MAX_CONVERGENCE_MS must leave ~8 ms of the period for readout");
static_assert(TOF_DIRECTION == 1 || TOF_DIRECTION == -1, "TOF_DIRECTION must be +1 or -1");
static_assert(TOF_GAIN > 0.5f && TOF_GAIN < 2.0f, "TOF_GAIN looks wrong");
static_assert(TOF_PHASE_DELAY_S >= 0.0f && TOF_PHASE_DELAY_S < 0.2f, "TOF_PHASE_DELAY_S looks wrong");
static_assert(CHIRP_MAX_RATE_HZ_S > 0.0f && CHIRP_MAX_RATE_HZ_S <= 50.0f, "CHIRP_MAX_RATE_HZ_S out of range");
// Step rate must stay well inside what the ESP32 MCPWM driver can generate.
static_assert(MAX_SPEED_STEPS_S <= 100000, "MAX_SPEED_MM_S x STEPS_PER_MM exceeds 100 kHz");
