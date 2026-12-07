// ============================================================================
//  protocol_defs.h  —  identifiers shared with the host (docs/PROTOCOL.md)
//  Keep in sync with host/omtp/protocol.py and host/omtp/simulator.py.
// ============================================================================
#pragma once
#include <stdint.h>

#define OMTP_FW_NAME "OMTP"
#define OMTP_FW_VERSION "2.5.0"
#define OMTP_PROTOCOL_VERSION 7  // v3: CHIRP; v4: SENSOR MOUSE|TOF (VL6180X); v5: START [speed] [accel];
                                 // v6: CFG HOME_OFFSET_MM; v7: CFG STEP_MAX_ACCEL_NEG_MM_S2

// Motion state, reported in every telemetry record (FW-15).
enum class MotionState : uint8_t {
  DRV_DISABLED = 0,    // "DISABLED": driver disabled, motor free (DISABLED is an Arduino macro)
  IDLE = 1,            // enabled, holding position
  JOG = 2,             // jogging
  MOVING = 3,          // positioning move (GOTO / to A / to zero before a sine)
  STEP_ARMED = 4,      // at A, waiting for START
  STEP_MOVING = 5,     // step A -> B in progress
  SINE_RAMP_UP = 6,    // sine, envelope ramping up
  SINE_STEADY = 7,     // sine at full amplitude
  SINE_RAMP_DOWN = 8,  // sine, envelope ramping down
  STOPPING = 9,        // controlled deceleration
};

static inline const char* motionStateName(MotionState s) {
  switch (s) {
    case MotionState::DRV_DISABLED: return "DISABLED";
    case MotionState::IDLE: return "IDLE";
    case MotionState::JOG: return "JOG";
    case MotionState::MOVING: return "MOVING";
    case MotionState::STEP_ARMED: return "STEP_ARMED";
    case MotionState::STEP_MOVING: return "STEP_MOVING";
    case MotionState::SINE_RAMP_UP: return "SINE_RAMP_UP";
    case MotionState::SINE_STEADY: return "SINE_STEADY";
    case MotionState::SINE_RAMP_DOWN: return "SINE_RAMP_DOWN";
    case MotionState::STOPPING: return "STOPPING";
  }
  return "UNKNOWN";
}

// Which sensor feeds x (command SENSOR MOUSE|TOF).
enum class SensorSource : uint8_t { MOUSE = 0, TOF = 1 };

// Fault flags, reported in every telemetry record (FW-15).
// Bits 0 and 3 describe the ACTIVE sensor (mouse or ToF).
namespace Flag {
// Protocol v2 (USB mouse sensor). Bits 2, 4 and 10 are no longer used.
constexpr uint32_t SENSOR_NOT_CONNECTED = 1u << 0;  // current: no mouse on the USB host port
constexpr uint32_t SENSOR_SATURATED = 1u << 1;      // latched: a mouse report hit its max value
constexpr uint32_t SENSOR_ERROR = 1u << 3;          // current: last USB transfer failed
constexpr uint32_t MOTOR_ZERO_INVALID = 1u << 5;  // current
constexpr uint32_t AT_TRAVEL_LIMIT = 1u << 6;     // current
constexpr uint32_t HOST_TIMEOUT = 1u << 7;        // latched
constexpr uint32_t TELEMETRY_OVERFLOW = 1u << 8;  // latched
constexpr uint32_t TRAJ_UNDERRUN = 1u << 9;       // latched

constexpr uint32_t LATCHED_MASK = SENSOR_SATURATED | HOST_TIMEOUT | TELEMETRY_OVERFLOW | TRAJ_UNDERRUN;
}  // namespace Flag
