// shared.cpp — see shared.h
#include "shared.h"
#include <stdarg.h>

QueueHandle_t g_telemetryQueue = nullptr;
QueueHandle_t g_eventQueue = nullptr;

std::atomic<uint32_t> g_flags{Flag::MOTOR_ZERO_INVALID | Flag::SENSOR_NOT_CONNECTED};
std::atomic<uint8_t> g_motionState{(uint8_t)MotionState::DRV_DISABLED};
std::atomic<bool> g_driverEnabled{false};
std::atomic<bool> g_motorZeroValid{false};
std::atomic<bool> g_zeroSensorRequest{false};
std::atomic<uint32_t> g_eventDrops{0};
std::atomic<uint32_t> g_telemetryDrops{0};
std::atomic<uint8_t> g_sensorSource{(uint8_t)SensorSource::MOUSE};
std::atomic<bool> g_sensorConnected{false};
std::atomic<uint32_t> g_usbErrors{0};
std::atomic<uint32_t> g_mouseReports{0};
std::atomic<uint16_t> g_mouseVid{0};
std::atomic<uint16_t> g_mousePid{0};
std::atomic<uint8_t> g_mouseIntervalMs{0};

// 512 samples = 0.5 s of buffering at 1 kHz if the USB side stalls.
static constexpr UBaseType_t TELEMETRY_QUEUE_LEN = 512;
static constexpr UBaseType_t EVENT_QUEUE_LEN = 64;

bool sharedInit() {
  g_telemetryQueue = xQueueCreate(TELEMETRY_QUEUE_LEN, sizeof(TelemetrySample));
  g_eventQueue = xQueueCreate(EVENT_QUEUE_LEN, sizeof(EventLine));
  return g_telemetryQueue != nullptr && g_eventQueue != nullptr;
}

void postLine(const char* fmt, ...) {
  if (g_eventQueue == nullptr) {
    return;
  }
  EventLine line;
  va_list args;
  va_start(args, fmt);
  vsnprintf(line.text, sizeof(line.text), fmt, args);
  va_end(args);
  // Wait briefly for space (the comms task drains every <= 2 ms) so OK/ERR
  // replies are not lost; short enough not to starve the sine feeder (10 ms look-ahead).
  if (xQueueSend(g_eventQueue, &line, pdMS_TO_TICKS(3)) != pdTRUE) {
    g_eventDrops.fetch_add(1);
  }
}
