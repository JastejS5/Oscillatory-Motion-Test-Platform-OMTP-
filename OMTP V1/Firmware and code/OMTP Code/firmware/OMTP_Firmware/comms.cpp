// ============================================================================
//  comms.cpp  —  serial protocol task (core 0)
// ============================================================================
#include "comms.h"

#include <Arduino.h>
#include <ctype.h>
#include <math.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>

#include "config.h"
#include "derived.h"
#include "motion.h"
#include "pins.h"
#include "protocol_defs.h"
#include "shared.h"
#include "tof_sensor.h"

namespace {

constexpr UBaseType_t COMMS_TASK_PRIORITY = 10;
constexpr uint32_t COMMS_TASK_STACK = 8192;
constexpr BaseType_t COMMS_CORE = 0;  // keep UART work away from the real-time core

constexpr size_t RX_LINE_MAX = 128;
constexpr size_t TX_CHUNK = 2048;
constexpr int MAX_SAMPLES_PER_PASS = 64;
constexpr uint32_t DROP_REPORT_INTERVAL_MS = 1000;

bool s_streaming = false;  // telemetry off at boot; host sends "STREAM 1"
uint32_t s_streamDiv = 1;
uint32_t s_wdTimeoutMs = HOST_TIMEOUT_MS;
uint32_t s_lastRxMs = 0;
bool s_hostSeen = false;
bool s_wdTripped = false;

TelemetrySample s_last = {};
uint32_t s_reportedDrops = 0;
uint32_t s_lastDropReportMs = 0;

char s_rx[RX_LINE_MAX];
size_t s_rxLen = 0;
bool s_rxOverflow = false;

char s_tx[TX_CHUNK];
size_t s_txLen = 0;

// ---------------------------------------------------------------------------
//  Output helpers (everything goes through one buffer -> few large writes)
// ---------------------------------------------------------------------------
void txFlush() {
  if (s_txLen > 0) {
    Serial.write((const uint8_t*)s_tx, s_txLen);
    s_txLen = 0;
  }
}

void txLine(const char* text) {
  const size_t n = strlen(text);
  if (n + 1 > TX_CHUNK) {
    txFlush();
    Serial.write((const uint8_t*)text, n);
    Serial.write('\n');
    return;
  }
  if (s_txLen + n + 1 > TX_CHUNK) txFlush();
  memcpy(s_tx + s_txLen, text, n);
  s_txLen += n;
  s_tx[s_txLen++] = '\n';
}

void txPrintf(const char* fmt, ...) __attribute__((format(printf, 1, 2)));
void txPrintf(const char* fmt, ...) {
  char buf[384];  // the STATUS line is ~220 characters
  va_list args;
  va_start(args, fmt);
  vsnprintf(buf, sizeof(buf), fmt, args);
  va_end(args);
  txLine(buf);
}

// mm with exactly 4 decimals, using integer arithmetic for the fraction.
void fmtMm4(char* out, size_t room, double mm) {
  long long q = llround(mm * 10000.0);
  const char* sign = "";
  if (q < 0) {
    sign = "-";
    q = -q;
  }
  snprintf(out, room, "%s%lld.%04lld", sign, q / 10000, q % 10000);
}

// FW-15: D,<seq>,<t_us>,<xcmd_mm>,<x_mm>,<en>,<state>,<flags>
void sendSample(const TelemetrySample& s) {
  char xcmd[24];
  char x[24];
  fmtMm4(xcmd, sizeof(xcmd), (double)s.motor_steps * (double)MM_PER_STEP);
  fmtMm4(x, sizeof(x), (double)s.sensor_um * 1e-3);  // FW-12
  char line[112];
  snprintf(line, sizeof(line), "D,%lu,%lld,%s,%s,%u,%u,%lu", (unsigned long)s.seq, (long long)s.t_us, xcmd,
           x, (unsigned)s.enabled, (unsigned)s.state, (unsigned long)s.flags);
  txLine(line);
}

// ---------------------------------------------------------------------------
//  FW-16: configuration report
// ---------------------------------------------------------------------------
void printConfig() {
  txLine("CFG_BEGIN");
  txPrintf("CFG FW_NAME %s", OMTP_FW_NAME);
  txPrintf("CFG FW_VERSION %s", OMTP_FW_VERSION);
  txPrintf("CFG PROTOCOL_VERSION %d", OMTP_PROTOCOL_VERSION);
  // Section 3.2 parameters
  txPrintf("CFG MOTOR_STEPS_PER_REV %d", MOTOR_STEPS_PER_REV);
  txPrintf("CFG MICROSTEPS %d", MICROSTEPS);
  txPrintf("CFG MOTOR_MM_PER_REV %.6f", MOTOR_MM_PER_REV);
  txPrintf("CFG MOUSE_CPI %.3f", MOUSE_CPI);
  txPrintf("CFG MOUSE_AXIS %d", MOUSE_AXIS);
  txPrintf("CFG SENSOR_DIRECTION %d", SENSOR_DIRECTION);
  txPrintf("CFG TRAVEL_LIMIT_MM %.6f", TRAVEL_LIMIT_MM);
  txPrintf("CFG MAX_SPEED_MM_S %.6f", MAX_SPEED_MM_S);
  txPrintf("CFG MAX_ACCEL_MM_S2 %.6f", MAX_ACCEL_MM_S2);
  txPrintf("CFG STEP_MAX_SPEED_MM_S %.6f", STEP_MAX_SPEED_MM_S);
  txPrintf("CFG STEP_MAX_ACCEL_MM_S2 %.6f", STEP_MAX_ACCEL_MM_S2);
  txPrintf("CFG STEP_MAX_ACCEL_NEG_MM_S2 %.6f", STEP_MAX_ACCEL_NEG_MM_S2);
  txPrintf("CFG HOME_OFFSET_MM %.6f", HOME_OFFSET_MM);
  txPrintf("CFG JOG_SPEED_MM_S %.6f", JOG_SPEED_MM_S);
  txPrintf("CFG SAMPLE_RATE_HZ %d", SAMPLE_RATE_HZ);
  txPrintf("CFG ENABLE_ACTIVE_LEVEL %s", ENABLE_ACTIVE_LEVEL == LOW ? "LOW" : "HIGH");
  txPrintf("CFG PHASE_DELAY_S %.7f", PHASE_DELAY_S);
  // additional firmware settings
  txPrintf("CFG MOTOR_DIRECTION %d", MOTOR_DIRECTION);
  txPrintf("CFG MOVE_SPEED_MM_S %.6f", MOVE_SPEED_MM_S);
  txPrintf("CFG MOVE_ACCEL_MM_S2 %.6f", MOVE_ACCEL_MM_S2);
  txPrintf("CFG SINE_RAMP_CYCLES %d", SINE_RAMP_CYCLES);
  txPrintf("CFG SINE_LIMIT_MARGIN %.6f", SINE_LIMIT_MARGIN);
  txPrintf("CFG SINE_MAX_FREQ_HZ %.6f", SINE_MAX_FREQ_HZ);
  txPrintf("CFG CHIRP_MAX_RATE_HZ_S %.6f", CHIRP_MAX_RATE_HZ_S);
  txPrintf("CFG HOST_TIMEOUT_MS %lu", (unsigned long)HOST_TIMEOUT_MS);
  txPrintf("CFG SERIAL_BAUD %lu", (unsigned long)SERIAL_BAUD);
  txPrintf("CFG PC_MOUSE_PHASE_DELAY_S %.7f", PC_MOUSE_PHASE_DELAY_S);
  txLine("CFG SENSOR_TYPE USB_MOUSE,VL6180X");
  txPrintf("CFG TOF_RANGE_SCALING %d", TOF_RANGE_SCALING);
  txPrintf("CFG TOF_PERIOD_MS %d", TOF_PERIOD_MS);
  txPrintf("CFG TOF_MAX_CONVERGENCE_MS %d", TOF_MAX_CONVERGENCE_MS);
  txPrintf("CFG TOF_DIRECTION %d", TOF_DIRECTION);
  txPrintf("CFG TOF_GAIN %.6f", TOF_GAIN);
  txPrintf("CFG TOF_PHASE_DELAY_S %.7f", TOF_PHASE_DELAY_S);
  // derived values (computed in derived.h)
  txPrintf("CFG STEPS_PER_MM %.6f", STEPS_PER_MM);
  txPrintf("CFG MM_PER_STEP %.6f", MM_PER_STEP);
  txPrintf("CFG MM_PER_COUNT %.8f", MM_PER_COUNT);
  txPrintf("CFG MAX_MOTOR_RPM %.6f", MAX_MOTOR_RPM);
  txPrintf("CFG STEPPER_DRIVER %s", motionDriverName());
  txLine("CFG_END");
}

void printStatus() {
  const uint8_t st = g_motionState.load();
  char xcmd[24];
  char x[24];
  fmtMm4(xcmd, sizeof(xcmd), (double)s_last.motor_steps * (double)MM_PER_STEP);
  fmtMm4(x, sizeof(x), (double)s_last.sensor_um * 1e-3);
  txPrintf(
      "STATUS state=%u state_name=%s enabled=%d zero_valid=%d x_cmd=%s x=%s flags=%lu sensor=%s "
      "vid=0x%04X pid=0x%04X interval_ms=%u reports=%lu usb_errors=%lu telemetry_drops=%lu event_drops=%lu "
      "streaming=%d div=%lu wd_ms=%lu uptime_ms=%lu source=%s tof=%s tof_mm=%ld tof_samples=%lu tof_errors=%lu",
      (unsigned)st, motionStateName((MotionState)st), g_driverEnabled.load() ? 1 : 0,
      g_motorZeroValid.load() ? 1 : 0, xcmd, x, (unsigned long)g_flags.load(),
      g_sensorConnected.load() ? "CONNECTED" : "DISCONNECTED", (unsigned)g_mouseVid.load(),
      (unsigned)g_mousePid.load(), (unsigned)g_mouseIntervalMs.load(), (unsigned long)g_mouseReports.load(),
      (unsigned long)g_usbErrors.load(),
      (unsigned long)g_telemetryDrops.load(), (unsigned long)g_eventDrops.load(), s_streaming ? 1 : 0,
      (unsigned long)s_streamDiv, (unsigned long)s_wdTimeoutMs, (unsigned long)millis(),
      g_sensorSource.load() == (uint8_t)SensorSource::TOF ? "TOF" : "MOUSE", tofFound() ? "FOUND" : "NOT_FOUND",
      (long)tofDistanceMm(), (unsigned long)tofSamples(), (unsigned long)tofErrors());
}

void printHelp() {
  txLine("# OMTP commands (one per line, case-insensitive):");
  txLine("#   PING | GET_CONFIG | STATUS | HELP | VERSION | CLEAR_FAULTS");
  txLine("#   STREAM 0|1 [div]      telemetry off/on, every div-th sample (D,seq,t_us,xcmd,x,en,state,flags)");
  txLine("#   WD <ms>               host watchdog timeout, 0 = off (send WD 0 for manual testing!)");
  txLine("#   EN 0|1                disable / enable driver");
  txLine("#   ZERO_SENSOR           cart x = 0");
  txLine("#   ZERO_MOTOR            wall x_cmd = 0 (enables tests)");
  txLine("#   JOG -1|0|+1           jog left / stop / right");
  txLine("#   GOTO <mm> [mm/s]      positioning move");
  txLine("#   STEP <a_mm> <b_mm>    move to A and arm; then START");
  txLine("#   START [mm/s] [mm/s2]  step A -> B (default MAX_SPEED/MAX_ACCEL, up to STEP_MAX_*)");
  txLine("#   SINE <amp_mm> <f_hz> [cycles]   sinusoid about motor zero");
  txLine("#   CHIRP <amp_mm> <f0_hz> <f1_hz> <rate_hz_per_s>   continuous frequency ramp");
  txLine("#   SENSOR MOUSE|TOF      which sensor feeds x (USB mouse or VL6180X ToF)");
  txLine("#   STOP                  controlled stop");
  txLine("#   ESTOP                 immediate stop + driver disabled");
}

// ---------------------------------------------------------------------------
//  Command parsing
// ---------------------------------------------------------------------------
struct ParsedLine {
  char* cmd;
  char* word;  // first argument as text (for SENSOR MOUSE|TOF)
  int nargs;
  float arg[4];
  bool badArgs;
};

ParsedLine parseLine(char* line) {
  ParsedLine p = {};
  char* save = nullptr;
  char* tok = strtok_r(line, " \t,", &save);
  p.cmd = tok;
  if (tok == nullptr) return p;
  for (char* c = tok; *c; ++c) *c = (char)toupper((unsigned char)*c);
  while ((tok = strtok_r(nullptr, " \t,", &save)) != nullptr) {
    if (p.word == nullptr) p.word = tok;
    if (p.nargs >= 4) {
      p.badArgs = true;
      break;
    }
    char* end = nullptr;
    const float v = strtof(tok, &end);
    if (end == tok || *end != '\0' || !isfinite(v)) {
      p.badArgs = true;
      break;
    }
    p.arg[p.nargs++] = v;
  }
  return p;
}

bool postMotion(const char* name, MotionCmd type, const ParsedLine& p, int minArgs, int maxArgs) {
  if (p.nargs < minArgs || p.nargs > maxArgs) {
    txPrintf("ERR %s BAD_ARGS expected=%d..%d got=%d", name, minArgs, maxArgs, p.nargs);
    return false;
  }
  MotionCommand c = {};
  c.type = type;
  c.reason = StopReason::COMMAND;
  c.nargs = (uint8_t)p.nargs;
  for (int i = 0; i < p.nargs; i++) c.arg[i] = p.arg[i];
  if (!motionPost(c)) {
    txPrintf("ERR %s QUEUE_FULL", name);
    return false;
  }
  return true;  // the motion task replies OK/ERR
}

void handleLine(char* line) {
  ParsedLine p = parseLine(line);
  if (p.cmd == nullptr || p.cmd[0] == '#') return;
  const char* cmd = p.cmd;

  if (strcmp(cmd, "PING") == 0) return;  // heartbeat only (FW-17)
  if (strcmp(cmd, "HELP") == 0 || strcmp(cmd, "?") == 0) {
    printHelp();
    return;
  }
  if (strcmp(cmd, "SENSOR") == 0) {
    if (p.word == nullptr) {
      txPrintf("OK SENSOR source=%s", g_sensorSource.load() == (uint8_t)SensorSource::TOF ? "TOF" : "MOUSE");
      return;
    }
    for (char* c = p.word; *c; ++c) *c = (char)toupper((unsigned char)*c);
    if (strcmp(p.word, "MOUSE") == 0) {
      g_sensorSource = (uint8_t)SensorSource::MOUSE;
      txLine("OK SENSOR source=MOUSE");
    } else if (strcmp(p.word, "TOF") == 0) {
      if (!tofFound()) {
        txPrintf("ERR SENSOR TOF_NOT_FOUND sda=%d scl=%d", PIN_TOF_SDA, PIN_TOF_SCL);
        return;
      }
      g_sensorSource = (uint8_t)SensorSource::TOF;
      txLine("OK SENSOR source=TOF");
    } else {
      txLine("ERR SENSOR BAD_ARGS expected=MOUSE|TOF");
    }
    return;
  }
  if (p.badArgs) {
    txPrintf("ERR %s BAD_ARGS", cmd);
    return;
  }
  if (strcmp(cmd, "GET_CONFIG") == 0) {
    printConfig();
  } else if (strcmp(cmd, "STATUS") == 0) {
    printStatus();
  } else if (strcmp(cmd, "VERSION") == 0) {
    txPrintf("OK VERSION fw=%s protocol=%d", OMTP_FW_VERSION, OMTP_PROTOCOL_VERSION);
  } else if (strcmp(cmd, "STREAM") == 0) {
    if (p.nargs < 1) {
      txLine("ERR STREAM BAD_ARGS");
      return;
    }
    s_streaming = p.arg[0] != 0.0f;
    s_streamDiv = (p.nargs >= 2 && p.arg[1] >= 1.0f) ? (uint32_t)fminf(p.arg[1], 10000.0f) : 1;
    txPrintf("OK STREAM on=%d div=%lu", s_streaming ? 1 : 0, (unsigned long)s_streamDiv);
  } else if (strcmp(cmd, "WD") == 0) {
    if (p.nargs < 1 || p.arg[0] < 0.0f) {
      txLine("ERR WD BAD_ARGS");
      return;
    }
    // 0 = off; otherwise clamp to 100 ms .. 10 min (also avoids float->int overflow)
    s_wdTimeoutMs = (p.arg[0] == 0.0f) ? 0 : (uint32_t)fminf(fmaxf(roundf(p.arg[0]), 100.0f), 600000.0f);
    txPrintf("OK WD ms=%lu", (unsigned long)s_wdTimeoutMs);
  } else if (strcmp(cmd, "ZERO_SENSOR") == 0) {
    g_zeroSensorRequest = true;  // applied by the sensor task on its next sample (FW-13)
    txLine("OK ZERO_SENSOR");
  } else if (strcmp(cmd, "CLEAR_FAULTS") == 0) {
    flagClear(Flag::LATCHED_MASK);
    txLine("OK CLEAR_FAULTS");
  } else if (strcmp(cmd, "EN") == 0) {
    postMotion("EN", MotionCmd::ENABLE, p, 1, 1);
  } else if (strcmp(cmd, "ZERO_MOTOR") == 0) {
    postMotion("ZERO_MOTOR", MotionCmd::ZERO_MOTOR, p, 0, 0);
  } else if (strcmp(cmd, "JOG") == 0) {
    postMotion("JOG", MotionCmd::JOG, p, 1, 1);
  } else if (strcmp(cmd, "GOTO") == 0) {
    postMotion("GOTO", MotionCmd::GOTO, p, 1, 2);
  } else if (strcmp(cmd, "STEP") == 0) {
    postMotion("STEP", MotionCmd::STEP, p, 2, 2);
  } else if (strcmp(cmd, "START") == 0) {
    postMotion("START", MotionCmd::START, p, 0, 2);
  } else if (strcmp(cmd, "SINE") == 0) {
    postMotion("SINE", MotionCmd::SINE, p, 2, 3);
  } else if (strcmp(cmd, "CHIRP") == 0) {
    postMotion("CHIRP", MotionCmd::CHIRP, p, 4, 4);
  } else if (strcmp(cmd, "STOP") == 0) {
    postMotion("STOP", MotionCmd::STOP, p, 0, 0);
  } else if (strcmp(cmd, "ESTOP") == 0) {
    postMotion("ESTOP", MotionCmd::ESTOP, p, 0, 0);
  } else {
    txPrintf("ERR %s UNKNOWN_COMMAND", cmd);
  }
}

void pollSerialInput() {
  while (Serial.available() > 0) {
    const int c = Serial.read();
    if (c < 0) break;
    s_lastRxMs = millis();
    s_hostSeen = true;
    s_wdTripped = false;
    if (c == '\n' || c == '\r') {
      if (s_rxOverflow) {
        txLine("ERR LINE BAD_ARGS detail=LINE_TOO_LONG");
      } else if (s_rxLen > 0) {
        s_rx[s_rxLen] = '\0';
        handleLine(s_rx);
      }
      s_rxLen = 0;
      s_rxOverflow = false;
    } else if (s_rxLen < RX_LINE_MAX - 1) {
      s_rx[s_rxLen++] = (char)c;
    } else {
      s_rxOverflow = true;
    }
  }
}

// FW-17: stop the motion if the host goes silent while the wall is moving.
void checkHostWatchdog() {
  if (s_wdTimeoutMs == 0 || !s_hostSeen || s_wdTripped) return;
  const uint32_t silence = millis() - s_lastRxMs;
  if (silence <= s_wdTimeoutMs) return;
  if (!motionStateNeedsHost(g_motionState.load())) return;
  MotionCommand c = {};
  c.type = MotionCmd::STOP;
  c.reason = StopReason::HOST_TIMEOUT;
  if (!motionPost(c)) return;  // queue full: try again on the next pass
  s_wdTripped = true;
  flagSet(Flag::HOST_TIMEOUT);
  txPrintf("EVT HOST_TIMEOUT silence_ms=%lu", (unsigned long)silence);
}

void reportDrops() {
  const uint32_t now = millis();
  if (now - s_lastDropReportMs < DROP_REPORT_INTERVAL_MS) return;
  s_lastDropReportMs = now;
  const uint32_t drops = g_telemetryDrops.load();
  if (drops != s_reportedDrops) {
    s_reportedDrops = drops;
    txPrintf("EVT TELEMETRY_DROPPED total=%lu", (unsigned long)drops);
  }
}

void commsTask(void*) {
  // Serial is started here so its UART interrupt is installed on core 0.
  Serial.setRxBufferSize(1024);
  Serial.setTxBufferSize(8192);
  Serial.begin(SERIAL_BAUD);
  vTaskDelay(pdMS_TO_TICKS(20));

  txLine("");
  txPrintf("# %s firmware %s (protocol %d). Type HELP for commands. Telemetry is off until STREAM 1.",
           OMTP_FW_NAME, OMTP_FW_VERSION, OMTP_PROTOCOL_VERSION);
  printConfig();  // FW-16: report configuration on connection
  txPrintf("READY %s %s %d", OMTP_FW_NAME, OMTP_FW_VERSION, OMTP_PROTOCOL_VERSION);
  txFlush();

  for (;;) {
    // 1. Telemetry: wait briefly for the next sample, then drain what is queued.
    TelemetrySample s;
    if (xQueueReceive(g_telemetryQueue, &s, pdMS_TO_TICKS(2)) == pdTRUE) {
      int n = 0;
      do {
        s_last = s;
        if (s_streaming && (s.seq % s_streamDiv) == 0) sendSample(s);
      } while (++n < MAX_SAMPLES_PER_PASS && xQueueReceive(g_telemetryQueue, &s, 0) == pdTRUE);
    }
    // 2. Events / replies from the other tasks.
    EventLine ev;
    while (xQueueReceive(g_eventQueue, &ev, 0) == pdTRUE) txLine(ev.text);
    txFlush();
    // 3. Commands.
    pollSerialInput();
    txFlush();
    // 4. Safety and housekeeping.
    checkHostWatchdog();
    reportDrops();
    txFlush();
  }
}

}  // namespace

void commsStartTask() {
  xTaskCreatePinnedToCore(commsTask, "omtp_comms", COMMS_TASK_STACK, nullptr, COMMS_TASK_PRIORITY, nullptr,
                          COMMS_CORE);
}
