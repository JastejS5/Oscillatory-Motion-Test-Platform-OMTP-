// ============================================================================
//  motion.cpp  —  wall motion controller
// ============================================================================
//  * Step pulses are generated in ESP32 hardware by FastAccelStepper (MCPWM).
//  * Jog / positioning / step input use the library's ramp generator.
//  * The sinusoid is streamed with moveTimed(): 2 ms segments evaluated on the
//    step queue's own tick timeline with ~10 ms look-ahead. Direction-change
//    pauses injected by the library are added to that timeline, so the
//    trajectory never drifts.
//  * Every limit is enforced here (FW-3, FW-8, FW-18); the UI only mirrors it.
// ============================================================================
#include "motion.h"

#include <FastAccelStepper.h>
#include <math.h>

#include "config.h"
#include "derived.h"
#include "esp_timer.h"
#include "pins.h"
#include "protocol_defs.h"
#include "shared.h"

namespace {

constexpr UBaseType_t MOTION_TASK_PRIORITY = 15;  // below sensor (20) and FastAccelStepper (24)
constexpr uint32_t MOTION_TASK_STACK = 6144;
constexpr BaseType_t MOTION_CORE = 1;              // same core as the step ISR and sampler
constexpr UBaseType_t CMD_QUEUE_LEN = 16;

// Sine streaming
constexpr uint32_t SEG_TICKS = TICKS_PER_S / 500;        // 2 ms per segment
constexpr uint32_t LOOKAHEAD_TICKS = TICKS_PER_S / 100;  // keep >= 10 ms queued
constexpr int MAX_SEGMENTS_PER_PASS = 12;
// Most steps a 2 ms segment may contain at MAX_SPEED (+1 for position rounding).
constexpr int32_t MAX_STEPS_PER_SEG =
    (int32_t)(((uint64_t)MAX_SPEED_STEPS_S * SEG_TICKS + TICKS_PER_S - 1) / TICKS_PER_S) + 1;
static_assert(MAX_STEPS_PER_SEG < 255, "a sine segment must fit one queue command");

FastAccelStepperEngine s_engine;
FastAccelStepper* s_stepper = nullptr;
QueueHandle_t s_cmdQueue = nullptr;

MotionState s_state = MotionState::DRV_DISABLED;

enum class Pending : uint8_t { NONE, ARM_STEP, START_SINE };
Pending s_pending = Pending::NONE;  // what to do when a positioning move ends
bool s_stoppingFromJog = false;

int32_t s_stepA = 0;
int32_t s_stepB = 0;

struct SineRun {
  double amp_mm = 0.0;
  double freq_hz = 0.0;
  double omega = 0.0;
  uint32_t cycles = 0;        // full-amplitude cycles; 0 = until STOP
  double ramp_s = 0.0;        // envelope ramp duration = SINE_RAMP_CYCLES / f
  double steady_end_s = 0.0;  // automatic ramp-down start (cycles > 0)
  uint64_t t_plan_ticks = 0;  // queue timeline: end of the commands queued so far
  bool started = false;
  bool ramping_down = false;
  double down_t0 = 0.0;       // ramp-down start time and envelope value / slope there
  double down_e0 = 0.0;
  double down_de0 = 0.0;
  double down_T = 0.0;        // ramp-down duration (sine: ramp_s; chirp: cycles at the current f)
  bool feed_done = false;
  // ---- continuous frequency ramp (CHIRP) ----
  bool chirp = false;
  double f0 = 0.0, f1 = 0.0;  // start / end frequency [Hz]
  double k = 0.0;             // signed sweep rate [Hz/s]
  double rate = 0.0;          // |k|
  double blend_s = 0.0;       // the rate eases in / out over this time at both ends
  double sweep_s = 0.0;       // sweep duration (after the ramp-up)
  double amp_req = 0.0;       // requested amplitude (reduced per frequency)
};
SineRun s_sine;
int s_sineRetries = 0;  // positioning retries before a sine (see beginSine)

// ---------------------------------------------------------------------------
//  Small helpers
// ---------------------------------------------------------------------------
inline int32_t mmToSteps(double mm) { return (int32_t)lround(mm * (double)STEPS_PER_MM); }  // FW-1
inline double stepsToMm(int32_t steps) { return (double)steps * (double)MM_PER_STEP; }
inline long long nowUs() { return (long long)esp_timer_get_time(); }

void setState(MotionState ns) {
  if (ns == s_state) return;
  MotionState old = s_state;
  s_state = ns;
  g_motionState = (uint8_t)ns;
  postLine("EVT STATE from=%u to=%u name=%s", (unsigned)old, (unsigned)ns, motionStateName(ns));
}

void setZeroValid(bool valid) {
  g_motorZeroValid = valid;
  flagAssign(Flag::MOTOR_ZERO_INVALID, !valid);
}

void driverOutput(bool enable) {
  const uint8_t inactive = (ENABLE_ACTIVE_LEVEL == LOW) ? HIGH : LOW;
  digitalWrite(PIN_ENA, enable ? ENABLE_ACTIVE_LEVEL : inactive);
  g_driverEnabled = enable;
}

bool requireEnabled(const char* cmd) {
  if (!g_driverEnabled) {
    postLine("ERR %s DRIVER_DISABLED", cmd);
    return false;
  }
  return true;
}

// FW-5: motion commands are refused until the motor zero is set again.
bool requireZero(const char* cmd) {
  if (!g_motorZeroValid) {
    postLine("ERR %s ZERO_INVALID", cmd);
    return false;
  }
  return true;
}

void replyBusy(const char* cmd) {
  postLine("ERR %s BUSY state=%s", cmd, motionStateName(s_state));
}

// FW-3: clamp a commanded position to +/-TRAVEL_LIMIT_MM and report it.
float clampPosition(const char* param, float mm) {
  if (mm > TRAVEL_LIMIT_MM || mm < -TRAVEL_LIMIT_MM) {
    float applied = (mm > 0.0f) ? TRAVEL_LIMIT_MM : -TRAVEL_LIMIT_MM;
    postLine("EVT CLAMP param=%s requested=%.4f applied=%.4f reason=TRAVEL_LIMIT", param, mm, applied);
    return applied;
  }
  return mm;
}

// FW-3: clamp a commanded speed to MAX_SPEED_MM_S and report it.
float clampSpeed(const char* param, float v) {
  if (v > MAX_SPEED_MM_S) {
    postLine("EVT CLAMP param=%s requested=%.4f applied=%.4f reason=MAX_SPEED", param, v, MAX_SPEED_MM_S);
    return MAX_SPEED_MM_S;
  }
  return v;
}

// Speed / acceleration for the ramp generator, never above the limits (FW-18).
// Only the step move passes the higher STEP_MAX_ ceilings.
void configureRamp(float speed_mm_s, float accel_mm_s2, float vmax = MAX_SPEED_MM_S, float amax = MAX_ACCEL_MM_S2) {
  float v = fminf(speed_mm_s, vmax);
  float a = fminf(accel_mm_s2, amax);
  uint32_t hz = (uint32_t)(v * STEPS_PER_MM);  // truncation: never above the limit
  uint32_t acc = (uint32_t)(a * STEPS_PER_MM);
  if (hz < 1) hz = 1;
  if (acc < 1) acc = 1;
  s_stepper->setSpeedInHz(hz);
  s_stepper->setAcceleration((int32_t)acc);
}

bool startMoveTo(int32_t target, float speed_mm_s, float accel_mm_s2, float vmax = MAX_SPEED_MM_S,
                 float amax = MAX_ACCEL_MM_S2) {
  if (target > TRAVEL_LIMIT_STEPS) target = TRAVEL_LIMIT_STEPS;  // belt and braces
  if (target < -TRAVEL_LIMIT_STEPS) target = -TRAVEL_LIMIT_STEPS;
  configureRamp(speed_mm_s, accel_mm_s2, vmax, amax);
  MoveResultCode rc = s_stepper->moveTo(target);
  if (rc != MOVE_OK) {
    postLine("EVT FAULT code=MOVE_REJECTED detail=%s", toString(rc));
    return false;
  }
  return true;
}

// Stops pulses at once (used only together with disabling the driver).
void haltImmediate() {
  if (s_stepper->isRunning()) {
    s_stepper->forceStopAndNewPosition(s_stepper->getCurrentPosition());
  }
  s_sine = SineRun();
  s_pending = Pending::NONE;
}

// ---------------------------------------------------------------------------
//  Sinusoidal input (FW-7, FW-8)
// ---------------------------------------------------------------------------

// Envelope e(t) in [0,1] and its derivative. See docs/PROTOCOL.md "Sine envelope".
double envelope(double t, double* de) {
  if (s_sine.ramping_down) {
    const double T = s_sine.down_T;
    double s = (t - s_sine.down_t0) / T;
    if (s >= 1.0) {
      *de = 0.0;
      return 0.0;
    }
    if (s < 0.0) s = 0.0;
    const double s2 = s * s, s3 = s2 * s;
    const double h00 = 2.0 * s3 - 3.0 * s2 + 1.0;
    const double h10 = s3 - 2.0 * s2 + s;
    const double dh00 = (6.0 * s2 - 6.0 * s) / T;
    const double dh10 = (3.0 * s2 - 4.0 * s + 1.0) / T;
    *de = dh00 * s_sine.down_e0 + dh10 * T * s_sine.down_de0;
    return h00 * s_sine.down_e0 + h10 * T * s_sine.down_de0;
  }
  const double T = s_sine.ramp_s;
  if (t < T) {
    const double u = M_PI * t / T;
    *de = 0.5 * M_PI / T * sin(u);
    return 0.5 * (1.0 - cos(u));
  }
  *de = 0.0;
  return 1.0;
}

// --- Continuous frequency ramp (CHIRP) --------------------------------------
// After a ramp-up at f0 the frequency moves linearly from f0 to f1 at `rate`
// Hz/s; the rate eases in and out over `blend_s` (smoothstep) so the amplitude
// never changes abruptly. The amplitude follows the frequency: at every f it is
// the largest one that keeps speed and acceleration inside the limits,
// including the extra terms a sweep adds (u = 2*pi*rate / w^2):
//   v <= A w (1 + 2u),   a <= A w^2 (1 + 5.5u + 6u^2)
// combined with a smooth minimum (p = 6, always <= the true minimum) so A(f)
// has no kinks. Checked numerically over f 0.3-20 Hz, 0.05-5 Hz/s, STOP at
// any time: peak speed <= 0.93 and acceleration <= 0.995 of the limits.
double chirpAmp(double f) {
  const double w = 2.0 * M_PI * f;
  const double u = 2.0 * M_PI * s_sine.rate / (w * w);
  const double aV = SINE_LIMIT_MARGIN * MAX_SPEED_MM_S / (w * (1.0 + 2.0 * u));
  const double aA = SINE_LIMIT_MARGIN * MAX_ACCEL_MM_S2 / (w * w * (1.0 + 5.5 * u + 6.0 * u * u));
  const double sum = pow(s_sine.amp_req, -6.0) + pow((double)TRAVEL_LIMIT_MM, -6.0) + pow(aV, -6.0) + pow(aA, -6.0);
  return pow(sum, -1.0 / 6.0);
}

// Frequency [Hz] and phase [cycles] at time t of a chirp (continuous at every join).
void chirpFreqPhase(double t, double* f, double* cyc) {
  const double f0 = s_sine.f0, f1 = s_sine.f1, k = s_sine.k, tb = s_sine.blend_s, Ts = s_sine.sweep_s;
  const double Tr = s_sine.ramp_s;
  if (t < Tr) {
    *f = f0;
    *cyc = f0 * t;
    return;
  }
  const double c0 = f0 * Tr;
  const double tau = t - Tr;
  if (tau >= Ts) {
    *f = f1;
    *cyc = c0 + 0.5 * (f0 + f1) * Ts + f1 * (tau - Ts);
  } else if (tau < tb) {
    const double u = tau / tb;
    *f = f0 + k * tb * (u * u * u - 0.5 * u * u * u * u);
    *cyc = c0 + f0 * tau + k * tb * tb * (0.25 * u * u * u * u - 0.1 * u * u * u * u * u);
  } else if (tau <= Ts - tb) {
    *f = f0 + 0.5 * k * tb + k * (tau - tb);
    *cyc = c0 + f0 * tau + 0.15 * k * tb * tb + 0.5 * k * tb * (tau - tb) + 0.5 * k * (tau - tb) * (tau - tb);
  } else {
    const double r = Ts - tau;
    const double v = r / tb;
    *f = f1 - k * tb * (v * v * v - 0.5 * v * v * v * v);
    *cyc = c0 + 0.5 * (f0 + f1) * Ts - (f1 * r - k * tb * tb * (0.25 * v * v * v * v - 0.1 * v * v * v * v * v));
  }
}

double sineTargetMm(double t) {
  double de;
  const double e = envelope(t, &de);
  if (s_sine.chirp) {
    double f, cyc;
    chirpFreqPhase(t, &f, &cyc);
    cyc -= floor(cyc);  // keep the sine argument small (long chirps reach thousands of cycles)
    return chirpAmp(f) * e * sin(2.0 * M_PI * cyc);
  }
  return s_sine.amp_mm * e * sin(s_sine.omega * t);
}

// Begin the ramp-down at queue time t_d, continuing the current envelope value
// and slope so the commanded velocity never jumps (FW-7, FW-9).
void beginRampDown(double t_d, const char* reason) {
  if (s_sine.ramping_down) return;
  double de0;
  const double e0 = envelope(t_d, &de0);
  s_sine.down_t0 = t_d;
  s_sine.down_e0 = e0;
  s_sine.down_de0 = de0;
  s_sine.down_T = s_sine.ramp_s;
  if (s_sine.chirp) {
    // the sweep keeps running while the envelope ramps down over SINE_RAMP_CYCLES
    // cycles of the frequency reached at t_d
    double f, cyc;
    chirpFreqPhase(t_d, &f, &cyc);
    s_sine.down_T = (double)SINE_RAMP_CYCLES / f;
  }
  s_sine.ramping_down = true;
  setState(MotionState::SINE_RAMP_DOWN);
  postLine("EVT SINE_RAMP_DOWN t_us=%lld reason=%s", nowUs(), reason);
}

void finishSine() {
  setState(MotionState::IDLE);
  postLine("EVT SINE_DONE t_us=%lld x_cmd=%.4f", nowUs(), stepsToMm(s_stepper->getCurrentPosition()));
  s_sine = SineRun();
}

// Internal error while streaming: stop adding segments; the queued ~10 ms run out.
// NOTE: deliberately no forceStop() here. forceStop() leaves an "immediate stop"
// flag in the idle ramp generator that would silently swallow the next
// moveTo() to the same target (FastAccelStepper RampGenerator::getNextCommand).
void abortSine(const char* code, const char* detail) {
  postLine("EVT FAULT code=%s detail=%s", code, detail);
  s_sine = SineRun();
  s_stoppingFromJog = false;
  setState(MotionState::STOPPING);
}

// Keep the hardware step queue filled with 2 ms segments of the trajectory.
void feedSine() {
  if (s_sine.feed_done) {
    if (!s_stepper->isRunning()) finishSine();
    return;
  }
  for (int i = 0; i < MAX_SEGMENTS_PER_PASS; i++) {
    if (s_sine.started && s_stepper->hasTicksInQueue(LOOKAHEAD_TICKS)) break;

    const double t0 = (double)s_sine.t_plan_ticks / (double)TICKS_PER_S;

    if (!s_sine.ramping_down) {
      if (s_state == MotionState::SINE_RAMP_UP && t0 >= s_sine.ramp_s) {
        setState(MotionState::SINE_STEADY);
        postLine("EVT SINE_STEADY t_us=%lld", nowUs());
      }
      if (s_sine.cycles > 0 && t0 >= s_sine.steady_end_s) {
        beginRampDown(s_sine.steady_end_s, "CYCLES_DONE");
      }
      if (s_sine.chirp && t0 >= s_sine.ramp_s + s_sine.sweep_s) {
        beginRampDown(s_sine.ramp_s + s_sine.sweep_s, "SWEEP_DONE");
      }
    }
    if (s_sine.ramping_down && t0 >= s_sine.down_t0 + s_sine.down_T &&
        s_stepper->getPositionAfterCommandsCompleted() == 0) {
      s_sine.feed_done = true;  // envelope is zero and the wall is back at motor zero
      break;
    }

    const double t1 = (double)(s_sine.t_plan_ticks + SEG_TICKS) / (double)TICKS_PER_S;
    int32_t target = mmToSteps(sineTargetMm(t1));
    if (target > TRAVEL_LIMIT_STEPS) target = TRAVEL_LIMIT_STEPS;  // cannot happen (A <= limit)
    if (target < -TRAVEL_LIMIT_STEPS) target = -TRAVEL_LIMIT_STEPS;
    const int32_t delta = target - s_stepper->getPositionAfterCommandsCompleted();
    // Speed guard (FW-18): with FW-8 the trajectory never needs more steps per
    // segment than MAX_SPEED allows (+1 for rounding). Anything larger means the
    // wall was not where the trajectory assumed: abort instead of jumping.
    if (delta > MAX_STEPS_PER_SEG || delta < -MAX_STEPS_PER_SEG) {
      abortSine("SINE_SPEED_GUARD", "SEGMENT_EXCEEDS_MAX_SPEED");
      return;
    }

    const bool wasEmpty = s_stepper->isQueueEmpty();
    uint32_t actual = 0;
    const MoveTimedResultCode rc = s_stepper->moveTimed((int16_t)delta, SEG_TICKS, &actual, true);
    const bool accepted = rc == MOVE_TIMED_OK || rc == MOVE_TIMED_EMPTY ||
                          rc == MoveTimedResultCode::DirChangePauseInjected ||
                          rc == MoveTimedResultCode::DirPin2msPauseAdded;
    if (accepted && wasEmpty && s_sine.started) {
      // The queue ran dry: the motion paused briefly. Data stay valid (x_cmd is
      // the steps actually issued) but the sine is distorted, so flag it.
      if (!(g_flags.load() & Flag::TRAJ_UNDERRUN)) {
        postLine("EVT FAULT code=TRAJ_UNDERRUN t_us=%lld", nowUs());
      }
      flagSet(Flag::TRAJ_UNDERRUN);
    }
    if (rc == MOVE_TIMED_OK || rc == MOVE_TIMED_EMPTY) {
      s_sine.started = true;
      s_sine.t_plan_ticks += actual;
    } else if (rc == MoveTimedResultCode::DirChangePauseInjected ||
               rc == MoveTimedResultCode::DirPin2msPauseAdded) {
      // A direction-change pause was queued instead; it consumes queue time.
      // Re-evaluate the trajectory at the later time on the next iteration.
      s_sine.started = true;
      s_sine.t_plan_ticks += actual;
    } else if ((int8_t)rc > 0) {
      break;  // queue busy: try again next millisecond
    } else {
      abortSine("SINE_QUEUE", toString(rc));
      return;
    }
  }
}

void beginSine() {
  // The sine runs about motor zero; never start it from anywhere else (the
  // first segment would otherwise jump). Retry the positioning move once.
  if (s_stepper->getPositionAfterCommandsCompleted() != 0 || s_stepper->isRunning()) {
    if (s_sineRetries++ < 2 && startMoveTo(0, MOVE_SPEED_MM_S, MOVE_ACCEL_MM_S2)) {
      s_pending = Pending::START_SINE;
      setState(MotionState::MOVING);
      return;
    }
    postLine("EVT FAULT code=SINE_NOT_AT_ZERO x_cmd=%.4f", stepsToMm(s_stepper->getCurrentPosition()));
    s_sine = SineRun();
    setState(MotionState::IDLE);
    return;
  }
  if (s_stepper->areCommandsSuspended()) {
    s_stepper->resumeCommands();  // re-arm after an earlier forceStopAndNewPosition()
  }
  s_sine.t_plan_ticks = 0;
  s_sine.started = false;
  s_sine.ramping_down = false;
  s_sine.feed_done = false;
  setState(MotionState::SINE_RAMP_UP);
  if (s_sine.chirp) {
    postLine("EVT CHIRP_START t_us=%lld f0=%.4f f1=%.4f rate=%.4f amp_f0=%.4f amp_f1=%.4f ramp_s=%.4f sweep_s=%.4f",
             nowUs(), s_sine.f0, s_sine.f1, s_sine.rate, chirpAmp(s_sine.f0), chirpAmp(s_sine.f1), s_sine.ramp_s,
             s_sine.sweep_s);
  } else {
    postLine("EVT SINE_START t_us=%lld amp=%.4f f=%.4f cycles=%lu", nowUs(), s_sine.amp_mm, s_sine.freq_hz,
             (unsigned long)s_sine.cycles);
  }
  feedSine();
}

// ---------------------------------------------------------------------------
//  Step input (FW-6)
// ---------------------------------------------------------------------------
void armStep() {
  setState(MotionState::STEP_ARMED);
  postLine("EVT STEP_ARMED a=%.4f b=%.4f", stepsToMm(s_stepA), stepsToMm(s_stepB));
}

// ---------------------------------------------------------------------------
//  Command handling
// ---------------------------------------------------------------------------
void cmdEnable(const MotionCommand& c) {
  if (c.nargs < 1) {
    postLine("ERR EN BAD_ARGS");
    return;
  }
  if (c.arg[0] != 0.0f) {
    if (!g_driverEnabled) {
      haltImmediate();
      s_stepper->setCurrentPosition(0);
      driverOutput(true);
      setZeroValid(false);  // position unknown until "Set motor zero" (FW-5)
      setState(MotionState::IDLE);
    }
    postLine("EVT DRIVER enabled=1 zero_valid=%d", g_motorZeroValid ? 1 : 0);
    postLine("OK EN enabled=1");
  } else {
    const bool wasActive = (s_state != MotionState::DRV_DISABLED && s_state != MotionState::IDLE);
    haltImmediate();
    driverOutput(false);
    setZeroValid(false);  // FW-5
    if (wasActive) postLine("EVT STOPPING reason=DISABLE");
    setState(MotionState::DRV_DISABLED);
    postLine("EVT DRIVER enabled=0 zero_valid=0");
    postLine("OK EN enabled=0");
  }
}

void cmdZeroMotor() {
  if (!requireEnabled("ZERO_MOTOR")) return;
  if (s_state != MotionState::IDLE) {
    replyBusy("ZERO_MOTOR");
    return;
  }
  s_stepper->setCurrentPosition(0);  // FW-2
  setZeroValid(true);
  postLine("EVT ZERO_MOTOR");
  postLine("OK ZERO_MOTOR");
}

void cmdJog(const MotionCommand& c) {
  if (c.nargs < 1) {
    postLine("ERR JOG BAD_ARGS");
    return;
  }
  const int dir = (c.arg[0] > 0.5f) ? 1 : ((c.arg[0] < -0.5f) ? -1 : 0);

  if (dir == 0) {  // release: decelerate and hold (FW-4)
    if (s_state == MotionState::JOG) {
      s_stepper->stopMove();
      s_stoppingFromJog = true;
      setState(MotionState::STOPPING);
    }
    postLine("OK JOG dir=0");
    return;
  }
  if (!requireEnabled("JOG")) return;
  if (s_state == MotionState::STEP_ARMED) {
    s_pending = Pending::NONE;
    postLine("EVT STEP_CANCELLED");
    setState(MotionState::IDLE);
  }
  const bool canJog = s_state == MotionState::IDLE || s_state == MotionState::JOG ||
                      (s_state == MotionState::STOPPING && s_stoppingFromJog);
  if (!canJog) {
    replyBusy("JOG");
    return;
  }

  configureRamp(JOG_SPEED_MM_S, MOVE_ACCEL_MM_S2);
  if (g_motorZeroValid) {
    // Soft limit: the ramp generator decelerates to stop exactly at the limit.
    const int32_t target = (dir > 0) ? TRAVEL_LIMIT_STEPS : -TRAVEL_LIMIT_STEPS;
    const int32_t pos = s_stepper->getCurrentPosition();
    if ((dir > 0 && pos >= target) || (dir < 0 && pos <= target)) {
      if (s_state == MotionState::JOG) {  // was jogging the other way: stop it
        s_stepper->stopMove();
        s_stoppingFromJog = true;
        setState(MotionState::STOPPING);
      }
      postLine("EVT LIMIT x_cmd=%.4f", stepsToMm(pos));
      postLine("OK JOG dir=%d at_limit=1", dir);
      return;
    }
    const MoveResultCode rc = s_stepper->moveTo(target);
    if (rc != MOVE_OK) {
      postLine("ERR JOG INTERNAL detail=%s", toString(rc));
      return;
    }
  } else {
    // No valid zero: the soft limit cannot be applied (operator is finding the
    // centre before "Set motor zero"). Slow, unlimited jog.
    const MoveResultCode rc = (dir > 0) ? s_stepper->runForward() : s_stepper->runBackward();
    if (rc != MOVE_OK) {
      postLine("ERR JOG INTERNAL detail=%s", toString(rc));
      return;
    }
    postLine("EVT JOG_UNLIMITED");
  }
  s_stoppingFromJog = false;
  setState(MotionState::JOG);
  postLine("OK JOG dir=%d", dir);
}

void cmdGoto(const MotionCommand& c) {
  if (!requireEnabled("GOTO") || !requireZero("GOTO")) return;
  if (s_state != MotionState::IDLE) {
    replyBusy("GOTO");
    return;
  }
  if (c.nargs < 1) {
    postLine("ERR GOTO BAD_ARGS");
    return;
  }
  const float x = clampPosition("x", c.arg[0]);
  float v = MOVE_SPEED_MM_S;
  if (c.nargs >= 2) {
    if (!(c.arg[1] > 0.0f)) {
      postLine("ERR GOTO BAD_ARGS detail=SPEED_MUST_BE_POSITIVE");
      return;
    }
    v = clampSpeed("speed", c.arg[1]);
  }
  if (!startMoveTo(mmToSteps(x), v, MOVE_ACCEL_MM_S2)) {
    postLine("ERR GOTO INTERNAL");
    return;
  }
  s_pending = Pending::NONE;
  setState(MotionState::MOVING);
  postLine("OK GOTO x=%.4f speed=%.4f", stepsToMm(mmToSteps(x)), v);
}

void cmdStep(const MotionCommand& c) {
  if (!requireEnabled("STEP") || !requireZero("STEP")) return;
  if (s_state != MotionState::IDLE && s_state != MotionState::STEP_ARMED) {
    replyBusy("STEP");
    return;
  }
  if (c.nargs < 2) {
    postLine("ERR STEP BAD_ARGS");
    return;
  }
  const float a = clampPosition("a", c.arg[0]);
  const float b = clampPosition("b", c.arg[1]);
  const int32_t sa = mmToSteps(a);
  const int32_t sb = mmToSteps(b);
  if (sa == sb) {
    postLine("ERR STEP BAD_ARGS detail=A_EQUALS_B");
    return;
  }
  s_stepA = sa;
  s_stepB = sb;
  postLine("OK STEP a=%.4f b=%.4f", stepsToMm(sa), stepsToMm(sb));
  if (s_stepper->getCurrentPosition() == s_stepA) {
    s_pending = Pending::NONE;
    armStep();
  } else if (startMoveTo(s_stepA, MOVE_SPEED_MM_S, MOVE_ACCEL_MM_S2)) {
    s_pending = Pending::ARM_STEP;
    setState(MotionState::MOVING);
  }
}

void cmdStart(const MotionCommand& c) {
  if (s_state != MotionState::STEP_ARMED) {
    postLine("ERR START NOT_ARMED state=%s", motionStateName(s_state));
    return;
  }
  if (!requireEnabled("START") || !requireZero("START")) return;
  // FW-6: move to B, by default at MAX_SPEED_MM_S and MAX_ACCEL_MM_S2; the host may
  // choose its own speed / acceleration up to the step ceilings (protocol v5).
  float v = MAX_SPEED_MM_S;
  float a = MAX_ACCEL_MM_S2;
  if (c.nargs >= 1) v = c.arg[0];
  if (c.nargs >= 2) a = c.arg[1];
  if (!(v > 0.0f) || !(a > 0.0f)) {
    postLine("ERR START BAD_ARGS detail=SPEED_AND_ACCEL_MUST_BE_POSITIVE");
    return;
  }
  if (v > STEP_MAX_SPEED_MM_S) {
    postLine("EVT CLAMP param=speed requested=%.4f applied=%.4f reason=STEP_MAX_SPEED", v, STEP_MAX_SPEED_MM_S);
    v = STEP_MAX_SPEED_MM_S;
  }
  // toward -x the motor works against the spring: a lower ceiling (v7)
  const bool negative = s_stepB < s_stepA;
  const float aMax = negative ? STEP_MAX_ACCEL_NEG_MM_S2 : STEP_MAX_ACCEL_MM_S2;
  if (a > aMax) {
    postLine("EVT CLAMP param=accel requested=%.4f applied=%.4f reason=%s", a, aMax,
             negative ? "STEP_MAX_ACCEL_NEG" : "STEP_MAX_ACCEL");
    a = aMax;
  }
  if (!startMoveTo(s_stepB, v, a, STEP_MAX_SPEED_MM_S, aMax)) {
    postLine("ERR START INTERNAL");
    return;
  }
  setState(MotionState::STEP_MOVING);
  postLine("EVT STEP_START t_us=%lld a=%.4f b=%.4f speed=%.4f accel=%.4f", nowUs(), stepsToMm(s_stepA),
           stepsToMm(s_stepB), v, a);
  postLine("OK START");
}

void cmdSine(const MotionCommand& c) {
  if (!requireEnabled("SINE") || !requireZero("SINE")) return;
  if (s_state != MotionState::IDLE) {
    replyBusy("SINE");
    return;
  }
  if (c.nargs < 2) {
    postLine("ERR SINE BAD_ARGS");
    return;
  }
  double amp = c.arg[0];
  const double f = c.arg[1];
  if (!(f > 0.0) || f > SINE_MAX_FREQ_HZ) {
    postLine("ERR SINE OUT_OF_RANGE param=f min=0 max=%.4f", SINE_MAX_FREQ_HZ);
    return;
  }
  if (!(amp > 0.0)) {
    postLine("ERR SINE BAD_ARGS detail=AMPLITUDE_MUST_BE_POSITIVE");
    return;
  }
  uint32_t cycles = 0;
  if (c.nargs >= 3) {
    if (c.arg[2] < 0.0f || c.arg[2] > 1.0e6f) {
      postLine("ERR SINE BAD_ARGS detail=CYCLES_OUT_OF_RANGE");
      return;
    }
    cycles = (uint32_t)lroundf(c.arg[2]);
    if (cycles == 0 && c.arg[2] > 0.0f) cycles = 1;  // 0 means "until STOP": never by rounding
  }

  // FW-8: reduce A to the largest permitted value and report the change.
  const double w = 2.0 * M_PI * f;
  const double aTravel = TRAVEL_LIMIT_MM;
  const double aSpeed = SINE_LIMIT_MARGIN * MAX_SPEED_MM_S / w;
  const double aAccel = SINE_LIMIT_MARGIN * MAX_ACCEL_MM_S2 / (w * w);
  double aMax = aTravel;
  const char* reason = "TRAVEL_LIMIT";
  if (aSpeed < aMax) {
    aMax = aSpeed;
    reason = "MAX_SPEED";
  }
  if (aAccel < aMax) {
    aMax = aAccel;
    reason = "MAX_ACCEL";
  }
  if (amp > aMax) {
    postLine("EVT CLAMP param=amp requested=%.4f applied=%.4f reason=%s", amp, aMax, reason);
    amp = aMax;
  }
  if (amp < MM_PER_STEP) {
    postLine("ERR SINE OUT_OF_RANGE param=amp detail=BELOW_ONE_STEP max=%.4f", aMax);
    return;
  }

  s_sine = SineRun();
  s_sineRetries = 0;
  s_sine.amp_mm = amp;
  s_sine.freq_hz = f;
  s_sine.omega = w;
  s_sine.cycles = cycles;
  s_sine.ramp_s = (double)SINE_RAMP_CYCLES / f;
  s_sine.steady_end_s = s_sine.ramp_s + (double)cycles / f;
  postLine("OK SINE amp=%.4f f=%.4f cycles=%lu", amp, f, (unsigned long)cycles);

  if (s_stepper->getCurrentPosition() != 0) {
    // The sine runs about the motor zero: go there first.
    if (startMoveTo(0, MOVE_SPEED_MM_S, MOVE_ACCEL_MM_S2)) {
      s_pending = Pending::START_SINE;
      setState(MotionState::MOVING);
    }
  } else {
    beginSine();
  }
}

// Continuous frequency ramp: CHIRP <amp_mm> <f0_hz> <f1_hz> <rate_hz_per_s>.
// The amplitude is reduced per frequency (see chirpAmp) so every limit holds.
void cmdChirp(const MotionCommand& c) {
  if (!requireEnabled("CHIRP") || !requireZero("CHIRP")) return;
  if (s_state != MotionState::IDLE) {
    replyBusy("CHIRP");
    return;
  }
  if (c.nargs < 4) {
    postLine("ERR CHIRP BAD_ARGS expected=amp_mm,f0_hz,f1_hz,rate_hz_per_s");
    return;
  }
  const double amp = c.arg[0], f0 = c.arg[1], f1 = c.arg[2], rate = c.arg[3];
  if (!(f0 > 0.0) || !(f1 > 0.0) || f0 > SINE_MAX_FREQ_HZ || f1 > SINE_MAX_FREQ_HZ) {
    postLine("ERR CHIRP OUT_OF_RANGE param=f min=0 max=%.4f", SINE_MAX_FREQ_HZ);
    return;
  }
  if (fabs(f1 - f0) < 0.01) {
    postLine("ERR CHIRP BAD_ARGS detail=F0_EQUALS_F1_use_SINE");
    return;
  }
  if (!(rate > 0.0) || rate > CHIRP_MAX_RATE_HZ_S) {
    postLine("ERR CHIRP OUT_OF_RANGE param=rate min=0 max=%.4f", CHIRP_MAX_RATE_HZ_S);
    return;
  }
  if (!(amp > 0.0)) {
    postLine("ERR CHIRP BAD_ARGS detail=AMPLITUDE_MUST_BE_POSITIVE");
    return;
  }
  s_sine = SineRun();
  s_sineRetries = 0;
  s_sine.chirp = true;
  s_sine.amp_req = amp;
  s_sine.f0 = f0;
  s_sine.f1 = f1;
  s_sine.rate = rate;
  s_sine.k = (f1 > f0) ? rate : -rate;
  const double df = fabs(f1 - f0);
  s_sine.blend_s = fmin((double)SINE_RAMP_CYCLES / fmin(f0, f1), df / rate);
  s_sine.sweep_s = df / rate + s_sine.blend_s;
  s_sine.ramp_s = (double)SINE_RAMP_CYCLES / f0;
  s_sine.freq_hz = f0;
  // The amplitude falls with frequency; it is smallest at the top frequency.
  const double a0 = chirpAmp(f0), a1 = chirpAmp(f1);
  const double aMin = fmin(a0, a1);
  if (aMin < 2.0 * MM_PER_STEP) {
    postLine("ERR CHIRP OUT_OF_RANGE param=amp detail=AMPLITUDE_BELOW_TWO_STEPS_AT_TOP_FREQUENCY amp_min=%.4f",
             aMin);
    s_sine = SineRun();
    return;
  }
  if (amp > aMin * 1.0001) {
    postLine("EVT CLAMP param=amp requested=%.4f applied=%.4f reason=FREQUENCY_LIMIT amp_f0=%.4f amp_f1=%.4f", amp,
             aMin, a0, a1);
  }
  s_sine.amp_mm = a0;
  postLine("OK CHIRP amp_f0=%.4f amp_f1=%.4f f0=%.4f f1=%.4f rate=%.4f duration_s=%.3f", a0, a1, f0, f1, rate,
           s_sine.ramp_s + s_sine.sweep_s + (double)SINE_RAMP_CYCLES / f1);

  if (s_stepper->getCurrentPosition() != 0) {
    if (startMoveTo(0, MOVE_SPEED_MM_S, MOVE_ACCEL_MM_S2)) {
      s_pending = Pending::START_SINE;
      setState(MotionState::MOVING);
    }
  } else {
    beginSine();
  }
}

// FW-9 / FW-17: controlled stop within the acceleration limit, then hold.
void cmdStop(const MotionCommand& c) {
  const char* reason = (c.reason == StopReason::HOST_TIMEOUT) ? "HOST_TIMEOUT" : "STOP";
  switch (s_state) {
    case MotionState::JOG:
    case MotionState::MOVING:
    case MotionState::STEP_MOVING:
      s_stoppingFromJog = (s_state == MotionState::JOG);
      s_stepper->stopMove();  // decelerates at the move's own (limited) acceleration
      s_pending = Pending::NONE;
      setState(MotionState::STOPPING);
      postLine("EVT STOPPING reason=%s", reason);
      break;
    case MotionState::STEP_ARMED:
      s_pending = Pending::NONE;
      setState(MotionState::IDLE);
      postLine("EVT STEP_CANCELLED");
      break;
    case MotionState::SINE_RAMP_UP:
    case MotionState::SINE_STEADY:
      // Envelope ramps down from the end of the already-queued commands.
      beginRampDown((double)s_sine.t_plan_ticks / (double)TICKS_PER_S, reason);
      postLine("EVT STOPPING reason=%s", reason);
      break;
    default:
      break;  // already stopping / idle / disabled
  }
  if (c.reason == StopReason::COMMAND) postLine("OK STOP");
}

void cmdEstop() {
  const bool wasActive = (s_state != MotionState::DRV_DISABLED && s_state != MotionState::IDLE);
  haltImmediate();
  driverOutput(false);
  setZeroValid(false);
  if (wasActive) postLine("EVT STOPPING reason=ESTOP");
  setState(MotionState::DRV_DISABLED);
  postLine("EVT DRIVER enabled=0 zero_valid=0");
  postLine("OK ESTOP");
}

void handleCommand(const MotionCommand& c) {
  switch (c.type) {
    case MotionCmd::ENABLE: cmdEnable(c); break;
    case MotionCmd::ZERO_MOTOR: cmdZeroMotor(); break;
    case MotionCmd::JOG: cmdJog(c); break;
    case MotionCmd::GOTO: cmdGoto(c); break;
    case MotionCmd::STEP: cmdStep(c); break;
    case MotionCmd::START: cmdStart(c); break;
    case MotionCmd::SINE: cmdSine(c); break;
    case MotionCmd::CHIRP: cmdChirp(c); break;
    case MotionCmd::STOP: cmdStop(c); break;
    case MotionCmd::ESTOP: cmdEstop(); break;
  }
}

// ---------------------------------------------------------------------------
//  Periodic update (1 kHz)
// ---------------------------------------------------------------------------
void update() {
  switch (s_state) {
    case MotionState::JOG:
      if (!s_stepper->isRunning()) {
        const int32_t p = s_stepper->getCurrentPosition();
        if (g_motorZeroValid && (p >= TRAVEL_LIMIT_STEPS || p <= -TRAVEL_LIMIT_STEPS)) {
          postLine("EVT LIMIT x_cmd=%.4f", stepsToMm(p));  // stopped by the soft limit (FW-4)
        }
        setState(MotionState::IDLE);
      }
      break;
    case MotionState::MOVING:
      if (!s_stepper->isRunning()) {
        const Pending p = s_pending;
        s_pending = Pending::NONE;
        if (p == Pending::ARM_STEP) {
          armStep();
        } else if (p == Pending::START_SINE) {
          beginSine();
        } else {
          setState(MotionState::IDLE);
        }
      }
      break;
    case MotionState::STEP_MOVING:
      if (!s_stepper->isRunning()) {
        postLine("EVT STEP_DONE t_us=%lld x_cmd=%.4f", nowUs(), stepsToMm(s_stepper->getCurrentPosition()));
        setState(MotionState::IDLE);
      }
      break;
    case MotionState::SINE_RAMP_UP:
    case MotionState::SINE_STEADY:
    case MotionState::SINE_RAMP_DOWN:
      feedSine();
      break;
    case MotionState::STOPPING:
      if (!s_stepper->isRunning()) {
        s_stoppingFromJog = false;
        setState(MotionState::IDLE);
      }
      break;
    default:
      break;
  }
  const int32_t pos = s_stepper->getCurrentPosition();
  flagAssign(Flag::AT_TRAVEL_LIMIT,
             g_motorZeroValid && (pos >= TRAVEL_LIMIT_STEPS || pos <= -TRAVEL_LIMIT_STEPS));
}

void motionTask(void*) {
  TickType_t last = xTaskGetTickCount();
  for (;;) {
    MotionCommand c;
    while (xQueueReceive(s_cmdQueue, &c, 0) == pdTRUE) {
      handleCommand(c);
    }
    update();
    vTaskDelayUntil(&last, 1);  // one FreeRTOS tick = 1 ms on the ESP32 Arduino core
  }
}

}  // namespace

// ---------------------------------------------------------------------------
//  Public API
// ---------------------------------------------------------------------------
bool motionInit() {
  pinMode(PIN_ENA, OUTPUT);
  driverOutput(false);  // boot with the driver released; enabled only on command (FW-5)
  setZeroValid(false);
  g_motionState = (uint8_t)MotionState::DRV_DISABLED;

  s_cmdQueue = xQueueCreate(CMD_QUEUE_LEN, sizeof(MotionCommand));

  s_engine.init(MOTION_CORE);
  s_stepper = s_engine.stepperConnectToPin(PIN_STEP);
  if (s_stepper == nullptr || s_cmdQueue == nullptr) {
    postLine("EVT FAULT code=STEPPER_INIT_FAILED");
    return false;
  }
  s_stepper->setDirectionPin(PIN_DIR, MOTOR_DIRECTION > 0);
  s_stepper->setAutoEnable(false);  // ENA is driven by driverOutput() only
  s_stepper->setCurrentPosition(0);
  configureRamp(MOVE_SPEED_MM_S, MOVE_ACCEL_MM_S2);
  return true;
}

void motionStartTask() {
  xTaskCreatePinnedToCore(motionTask, "omtp_motion", MOTION_TASK_STACK, nullptr, MOTION_TASK_PRIORITY,
                          nullptr, MOTION_CORE);
}

bool motionPost(const MotionCommand& cmd) {
  if (s_cmdQueue == nullptr) return false;
  // Strict FIFO: an ESTOP that jumped the queue could be undone by an EN 1
  // queued before it. The motion task drains the whole queue every 1 ms, so
  // FIFO costs no latency. Stops may wait briefly for space instead of failing.
  const bool isStop = cmd.type == MotionCmd::STOP || cmd.type == MotionCmd::ESTOP;
  return xQueueSend(s_cmdQueue, &cmd, isStop ? pdMS_TO_TICKS(20) : 0) == pdTRUE;
}

int32_t motionCurrentSteps() { return (s_stepper != nullptr) ? s_stepper->getCurrentPosition() : 0; }

const char* motionDriverName() {
#if defined(SUPPORT_SELECT_DRIVER_TYPE)
  return (s_stepper != nullptr) ? s_stepper->driverTypeString() : "NONE";
#else
  return "DEFAULT";
#endif
}

bool motionStateNeedsHost(uint8_t state) {
  switch ((MotionState)state) {
    case MotionState::JOG:
    case MotionState::MOVING:
    case MotionState::STEP_MOVING:
    case MotionState::SINE_RAMP_UP:
    case MotionState::SINE_STEADY:
      return true;
    default:
      return false;
  }
}
