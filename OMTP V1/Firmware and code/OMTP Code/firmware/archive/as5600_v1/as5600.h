// ============================================================================
//  as5600.h  —  minimal AS5600 12-bit magnetic encoder driver (I2C, Wire)
// ============================================================================
//  Only what OMTP needs: configure the internal filter (FW-10), read the raw
//  angle at high rate, and read magnet status / AGC / magnitude (FW-14).
//  Register map from the ams AS5600 datasheet.
// ============================================================================
#pragma once
#include <Arduino.h>
#include <Wire.h>

class AS5600 {
 public:
  static constexpr uint8_t I2C_ADDR = 0x36;

  // Register addresses
  static constexpr uint8_t REG_CONF_H = 0x07;       // WD[5] FTH[4:2] SF[1:0]
  static constexpr uint8_t REG_CONF_L = 0x08;       // PWMF[7:6] OUTS[5:4] HYST[3:2] PM[1:0]
  static constexpr uint8_t REG_STATUS = 0x0B;       // MD[5] ML[4] MH[3]
  static constexpr uint8_t REG_RAW_ANGLE_H = 0x0C;  // RAW ANGLE [11:8]
  static constexpr uint8_t REG_AGC = 0x1A;
  static constexpr uint8_t REG_MAGNITUDE_H = 0x1B;

  // STATUS bits
  static constexpr uint8_t STATUS_MH = 1 << 3;  // AGC minimum overflow: magnet too strong
  static constexpr uint8_t STATUS_ML = 1 << 4;  // AGC maximum overflow: magnet too weak
  static constexpr uint8_t STATUS_MD = 1 << 5;  // magnet detected

  // Value written to CONF for OMTP (FW-10):
  //   SF   = 11  -> slow filter 2x  = FASTEST setting (step response 0.286 ms)
  //   FTH  = 000 -> fast filter off (slow filter only: fixed, predictable delay
  //                 that PHASE_DELAY_S can correct)
  //   WD   = 0   -> watchdog off (never drop into low-power mode)
  //   HYST = 00  -> no output hysteresis (no dead-band on small motions)
  //   PM   = 00  -> NOM power mode (always on, fastest polling)
  static constexpr uint8_t CONF_H_VALUE = 0x03;
  static constexpr uint8_t CONF_L_VALUE = 0x00;

  enum class Magnet : uint8_t { OK = 0, NOT_DETECTED = 1, TOO_WEAK = 2, TOO_STRONG = 3, NO_SENSOR = 4 };

  // Starts I2C on the given pins and checks the chip answers.
  bool begin(TwoWire& wire, int sda, int scl, uint32_t clock_hz);

  // Writes CONF (fastest slow filter etc.) and reads it back. Returns true if verified.
  bool configure(uint16_t& conf_readback);

  bool readRawAngle(uint16_t& raw);  // 0..4095
  bool readStatus(uint8_t& status);
  bool readAgc(uint8_t& agc);
  bool readMagnitude(uint16_t& magnitude);

  static Magnet decodeMagnet(uint8_t status);
  static const char* magnetName(Magnet m);

 private:
  bool readRegs(uint8_t reg, uint8_t* buf, uint8_t n);
  bool writeReg(uint8_t reg, uint8_t value);
  TwoWire* wire_ = nullptr;
};
