// ============================================================================
//  tof_sensor.h  —  VL6180X time-of-flight distance sensor (no-contact cart sensor)
// ============================================================================
//  Wiring (WiringDiagram_V3 "optional ToF"): VL6180X SDA -> GPIO8, SCL -> GPIO9,
//  VIN -> 3V3, GND -> GND (GPIO0/CE and GPIO1 left unconnected).
//  Uses the Pololu "VL6180X" library only for start-up (ST tuning settings,
//  range scaling); ranges are then polled without blocking from a core-0 task.
//  The latest distance is kept in atomics the 1 kHz sampler reads when the
//  sensor source is ToF (command SENSOR TOF).
// ============================================================================
#pragma once
#include <Arduino.h>

// Starts the ToF task on core 0 (it initialises I2C and the sensor there).
void tofStart();

// True once a VL6180X answered and is ranging.
bool tofFound();

// Latest valid distance in millimetres (already multiplied by the scaling),
// and whether the most recent measurement was invalid (no target / out of range).
int32_t tofDistanceMm();
bool tofLastInvalid();
uint32_t tofSamples();  // range results received
uint32_t tofErrors();   // invalid results + I2C failures
