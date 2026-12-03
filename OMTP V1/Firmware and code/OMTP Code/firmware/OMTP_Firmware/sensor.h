// ============================================================================
//  sensor.h  —  1 kHz sampling task: x_cmd + mouse x (FW-10 .. FW-15)
// ============================================================================
#pragma once
#include <Arduino.h>

// Starts the USB host for the mouse sensor and reports its status (FW-14).
// Call from setup().
bool sensorInit();

// Starts the SAMPLE_RATE_HZ sampler task on core 1. Call after motionInit().
void sensorStartTask();
