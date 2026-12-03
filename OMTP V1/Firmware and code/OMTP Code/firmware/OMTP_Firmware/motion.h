// ============================================================================
//  motion.h  —  wall motion controller (FW-1 .. FW-9, FW-17 .. FW-19)
// ============================================================================
#pragma once
#include <Arduino.h>

enum class MotionCmd : uint8_t { ENABLE, ZERO_MOTOR, JOG, GOTO, STEP, START, SINE, CHIRP, STOP, ESTOP };
enum class StopReason : uint8_t { COMMAND = 0, HOST_TIMEOUT = 1 };

struct MotionCommand {
  MotionCmd type;
  StopReason reason;  // STOP only
  uint8_t nargs;      // numeric arguments supplied
  float arg[4];
};

// Sets the ENA pin to "disabled", creates the stepper on core 1. Call from setup().
bool motionInit();

// Starts the 1 kHz motion task on core 1.
void motionStartTask();

// Queue a command for the motion task (called by the comms task). Non-blocking.
bool motionPost(const MotionCommand& cmd);

// Wall position in steps actually issued (FW-19). Call from core 1 only.
int32_t motionCurrentSteps();

// Name of the FastAccelStepper pulse driver in use (e.g. "MCPWM_PCNT").
const char* motionDriverName();

// True while the wall is (or is about to be) moving under a command that the
// host watchdog must be able to stop (FW-17).
bool motionStateNeedsHost(uint8_t state);
