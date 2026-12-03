// ============================================================================
//  sensor.cpp  —  1 kHz sampler: wall position (x_cmd) + mouse position (x)
// ============================================================================
//  Each tick (esp_timer, SAMPLE_RATE_HZ) the task:
//    1. takes the timestamp (esp_timer, microseconds)
//    2. reads the wall position = steps actually issued (FW-19)
//    3. reads the cumulative mouse count (mouse_host.cpp, updated per HID report)
//    4. pushes one TelemetrySample to the comms task (FW-15)
//  x in mm (FW-12) = counts x SENSOR_DIRECTION x 25.4 / MOUSE_CPI, computed by
//  the comms task. A mouse only reports when it moves, at its USB polling rate
//  (125-1000 Hz), so x is held between reports.
// ============================================================================
#include "sensor.h"

#include "config.h"
#include "derived.h"
#include "esp_timer.h"
#include "motion.h"
#include "mouse_host.h"
#include "shared.h"
#include "tof_sensor.h"

namespace {

constexpr UBaseType_t SENSOR_TASK_PRIORITY = 20;  // below FastAccelStepper's task (24)
constexpr uint32_t SENSOR_TASK_STACK = 4096;
constexpr BaseType_t SENSOR_TASK_CORE = 1;        // same core as the step ISR (atomic x_cmd reads)

TaskHandle_t s_task = nullptr;
esp_timer_handle_t s_timer = nullptr;
int32_t s_zero = 0;     // mouse count that corresponds to x = 0
int32_t s_tofZero = 0;  // ToF distance [mm] that corresponds to x = 0
uint32_t s_seq = 0;

void onSampleTimer(void*) {
  if (s_task != nullptr) xTaskNotifyGive(s_task);
}

void sensorTask(void*) {
  for (;;) {
    // Each notification is one sample period. If more than one is pending we
    // missed periods: skip their seq numbers so the host sees the gap.
    const uint32_t periods = ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    if (periods > 1) s_seq += periods - 1;

    // FW-13: zero the cart position (any mode).
    if (g_zeroSensorRequest.exchange(false)) {
      s_zero = mouseCounts();  // both sensors are zeroed, whichever is active
      s_tofZero = tofDistanceMm();
      postLine("EVT ZERO_SENSOR");
    }

    TelemetrySample s;
    s.t_us = esp_timer_get_time();
    s.motor_steps = motionCurrentSteps();  // FW-19: steps actually issued, same instant
    uint32_t flags = g_flags.load();
    if (g_sensorSource.load() == (uint8_t)SensorSource::TOF) {
      // FW-12 (ToF): distance change x direction x gain; held between results (TOF_PERIOD_MS)
      s.sensor_um = (int32_t)lround((double)(tofDistanceMm() - s_tofZero) * TOF_DIRECTION * TOF_GAIN * 1000.0);
      flags &= ~(Flag::SENSOR_NOT_CONNECTED | Flag::SENSOR_SATURATED | Flag::SENSOR_ERROR);
      if (!tofFound()) flags |= Flag::SENSOR_NOT_CONNECTED;
      if (tofLastInvalid()) flags |= Flag::SENSOR_ERROR;
    } else {
      // FW-11/12 (mouse): counts x direction x 25.4 / MOUSE_CPI
      s.sensor_um = (int32_t)llround((double)(mouseCounts() - s_zero) * SENSOR_DIRECTION * MM_PER_COUNT * 1000.0);
    }
    s.seq = s_seq++;
    s.state = g_motionState.load();
    s.enabled = g_driverEnabled.load() ? 1 : 0;
    s.flags = flags;
    if (xQueueSend(g_telemetryQueue, &s, 0) != pdTRUE) {
      g_telemetryDrops.fetch_add(1);
      flagSet(Flag::TELEMETRY_OVERFLOW);
    }
  }
}

}  // namespace

bool sensorInit() { return mouseHostInit(); }

void sensorStartTask() {
  xTaskCreatePinnedToCore(sensorTask, "omtp_sensor", SENSOR_TASK_STACK, nullptr, SENSOR_TASK_PRIORITY, &s_task,
                          SENSOR_TASK_CORE);
  esp_timer_create_args_t args = {};
  args.callback = &onSampleTimer;
  args.arg = nullptr;
  args.dispatch_method = ESP_TIMER_TASK;
  args.name = "omtp_sample";
  args.skip_unhandled_events = true;
  if (esp_timer_create(&args, &s_timer) == ESP_OK) {
    esp_timer_start_periodic(s_timer, SAMPLE_PERIOD_US);
  } else {
    postLine("EVT FAULT code=SAMPLE_TIMER_CREATE_FAILED");
  }
}
