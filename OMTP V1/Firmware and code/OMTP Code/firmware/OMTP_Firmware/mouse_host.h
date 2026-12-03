// ============================================================================
//  mouse_host.h  —  USB HID mouse on the ESP32-S3 USB host port (cart sensor)
// ============================================================================
//  The mouse is wired to the native USB pins (GPIO19 D-, GPIO20 D+, 5 V VBUS,
//  see pins.h / WiringDiagram_V3). This module runs the ESP-IDF USB Host
//  Library on core 0, enumerates the mouse, reads its HID report descriptor to
//  find the X/Y fields (falls back to the boot protocol), and accumulates the
//  MOUSE_AXIS movement into a counter the 1 kHz sampler reads (FW-10..FW-12).
//  Plugging/unplugging is handled at any time; the count is kept across a
//  re-plug (the position may then be off: re-zero the sensor).
// ============================================================================
#pragma once
#include <Arduino.h>

// Installs the USB host stack and starts its tasks. Call once from setup().
bool mouseHostInit();

// Cumulative raw counts on MOUSE_AXIS since boot (not direction-corrected).
// Safe to call from any core.
int32_t mouseCounts();
