// ============================================================================
//  pins.h  —  ESP32-S3 DevKitC-1 (N16R8) pin map
//  Source: docs/reference/WiringDiagram_V3.pdf
// ============================================================================
//
//   ESP32-S3       TB6600 / mouse
//   GPIO4   ---->  PUL+   (step pulses)
//   GPIO5   ---->  DIR+   (direction)
//   GPIO6   ---->  ENA+   (enable; LOW = enabled on most TB6600s)
//   GND     ---->  PUL-, DIR-, ENA-  (jumpered together, common cathode)
//   GPIO20  <--->  mouse USB D+   \  native USB OTG peripheral (fixed pins,
//   GPIO19  <--->  mouse USB D-   /   used as USB *host* for the mouse)
//   5V      ---->  mouse VBUS     (passed through from the UART-port USB cable)
//   GND     ---->  mouse GND
//   GPIO8   <--->  VL6180X SDA    (optional ToF sensor, 3.3 V, I2C)
//   GPIO9   ---->  VL6180X SCL
//   UART port (USB-UART bridge, GPIO43/44) -> PC: power + serial
//
//   Leave the board's native "USB" connector EMPTY: it shares GPIO19/20.
//   Do not use: GPIO35-37 (PSRAM), 0/3/45/46 (strapping), 43/44 (UART0),
//   38/48 (RGB LED).
//
#pragma once

constexpr int PIN_STEP = 4;  // TB6600 PUL+
constexpr int PIN_DIR = 5;   // TB6600 DIR+
constexpr int PIN_ENA = 6;   // TB6600 ENA+
// USB host D-/D+ are GPIO19/GPIO20 by hardware; nothing to configure.
constexpr int PIN_TOF_SDA = 8;  // VL6180X SDA (I2C, 3.3 V)
constexpr int PIN_TOF_SCL = 9;  // VL6180X SCL
