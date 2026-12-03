// ============================================================================
//  shared.h  —  data shared between the firmware tasks
// ============================================================================
//
//  Task layout (see PROJECT_LOG.md, decision 3):
//    core 1 : FastAccelStepper engine + step ISR, motion task, sensor task
//    core 0 : comms task (UART, command parser, telemetry formatter)
//
//  Data flow:
//    sensor task --TelemetrySample--> g_telemetryQueue --> comms task --> USB
//    comms task  --MotionCommand-->   motion command queue (motion.h)
//    any task    --EventLine------->  g_eventQueue     --> comms task --> USB
//    small status values: std::atomic globals below
// ============================================================================
#pragma once
#include <Arduino.h>
#include <atomic>
#include "protocol_defs.h"

// One 1 kHz sample. Converted to mm by the comms task (keeps the sampler light).
struct TelemetrySample {
  int64_t t_us;           // esp_timer microseconds (single time base, Sec. 3.1)
  uint32_t seq;           // increments by one per sample
  int32_t motor_steps;    // steps actually issued (FW-19)
  int32_t sensor_um;      // cart x [micrometres] from the active sensor, zeroed, direction-corrected
  uint32_t flags;         // Flag:: bits
  uint8_t state;          // MotionState
  uint8_t enabled;        // driver enabled
};

constexpr size_t EVENT_LINE_LEN = 160;
struct EventLine {
  char text[EVENT_LINE_LEN];
};

extern QueueHandle_t g_telemetryQueue;  // TelemetrySample, sensor -> comms
extern QueueHandle_t g_eventQueue;      // EventLine, any task -> comms

extern std::atomic<uint32_t> g_flags;            // Flag:: bits
extern std::atomic<uint8_t> g_motionState;       // MotionState
extern std::atomic<bool> g_driverEnabled;
extern std::atomic<bool> g_motorZeroValid;
extern std::atomic<bool> g_zeroSensorRequest;    // comms -> sensor
extern std::atomic<uint32_t> g_eventDrops;       // event lines lost (queue full)
extern std::atomic<uint32_t> g_telemetryDrops;   // samples lost (queue full)
extern std::atomic<uint8_t> g_sensorSource;     // SensorSource: which sensor feeds x
extern std::atomic<bool> g_sensorConnected;     // a HID mouse is enumerated and streaming
extern std::atomic<uint32_t> g_usbErrors;        // failed USB transfers
extern std::atomic<uint32_t> g_mouseReports;     // HID reports received
extern std::atomic<uint16_t> g_mouseVid;
extern std::atomic<uint16_t> g_mousePid;
extern std::atomic<uint8_t> g_mouseIntervalMs;  // endpoint polling interval

// Creates the queues. Call once from setup() before starting any task.
bool sharedInit();

inline void flagSet(uint32_t f) { g_flags.fetch_or(f); }
inline void flagClear(uint32_t f) { g_flags.fetch_and(~f); }
inline void flagAssign(uint32_t f, bool on) {
  if (on) {
    flagSet(f);
  } else {
    flagClear(f);
  }
}

// printf-style: queue one protocol line (no trailing newline) for the comms
// task to send. Never blocks; if the queue is full the line is dropped and
// counted in g_eventDrops.
void postLine(const char* fmt, ...) __attribute__((format(printf, 1, 2)));
