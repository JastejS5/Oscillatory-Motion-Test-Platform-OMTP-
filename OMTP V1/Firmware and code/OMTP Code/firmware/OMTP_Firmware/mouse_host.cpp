// ============================================================================
//  mouse_host.cpp  —  minimal USB host HID mouse driver (ESP-IDF usb_host API)
// ============================================================================
//  State machine, run by one client task (core 0):
//    IDLE -> (queued new device) open, pick the mouse interface, claim
//         -> SET_IDLE(0) -> GET_DESCRIPTOR(HID report) -> parse X/Y fields
//         -> (boot fallback for boot mice: SET_PROTOCOL(boot))
//         -> RUNNING: one interrupt-IN transfer, re-submitted from its callback
//         -> (transfer error) RECOVER: clear the endpoint (+CLEAR_FEATURE on a
//            stall) and resubmit; gives up after several failures in a row
//    any  -> (device gone / unsupported) CLOSING -> release, free, close -> IDLE
//  Transfer callbacks run inside usb_host_client_handle_events() in the same
//  task, so the state needs no locking; only the counter and the status
//  atomics are read from other tasks.
//  The USB host is installed from a core-0 task so its interrupt stays off the
//  real-time core (core 1: step ISR, motion, sampler).
// ============================================================================
#include "mouse_host.h"

#include <atomic>
#include <string.h>

#include "config.h"
#include "derived.h"
#include "shared.h"
#include "usb/usb_host.h"

#if !defined(CONFIG_IDF_TARGET_ESP32S3)
#error "OMTP firmware v2 needs an ESP32-S3 (USB host for the mouse). Arduino IDE: Tools > Board > ESP32S3 Dev Module"
#endif

namespace {

constexpr UBaseType_t USB_TASK_PRIORITY = 11;  // core 0: above comms (10)
constexpr BaseType_t USB_CORE = 0;             // keep USB work off the real-time core
constexpr uint32_t USB_TASK_STACK = 4096;
constexpr size_t CTRL_BUF = 8 + 1024;          // setup packet + largest report descriptor we read
constexpr uint32_t CTRL_TIMEOUT_MS = 1500;     // transfer timeout_ms is not supported by IDF: do it here
constexpr int MAX_RECOVERIES = 5;              // consecutive IN-transfer failures before giving up
constexpr int MAX_FIELDS = 4;                  // X/Y fields kept (one per report ID)
constexpr int NEW_DEV_QUEUE = 8;

// HID class requests / descriptor types
constexpr uint8_t HID_CLASS = 0x03;
constexpr uint8_t HID_SUBCLASS_BOOT = 0x01;
constexpr uint8_t HID_PROTOCOL_KEYBOARD = 0x01;
constexpr uint8_t HID_PROTOCOL_MOUSE = 0x02;
constexpr uint8_t DESC_INTERFACE = 0x04;
constexpr uint8_t DESC_ENDPOINT = 0x05;
constexpr uint8_t DESC_HID = 0x21;
constexpr uint8_t DESC_HID_REPORT = 0x22;
constexpr uint8_t HID_SET_IDLE = 0x0A;
constexpr uint8_t HID_SET_PROTOCOL = 0x0B;

constexpr uint16_t USAGE_PAGE_GENERIC_DESKTOP = 0x01;
constexpr uint16_t USAGE_X = 0x30;
constexpr uint16_t USAGE_Y = 0x31;

std::atomic<int32_t> s_counts{0};
usb_host_client_handle_t s_client = nullptr;
SemaphoreHandle_t s_installed = nullptr;
volatile bool s_installOk = false;

enum class St : uint8_t {
  IDLE,
  SET_IDLE,
  WAIT_SET_IDLE,
  GET_REPORT_DESC,
  WAIT_REPORT_DESC,
  WAIT_SET_PROTOCOL,
  START_IN,
  RUNNING,
  RECOVER,
  WAIT_CLEAR_FEATURE,
  RESUBMIT,
  CLOSING
};

// Location of the movement field inside an input report.
struct Field {
  bool found = false;
  uint8_t reportId = 0;    // 0 = the device does not use report IDs
  uint16_t bitOffset = 0;  // from the first byte after the report ID
  uint8_t bitSize = 0;
  int32_t logMin = 0;
  int32_t logMax = 0;
};

struct Layout {
  Field fields[MAX_FIELDS];  // first X/Y field of each report ID
  int nFields = 0;
  uint16_t maxReportBytes = 0;  // longest input report incl. report ID byte
};

struct Dev {
  St st = St::IDLE;
  bool gone = false;
  usb_device_handle_t hdl = nullptr;
  uint16_t vid = 0, pid = 0;
  const char* speed = "?";
  uint8_t iface = 0;
  uint8_t protocol = 0;
  bool claimed = false;
  uint8_t epAddr = 0;
  uint16_t mps = 0;
  uint16_t inLen = 0;
  uint8_t interval = 0;
  uint16_t reportDescLen = 0;
  usb_transfer_t* ctrl = nullptr;
  usb_transfer_t* in = nullptr;
  volatile bool ctrlBusy = false;
  volatile bool ctrlOk = false;
  volatile bool inBusy = false;
  volatile bool needRecover = false;
  volatile bool lastWasStall = false;
  int recoveries = 0;
  TickType_t ctrlSince = 0;
  bool ep0Flushed = false;
  bool halted = false;
  bool boot = false;
  Layout layout;
};
Dev s_dev;

// New-device addresses announced while busy are queued, not dropped.
uint8_t s_newQ[NEW_DEV_QUEUE];
volatile int s_newHead = 0, s_newTail = 0;

// ---------------------------------------------------------------------------
//  HID report descriptor parser: finds the relative X or Y input field(s)
// ---------------------------------------------------------------------------
Layout parseReportDescriptor(const uint8_t* d, int len, uint16_t wantedUsage) {
  struct Globals {
    uint16_t usagePage = 0;
    int32_t logMin = 0, logMax = 0;
    uint32_t reportSize = 0, reportCount = 0;
    uint8_t reportId = 0;
  } g;
  Globals stack[4];
  int sp = 0;
  uint32_t usages[16];
  int nUsages = 0;
  uint32_t usageMin = 0;
  bool hasUsageMin = false;
  bool anyReportId = false;
  // running bit offset per report ID
  uint8_t ids[16];
  uint32_t offs[16];
  int nIds = 0;
  uint32_t spareOff = 0;  // used if a device declares more than 16 report IDs
  auto offsetFor = [&](uint8_t id) -> uint32_t& {
    for (int k = 0; k < nIds; k++)
      if (ids[k] == id) return offs[k];
    if (nIds < 16) {
      ids[nIds] = id;
      offs[nIds] = 0;
      return offs[nIds++];
    }
    return spareOff;
  };

  Layout out;
  int i = 0;
  while (i < len) {
    const uint8_t prefix = d[i++];
    if (prefix == 0xFE) {  // long item: skip
      if (i + 1 >= len) break;
      i += 2 + d[i];
      continue;
    }
    uint8_t size = prefix & 0x03;
    if (size == 3) size = 4;
    if (i + size > len) break;
    const uint8_t type = (prefix >> 2) & 0x03;
    const uint8_t tag = prefix >> 4;
    uint32_t u = 0;
    for (int k = 0; k < size; k++) u |= (uint32_t)d[i + k] << (8 * k);
    int32_t s = (int32_t)u;
    if (size == 1) s = (int8_t)u;
    if (size == 2) s = (int16_t)u;
    i += size;

    if (type == 1) {  // global
      switch (tag) {
        case 0: g.usagePage = (uint16_t)u; break;
        case 1: g.logMin = s; break;
        case 2: g.logMax = (s < g.logMin) ? (int32_t)u : s; break;
        case 7: g.reportSize = u; break;
        case 8:
          g.reportId = (uint8_t)u;
          anyReportId = true;
          break;
        case 9: g.reportCount = u; break;
        case 10: if (sp < 4) stack[sp++] = g; break;
        case 11: if (sp > 0) g = stack[--sp]; break;
        default: break;
      }
    } else if (type == 2) {  // local
      if (tag == 0 && nUsages < 16) usages[nUsages++] = u;
      if (tag == 1) {
        usageMin = u;
        hasUsageMin = true;
      }
    } else if (type == 0) {  // main
      if (tag == 8) {        // Input
        uint32_t& off = offsetFor(g.reportId);
        const bool constant = u & 0x01;
        const bool variable = u & 0x02;
        const bool relative = u & 0x04;
        bool haveField = false;
        for (int k = 0; k < out.nFields; k++)
          if (out.fields[k].reportId == g.reportId) haveField = true;
        // Only scan plausible counts (a corrupt descriptor must not stall this task).
        const uint32_t count = g.reportCount <= 64 ? g.reportCount : 0;
        for (uint32_t f = 0; f < count && !haveField; f++) {
          uint32_t usage = 0;
          if (nUsages > 0) {
            usage = usages[(int)f < nUsages ? f : nUsages - 1];
          } else if (hasUsageMin) {
            usage = usageMin + f;
          }
          uint16_t page = g.usagePage;
          if (usage > 0xFFFF) {  // 4-byte usage carries its own page
            page = usage >> 16;
            usage &= 0xFFFF;
          }
          if (!constant && variable && relative && page == USAGE_PAGE_GENERIC_DESKTOP && usage == wantedUsage &&
              g.reportSize >= 2 && g.reportSize <= 32 && out.nFields < MAX_FIELDS) {
            Field& fd = out.fields[out.nFields++];
            fd.found = true;
            fd.reportId = g.reportId;
            fd.bitOffset = (uint16_t)(off + f * g.reportSize);
            fd.bitSize = (uint8_t)g.reportSize;
            fd.logMin = g.logMin;
            fd.logMax = g.logMax;
            haveField = true;
          }
        }
        off += g.reportSize * g.reportCount;
        const uint32_t bytes = (off + 7) / 8 + (anyReportId ? 1 : 0);
        if (bytes > out.maxReportBytes && bytes < 1024) out.maxReportBytes = (uint16_t)bytes;
      }
      nUsages = 0;  // Input/Output/Feature/Collection/End Collection clear locals
      hasUsageMin = false;
    }
  }
  return out;
}

int32_t extractField(const uint8_t* d, int len, const Field& f) {
  uint32_t v = 0;
  for (uint8_t b = 0; b < f.bitSize; b++) {
    const uint32_t bit = f.bitOffset + b;
    if ((int)(bit >> 3) >= len) return 0;  // short report: treat as no movement
    v |= (uint32_t)((d[bit >> 3] >> (bit & 7)) & 1) << b;
  }
  if (f.logMin < 0 && f.bitSize < 32 && (v & (1u << (f.bitSize - 1)))) {
    v |= ~((1u << f.bitSize) - 1);  // sign-extend
  }
  return (int32_t)v;
}

// ---------------------------------------------------------------------------
//  Transfers
// ---------------------------------------------------------------------------
void handleReport(const uint8_t* data, int n) {
  int32_t v;
  bool saturated;
  if (s_dev.boot) {  // boot protocol: [buttons, dx int8, dy int8, ...]
    if (n < 3) return;
    v = (int8_t)data[MOUSE_AXIS == 0 ? 1 : 2];
    saturated = (v >= 127 || v <= -127);
  } else {
    const Field* f = nullptr;
    const Layout& L = s_dev.layout;
    if (L.fields[0].reportId == 0) {
      f = &L.fields[0];
    } else {
      if (n < 1) return;
      for (int k = 0; k < L.nFields; k++)
        if (L.fields[k].reportId == data[0]) f = &L.fields[k];
      if (f == nullptr) return;  // another report (buttons-only, consumer keys...)
      data++;
      n--;
    }
    v = extractField(data, n, *f);
    saturated = (f->logMax > f->logMin) && (v >= f->logMax || v <= f->logMin);
  }
  if (v != 0) s_counts.fetch_add(v);
  g_mouseReports.fetch_add(1);
  if (saturated) flagSet(Flag::SENSOR_SATURATED);
}

void inCallback(usb_transfer_t* t) {
  s_dev.inBusy = false;
  if (t->status == USB_TRANSFER_STATUS_COMPLETED) {
    handleReport(t->data_buffer, t->actual_num_bytes);
    s_dev.recoveries = 0;
    flagClear(Flag::SENSOR_ERROR);
  } else if (t->status == USB_TRANSFER_STATUS_NO_DEVICE || t->status == USB_TRANSFER_STATUS_CANCELED) {
    return;  // unplugged / shutting down: do not resubmit
  } else {
    // ERROR / STALL / OVERFLOW halt the pipe: resubmitting now would fail.
    g_usbErrors.fetch_add(1);
    flagSet(Flag::SENSOR_ERROR);
    s_dev.lastWasStall = (t->status == USB_TRANSFER_STATUS_STALL);
    s_dev.needRecover = true;
    return;
  }
  if (s_dev.st == St::RUNNING && !s_dev.gone) {
    t->num_bytes = s_dev.inLen;
    if (usb_host_transfer_submit(t) == ESP_OK) {
      s_dev.inBusy = true;
    } else {
      g_usbErrors.fetch_add(1);
      flagSet(Flag::SENSOR_ERROR);
      s_dev.needRecover = true;
    }
  }
}

void ctrlCallback(usb_transfer_t* t) {
  s_dev.ctrlOk = (t->status == USB_TRANSFER_STATUS_COMPLETED);
  s_dev.ctrlBusy = false;
}

bool submitControl(uint8_t bmRequestType, uint8_t bRequest, uint16_t wValue, uint16_t wIndex, uint16_t wLength) {
  usb_transfer_t* t = s_dev.ctrl;
  usb_setup_packet_t* sp = (usb_setup_packet_t*)t->data_buffer;
  sp->bmRequestType = bmRequestType;
  sp->bRequest = bRequest;
  sp->wValue = wValue;
  sp->wIndex = wIndex;
  sp->wLength = wLength;
  t->num_bytes = sizeof(usb_setup_packet_t) + wLength;
  t->device_handle = s_dev.hdl;
  t->bEndpointAddress = 0;
  t->callback = ctrlCallback;
  t->context = nullptr;
  s_dev.ctrlOk = false;
  s_dev.ctrlBusy = true;
  s_dev.ctrlSince = xTaskGetTickCount();
  if (usb_host_transfer_submit_control(s_client, t) != ESP_OK) {
    s_dev.ctrlBusy = false;
    return false;
  }
  return true;
}

bool ctrlTimedOut() {
  return s_dev.ctrlBusy && (xTaskGetTickCount() - s_dev.ctrlSince) > pdMS_TO_TICKS(CTRL_TIMEOUT_MS);
}

// ---------------------------------------------------------------------------
//  Device life cycle
// ---------------------------------------------------------------------------
void fail(const char* why) {
  postLine("EVT SENSOR status=UNSUPPORTED reason=%s vid=0x%04X pid=0x%04X", why, s_dev.vid, s_dev.pid);
  g_usbErrors.fetch_add(1);
  s_dev.st = St::CLOSING;  // release what was taken; this device is then ignored until re-plugged
}

bool submitIn() {
  s_dev.in->device_handle = s_dev.hdl;
  s_dev.in->bEndpointAddress = s_dev.epAddr;
  s_dev.in->callback = inCallback;
  s_dev.in->context = nullptr;
  s_dev.in->num_bytes = s_dev.inLen;
  if (usb_host_transfer_submit(s_dev.in) != ESP_OK) return false;
  s_dev.inBusy = true;
  return true;
}

void openDevice(uint8_t addr) {
  s_dev = Dev();
  if (usb_host_device_open(s_client, addr, &s_dev.hdl) != ESP_OK) {
    s_dev.hdl = nullptr;
    return;  // e.g. a hub port or a device already gone: stay IDLE
  }
  const usb_device_desc_t* dd = nullptr;
  if (usb_host_get_device_descriptor(s_dev.hdl, &dd) == ESP_OK && dd) {
    s_dev.vid = dd->idVendor;
    s_dev.pid = dd->idProduct;
  }
  usb_device_info_t info;
  if (usb_host_device_info(s_dev.hdl, &info) == ESP_OK) {
    s_dev.speed = info.speed == USB_SPEED_LOW ? "LOW" : (info.speed == USB_SPEED_FULL ? "FULL" : "HIGH");
  }
  const usb_config_desc_t* cd = nullptr;
  if (usb_host_get_active_config_descriptor(s_dev.hdl, &cd) != ESP_OK || cd == nullptr) {
    fail("NO_CONFIG_DESCRIPTOR");
    return;
  }

  // Walk the configuration: pick a HID interface with an interrupt IN endpoint.
  // Boot mice score highest; keyboards are never used (a combo receiver lists
  // a keyboard interface too).
  const uint8_t* p = (const uint8_t*)cd;
  const int total = cd->wTotalLength;
  int best = -1;
  struct Cand {
    uint8_t iface, subclass, protocol, ep, interval;
    uint16_t mps, reportLen;
  } cur = {}, sel = {};
  bool inHid = false;
  for (int off = 0; off + 2 <= total;) {
    const uint8_t bLength = p[off];
    const uint8_t bType = p[off + 1];
    if (bLength < 2 || off + bLength > total) break;
    if (bType == DESC_INTERFACE && bLength >= 9) {
      inHid = (p[off + 5] == HID_CLASS) && (p[off + 3] == 0);  // class HID, alternate setting 0
      cur = {};
      cur.iface = p[off + 2];
      cur.subclass = p[off + 6];
      cur.protocol = p[off + 7];
    } else if (inHid && bType == DESC_HID && bLength >= 9) {
      if (p[off + 6] == DESC_HID_REPORT) cur.reportLen = (uint16_t)(p[off + 7] | (p[off + 8] << 8));
    } else if (inHid && bType == DESC_ENDPOINT && bLength >= 7) {
      const uint8_t ep = p[off + 2];
      const uint8_t attr = p[off + 3];
      if ((ep & 0x80) && (attr & 0x03) == 0x03 && cur.ep == 0 && cur.protocol != HID_PROTOCOL_KEYBOARD) {
        cur.ep = ep;
        cur.mps = (uint16_t)((p[off + 4] | (p[off + 5] << 8)) & 0x7FF);
        cur.interval = p[off + 6];
        const int score = (cur.protocol == HID_PROTOCOL_MOUSE) ? 2 : 1;
        if (score > best) {
          best = score;
          sel = cur;
        }
      }
    }
    off += bLength;
  }
  if (best < 0) {
    fail("NO_HID_POINTER_INTERFACE");
    return;
  }
  s_dev.iface = sel.iface;
  s_dev.protocol = sel.protocol;
  s_dev.epAddr = sel.ep;
  s_dev.mps = sel.mps ? sel.mps : 8;
  s_dev.inLen = s_dev.mps;
  s_dev.interval = sel.interval;
  s_dev.reportDescLen = sel.reportLen;
  (void)sel.subclass;

  if (usb_host_interface_claim(s_client, s_dev.hdl, s_dev.iface, 0) != ESP_OK) {
    fail("CLAIM_FAILED");
    return;
  }
  s_dev.claimed = true;
  if (usb_host_transfer_alloc(CTRL_BUF, 0, &s_dev.ctrl) != ESP_OK) {
    fail("NO_MEMORY");
    return;
  }
  s_dev.st = St::SET_IDLE;
}

void closeDevice() {
  if (s_dev.claimed && usb_host_interface_release(s_client, s_dev.hdl, s_dev.iface) != ESP_OK) {
    g_usbErrors.fetch_add(1);
  }
  if (s_dev.ctrl) usb_host_transfer_free(s_dev.ctrl);
  if (s_dev.in) usb_host_transfer_free(s_dev.in);
  if (s_dev.hdl && usb_host_device_close(s_client, s_dev.hdl) != ESP_OK) {
    g_usbErrors.fetch_add(1);
  }
  const bool wasConnected = g_sensorConnected.load();
  s_dev = Dev();
  g_sensorConnected = false;
  g_mouseIntervalMs = 0;
  g_mouseVid = 0;
  g_mousePid = 0;
  flagSet(Flag::SENSOR_NOT_CONNECTED);
  if (wasConnected) postLine("EVT SENSOR status=DISCONNECTED");
}

void startBootFallback(const char* why) {
  if (s_dev.protocol != HID_PROTOCOL_MOUSE) {  // only real boot mice have the fixed boot layout
    fail(why);
    return;
  }
  s_dev.boot = true;
  if (!submitControl(0x21, HID_SET_PROTOCOL, 0, s_dev.iface, 0)) {
    fail("SET_PROTOCOL");
    return;
  }
  s_dev.st = St::WAIT_SET_PROTOCOL;
}

void stepStateMachine() {
  if (s_dev.gone && s_dev.st != St::CLOSING && s_dev.st != St::IDLE) s_dev.st = St::CLOSING;
  if (ctrlTimedOut() && s_dev.st != St::CLOSING) fail("CONTROL_TIMEOUT");

  switch (s_dev.st) {
    case St::IDLE:
      if (s_newHead != s_newTail) {
        const uint8_t addr = s_newQ[s_newTail];
        s_newTail = (s_newTail + 1) % NEW_DEV_QUEUE;
        openDevice(addr);
      }
      break;

    case St::SET_IDLE:
      // SET_IDLE(0): report only on change (some mice otherwise repeat the last
      // report, which would count the same movement twice). A STALL is fine.
      if (!submitControl(0x21, HID_SET_IDLE, 0, s_dev.iface, 0)) {
        s_dev.st = St::GET_REPORT_DESC;
        break;
      }
      s_dev.st = St::WAIT_SET_IDLE;
      break;

    case St::WAIT_SET_IDLE:
      if (!s_dev.ctrlBusy) s_dev.st = St::GET_REPORT_DESC;
      break;

    case St::GET_REPORT_DESC: {
      const uint16_t len = s_dev.reportDescLen;
      if (len == 0 || len > CTRL_BUF - 8) {
        startBootFallback("NO_REPORT_DESCRIPTOR");
        break;
      }
      // GET_DESCRIPTOR(Report), standard request to the interface
      if (!submitControl(0x81, 0x06, (uint16_t)(DESC_HID_REPORT << 8), s_dev.iface, len)) {
        startBootFallback("REPORT_DESCRIPTOR_REQUEST");
        break;
      }
      s_dev.st = St::WAIT_REPORT_DESC;
      break;
    }

    case St::WAIT_REPORT_DESC:
      if (s_dev.ctrlBusy) break;
      if (s_dev.ctrlOk) {
        const uint8_t* rd = s_dev.ctrl->data_buffer + sizeof(usb_setup_packet_t);
        const int rlen = s_dev.ctrl->actual_num_bytes - (int)sizeof(usb_setup_packet_t);
        s_dev.layout = parseReportDescriptor(rd, rlen, MOUSE_AXIS == 0 ? USAGE_X : USAGE_Y);
      }
      if (s_dev.layout.nFields > 0) {
        s_dev.boot = false;
        // Size the IN transfer for the longest input report (multiple of MPS, <= 64 bytes).
        const uint16_t need = s_dev.layout.maxReportBytes;
        if (need > s_dev.mps) {
          const uint16_t n = (uint16_t)(((need + s_dev.mps - 1) / s_dev.mps) * s_dev.mps);
          if (n <= 64) s_dev.inLen = n;
        }
        s_dev.st = St::START_IN;  // devices start in report protocol after enumeration
      } else {
        startBootFallback("NO_RELATIVE_AXIS_IN_REPORT");
      }
      break;

    case St::WAIT_SET_PROTOCOL:
      if (!s_dev.ctrlBusy) s_dev.st = St::START_IN;  // a STALL here is tolerated
      break;

    case St::START_IN:
      if (usb_host_transfer_alloc(s_dev.inLen, 0, &s_dev.in) != ESP_OK) {
        fail("NO_MEMORY");
        break;
      }
      s_dev.st = St::RUNNING;
      if (!submitIn()) {
        fail("IN_SUBMIT");
        break;
      }
      g_mouseVid = s_dev.vid;
      g_mousePid = s_dev.pid;
      g_mouseIntervalMs = s_dev.interval;
      g_sensorConnected = true;
      flagClear(Flag::SENSOR_NOT_CONNECTED | Flag::SENSOR_ERROR);
      postLine(
          "EVT SENSOR status=CONNECTED vid=0x%04X pid=0x%04X speed=%s interval_ms=%u protocol=%s bits=%u axis=%s",
          s_dev.vid, s_dev.pid, s_dev.speed, s_dev.interval, s_dev.boot ? "BOOT" : "REPORT",
          s_dev.boot ? 8u : (unsigned)s_dev.layout.fields[0].bitSize, MOUSE_AXIS == 0 ? "X" : "Y");
      break;

    case St::RUNNING:
      if (s_dev.needRecover && !s_dev.inBusy) s_dev.st = St::RECOVER;
      break;

    case St::RECOVER:
      // The pipe is halted after a failed transfer: flush and clear it, then
      // (after a STALL) clear the device's endpoint halt, then resubmit.
      s_dev.needRecover = false;
      if (++s_dev.recoveries > MAX_RECOVERIES) {
        fail("IN_TRANSFER_KEEPS_FAILING");
        break;
      }
      usb_host_endpoint_halt(s_dev.hdl, s_dev.epAddr);
      usb_host_endpoint_flush(s_dev.hdl, s_dev.epAddr);
      usb_host_endpoint_clear(s_dev.hdl, s_dev.epAddr);
      if (s_dev.lastWasStall && submitControl(0x02, 0x01 /*CLEAR_FEATURE*/, 0 /*ENDPOINT_HALT*/, s_dev.epAddr, 0)) {
        s_dev.st = St::WAIT_CLEAR_FEATURE;
      } else {
        s_dev.st = St::RESUBMIT;
      }
      break;

    case St::WAIT_CLEAR_FEATURE:
      if (!s_dev.ctrlBusy) s_dev.st = St::RESUBMIT;
      break;

    case St::RESUBMIT:
      s_dev.st = St::RUNNING;
      if (!submitIn()) {
        g_usbErrors.fetch_add(1);
        s_dev.needRecover = true;  // RUNNING sends it back to RECOVER (bounded by MAX_RECOVERIES)
      }
      break;

    case St::CLOSING:
      if (s_dev.inBusy && s_dev.hdl && s_dev.epAddr && !s_dev.halted) {
        // Cancel a pending IN transfer (mice NAK until they move).
        s_dev.halted = true;
        usb_host_endpoint_halt(s_dev.hdl, s_dev.epAddr);
        usb_host_endpoint_flush(s_dev.hdl, s_dev.epAddr);
        usb_host_endpoint_clear(s_dev.hdl, s_dev.epAddr);
      }
      if (ctrlTimedOut() && s_dev.hdl && !s_dev.ep0Flushed) {
        // A control transfer that never completes: cancel it on the default pipe.
        s_dev.ep0Flushed = true;
        usb_host_endpoint_halt(s_dev.hdl, 0);
        usb_host_endpoint_flush(s_dev.hdl, 0);
        usb_host_endpoint_clear(s_dev.hdl, 0);
      }
      if (!s_dev.inBusy && !s_dev.ctrlBusy) closeDevice();
      break;
  }
}

void clientEventCallback(const usb_host_client_event_msg_t* msg, void*) {
  if (msg->event == USB_HOST_CLIENT_EVENT_NEW_DEV) {
    const int next = (s_newHead + 1) % NEW_DEV_QUEUE;
    if (next != s_newTail) {
      s_newQ[s_newHead] = msg->new_dev.address;
      s_newHead = next;
    }
  } else if (msg->event == USB_HOST_CLIENT_EVENT_DEV_GONE) {
    if (s_dev.hdl != nullptr && msg->dev_gone.dev_hdl == s_dev.hdl) s_dev.gone = true;
  }
}

void hostDaemonTask(void*) {
  // Installed here (core 0) so the USB interrupt is allocated on core 0.
  usb_host_config_t hc = {};
  hc.skip_phy_setup = false;
  hc.intr_flags = ESP_INTR_FLAG_LEVEL1;
  s_installOk = (usb_host_install(&hc) == ESP_OK);
  xSemaphoreGive(s_installed);
  if (!s_installOk) {
    vTaskDelete(nullptr);
    return;
  }
  for (;;) {
    uint32_t flags = 0;
    usb_host_lib_handle_events(portMAX_DELAY, &flags);
    if (flags & USB_HOST_LIB_EVENT_FLAGS_NO_CLIENTS) usb_host_device_free_all();
  }
}

void clientTask(void*) {
  usb_host_client_config_t cfg = {};
  cfg.is_synchronous = false;
  cfg.max_num_event_msg = 8;
  cfg.async.client_event_callback = clientEventCallback;
  cfg.async.callback_arg = nullptr;
  if (usb_host_client_register(&cfg, &s_client) != ESP_OK) {
    postLine("EVT FAULT code=USB_CLIENT_REGISTER_FAILED");
    vTaskDelete(nullptr);
    return;
  }
  for (;;) {
    usb_host_client_handle_events(s_client, pdMS_TO_TICKS(5));
    stepStateMachine();
  }
}

}  // namespace

bool mouseHostInit() {
  flagSet(Flag::SENSOR_NOT_CONNECTED);
  s_installed = xSemaphoreCreateBinary();
  if (s_installed == nullptr ||
      xTaskCreatePinnedToCore(hostDaemonTask, "omtp_usbd", USB_TASK_STACK, nullptr, USB_TASK_PRIORITY, nullptr,
                              USB_CORE) != pdPASS) {
    postLine("EVT FAULT code=USB_TASK_CREATE_FAILED");
    return false;
  }
  if (xSemaphoreTake(s_installed, pdMS_TO_TICKS(2000)) != pdTRUE || !s_installOk) {
    postLine("EVT FAULT code=USB_HOST_INSTALL_FAILED detail=check_Tools_USB_Mode_and_CDC_On_Boot");
    return false;
  }
  if (xTaskCreatePinnedToCore(clientTask, "omtp_usbc", USB_TASK_STACK, nullptr, USB_TASK_PRIORITY, nullptr,
                              USB_CORE) != pdPASS) {
    postLine("EVT FAULT code=USB_TASK_CREATE_FAILED");
    return false;
  }
  // FW-14 (v2): report the sensor status at start-up; CONNECTED follows when a mouse enumerates.
  postLine("EVT SENSOR status=DISCONNECTED");
  return true;
}

int32_t mouseCounts() { return s_counts.load(); }
