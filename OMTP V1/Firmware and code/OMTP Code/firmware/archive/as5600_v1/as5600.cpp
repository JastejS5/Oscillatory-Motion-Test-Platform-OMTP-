// as5600.cpp — see as5600.h
#include "as5600.h"

bool AS5600::begin(TwoWire& wire, int sda, int scl, uint32_t clock_hz) {
  wire_ = &wire;
  if (!wire_->begin(sda, scl, clock_hz)) {
    return false;
  }
  wire_->setTimeOut(5);  // ms; keeps a stuck bus from stalling the 1 kHz sampler for long
  uint8_t status;
  return readStatus(status);
}

bool AS5600::configure(uint16_t& conf_readback) {
  conf_readback = 0;
  if (!writeReg(REG_CONF_H, CONF_H_VALUE)) return false;
  if (!writeReg(REG_CONF_L, CONF_L_VALUE)) return false;
  uint8_t buf[2];
  if (!readRegs(REG_CONF_H, buf, 2)) return false;
  conf_readback = ((uint16_t)(buf[0] & 0x3F) << 8) | buf[1];
  return (buf[0] & 0x3F) == CONF_H_VALUE && buf[1] == CONF_L_VALUE;
}

bool AS5600::readRawAngle(uint16_t& raw) {
  uint8_t buf[2];
  if (!readRegs(REG_RAW_ANGLE_H, buf, 2)) return false;
  raw = ((uint16_t)(buf[0] & 0x0F) << 8) | buf[1];
  return true;
}

bool AS5600::readStatus(uint8_t& status) { return readRegs(REG_STATUS, &status, 1); }

bool AS5600::readAgc(uint8_t& agc) { return readRegs(REG_AGC, &agc, 1); }

bool AS5600::readMagnitude(uint16_t& magnitude) {
  uint8_t buf[2];
  if (!readRegs(REG_MAGNITUDE_H, buf, 2)) return false;
  magnitude = ((uint16_t)(buf[0] & 0x0F) << 8) | buf[1];
  return true;
}

AS5600::Magnet AS5600::decodeMagnet(uint8_t status) {
  if (!(status & STATUS_MD)) return Magnet::NOT_DETECTED;  // no magnet usually also sets ML
  if (status & STATUS_MH) return Magnet::TOO_STRONG;
  if (status & STATUS_ML) return Magnet::TOO_WEAK;
  return Magnet::OK;
}

const char* AS5600::magnetName(Magnet m) {
  switch (m) {
    case Magnet::OK: return "OK";
    case Magnet::NOT_DETECTED: return "NOT_DETECTED";
    case Magnet::TOO_WEAK: return "TOO_WEAK";
    case Magnet::TOO_STRONG: return "TOO_STRONG";
    case Magnet::NO_SENSOR: return "NO_SENSOR";
  }
  return "UNKNOWN";
}

bool AS5600::readRegs(uint8_t reg, uint8_t* buf, uint8_t n) {
  wire_->beginTransmission(I2C_ADDR);
  wire_->write(reg);
  if (wire_->endTransmission(false) != 0) {  // repeated start, keep the bus
    return false;
  }
  if (wire_->requestFrom((uint8_t)I2C_ADDR, (size_t)n, true) != n) {
    return false;
  }
  for (uint8_t i = 0; i < n; i++) {
    buf[i] = (uint8_t)wire_->read();
  }
  return true;
}

bool AS5600::writeReg(uint8_t reg, uint8_t value) {
  wire_->beginTransmission(I2C_ADDR);
  wire_->write(reg);
  wire_->write(value);
  return wire_->endTransmission(true) == 0;
}
