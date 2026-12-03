// ============================================================================
//  tof_sensor.cpp  —  VL6180X continuous ranging, polled from core 0
// ============================================================================
#include "tof_sensor.h"

#include <VL6180X.h>
#include <Wire.h>

#include <atomic>

#include "config.h"
#include "derived.h"
#include "pins.h"
#include "shared.h"

namespace {

constexpr UBaseType_t TOF_TASK_PRIORITY = 9;  // core 0, below comms (10) and USB (11)
constexpr BaseType_t TOF_CORE = 0;            // keep I2C traffic off the real-time core
constexpr uint32_t TOF_TASK_STACK = 4096;
constexpr uint8_t VL6180X_MODEL_ID = 0xB4;
constexpr uint32_t POLL_MS = 2;               // check for a new result this often
constexpr uint32_t LOST_AFTER_ERRORS = 100;   // consecutive I2C failures -> re-probe
constexpr uint32_t REPROBE_MS = 2000;

VL6180X s_tof;
std::atomic<bool> s_found{false};
std::atomic<int32_t> s_mm{0};
std::atomic<bool> s_invalid{false};
std::atomic<uint32_t> s_samples{0};
std::atomic<uint32_t> s_errors{0};

bool probeAndStart() {
  s_tof.setBus(&Wire);
  s_tof.setTimeout(50);
  const uint8_t id = s_tof.readReg(VL6180X::IDENTIFICATION__MODEL_ID);
  if (s_tof.last_status != 0 || id != VL6180X_MODEL_ID) return false;
  s_tof.init();
  s_tof.configureDefault();
  s_tof.setScaling(TOF_RANGE_SCALING);
  s_tof.writeReg(VL6180X::SYSRANGE__MAX_CONVERGENCE_TIME, TOF_MAX_CONVERGENCE_MS);
  s_tof.writeReg(VL6180X::SYSTEM__INTERRUPT_CLEAR, 0x07);
  s_tof.startRangeContinuous(TOF_PERIOD_MS);
  return s_tof.last_status == 0;
}

void tofTask(void*) {
  // Wire is started here so its interrupt lives on core 0 (not on the step/sampler core).
  Wire.begin(PIN_TOF_SDA, PIN_TOF_SCL, 400000);
  Wire.setTimeOut(10);
  if (probeAndStart()) {
    s_found = true;
    postLine("EVT TOF status=FOUND scaling=%d period_ms=%d max_range_mm=%d", TOF_RANGE_SCALING, TOF_PERIOD_MS,
             255 * TOF_RANGE_SCALING);
  } else {
    postLine("EVT TOF status=NOT_FOUND sda=%d scl=%d", PIN_TOF_SDA, PIN_TOF_SCL);
  }
  uint32_t failures = 0;
  uint32_t lastProbe = millis();
  uint32_t lastResult = millis();
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(POLL_MS));
    if (!s_found) {
      if (millis() - lastProbe >= REPROBE_MS) {  // plugged in later / loose wire fixed
        lastProbe = millis();
        if (probeAndStart()) {
          s_found = true;
          failures = 0;
          postLine("EVT TOF status=FOUND scaling=%d period_ms=%d max_range_mm=%d", TOF_RANGE_SCALING,
                   TOF_PERIOD_MS, 255 * TOF_RANGE_SCALING);
        }
      }
      continue;
    }
    const uint8_t irq = s_tof.readReg(VL6180X::RESULT__INTERRUPT_STATUS_GPIO);
    if (s_tof.last_status != 0) {
      s_errors.fetch_add(1);
      if (++failures >= LOST_AFTER_ERRORS) {
        s_found = false;
        lastProbe = millis();
        postLine("EVT TOF status=NOT_FOUND reason=I2C_ERRORS");
      }
      continue;
    }
    failures = 0;
    if ((irq & 0x07) != 0x04) {  // no new range result yet
      // SYSRANGE__START toggles continuous mode: if the ESP32 restarted while the sensor
      // kept ranging, our start may have stopped it. No result for 10 periods -> toggle again.
      if (millis() - lastResult > 10u * TOF_PERIOD_MS) {
        lastResult = millis();
        s_tof.writeReg(VL6180X::SYSTEM__INTERRUPT_CLEAR, 0x07);
        s_tof.writeReg(VL6180X::SYSRANGE__START, 0x03);
        s_errors.fetch_add(1);
      }
      continue;
    }
    lastResult = millis();
    const uint8_t status = s_tof.readReg(VL6180X::RESULT__RANGE_STATUS) >> 4;
    const uint8_t raw = s_tof.readReg(VL6180X::RESULT__RANGE_VAL);
    s_tof.writeReg(VL6180X::SYSTEM__INTERRUPT_CLEAR, 0x01);
    if (s_tof.last_status != 0) {
      s_errors.fetch_add(1);
      continue;
    }
    if (status == 0) {
      s_mm = (int32_t)raw * TOF_RANGE_SCALING;
      s_invalid = false;
    } else {
      s_invalid = true;  // no target / out of range / signal too weak: keep the last good value
      s_errors.fetch_add(1);
    }
    s_samples.fetch_add(1);
  }
}

}  // namespace

void tofStart() {
  if (xTaskCreatePinnedToCore(tofTask, "omtp_tof", TOF_TASK_STACK, nullptr, TOF_TASK_PRIORITY, nullptr,
                              TOF_CORE) != pdPASS) {
    postLine("EVT FAULT code=TOF_TASK_CREATE_FAILED");
  }
}

bool tofFound() { return s_found.load(); }
int32_t tofDistanceMm() { return s_mm.load(); }
bool tofLastInvalid() { return s_invalid.load(); }
uint32_t tofSamples() { return s_samples.load(); }
uint32_t tofErrors() { return s_errors.load(); }
