// ============================================================================
//  OMTP — Oscillatory Motion Test Platform — ESP32 firmware
// ============================================================================
//  Board  : ESP32S3 Dev Module (ESP32-S3 DevKitC-1 N16R8)   Arduino IDE, ESP32 core 3.x
//           Tools: USB Mode = USB-OTG (TinyUSB), USB CDC On Boot = Disabled,
//                  Flash Size = 16MB, PSRAM = OPI PSRAM. Upload via the "UART" port.
//  Libraries: FastAccelStepper, VL6180X (Pololu)      — both from the Library Manager
//  Specs  : docs/reference/OMTP_Software_Requirements updated.pdf (Rev 1.1)
//  Protocol: docs/PROTOCOL.md      Settings: config.h      Pins: pins.h (WiringDiagram_V3)
//
//  What it does
//   * Drives the moving wall (TB6600 + stepper) with hardware step generation:
//     jog, set-zero, enable, step input, ramped sinusoid, controlled stop.
//   * Reads a USB mouse (USB host on GPIO19/20) as the cart sensor; samples it
//     with the wall position at 1 kHz and converts counts to cart x in mm.
//   * Streams timestamped telemetry (x_cmd, x, state, faults) over USB serial
//     and enforces every travel / speed / acceleration limit.
//
//  Task layout
//   core 1: FastAccelStepper engine + step ISR, motion task (1 kHz),
//           sensor task (SAMPLE_RATE_HZ)
//   core 0: comms task (serial via the UART bridge), USB host tasks (mouse)
//  setup() runs on core 1, so the stepper interrupts are installed there; the
//  comms task installs the UART interrupt on core 0.
// ============================================================================
#include "comms.h"
#include "config.h"
#include "motion.h"
#include "sensor.h"
#include "shared.h"
#include "tof_sensor.h"

void setup() {
  sharedInit();       // queues + shared state
  motionInit();       // ENA -> "disabled" first, stepper on core 1 (FW-5)
  sensorInit();       // USB host for the mouse sensor, sensor status (FW-14)
  tofStart();         // optional VL6180X ToF on GPIO8/9 (core-0 task; reports FOUND/NOT_FOUND)
  motionStartTask();  // 1 kHz motion control
  sensorStartTask();  // SAMPLE_RATE_HZ sampling + telemetry producer
  commsStartTask();   // USB serial: banner, config (FW-16), commands, telemetry
}

void loop() {
  // All work happens in the FreeRTOS tasks started in setup().
  vTaskDelay(portMAX_DELAY);
}
