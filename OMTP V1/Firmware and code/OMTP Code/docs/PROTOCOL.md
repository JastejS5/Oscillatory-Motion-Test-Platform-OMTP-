# OMTP Serial Protocol — v7

Contract between the ESP32 firmware (`firmware/OMTP_Firmware`) and the host
(`host/omtp`). The Python simulator (`host/omtp/simulator.py`) implements the same
protocol. **Any change here must be made in all three places and the
`PROTOCOL_VERSION` bumped.**

* Link: the ESP32-S3 DevKitC-1's **UART** port (USB-UART bridge), **921600 baud, 8N1**.
  (The board's native USB pins are the USB *host* for the mouse sensor.)
* **v7 (firmware 2.5.0):** config key `STEP_MAX_ACCEL_NEG_MM_S2`: a step toward −x (B < A, against the
  spring) is clamped to it (`EVT CLAMP ... reason=STEP_MAX_ACCEL_NEG`); toward +x `STEP_MAX_ACCEL_MM_S2` as before.
* **v6 (firmware 2.4.0):** config key `HOME_OFFSET_MM` — with the driver disabled the spring pulls
  the wall onto an end stop; the true centre is this far from it in −x. Not used by the firmware; the
  host's scripted homing (`host/omtp/rig.py`) uses it. No command changes.
* **v5 (firmware 2.3.0):** `START [speed_mm_s] [accel_mm_s2]` — the step's speed and
  acceleration may be chosen up to the new step-only ceilings `STEP_MAX_SPEED_MM_S` /
  `STEP_MAX_ACCEL_MM_S2` (config keys; clamped above with `EVT CLAMP reason=STEP_MAX_SPEED|STEP_MAX_ACCEL`).
  Without arguments `START` behaves as in v4. Jog, positioning, sine and chirp keep the `MAX_` limits.
* **v4 (firmware 2.2.0):** `SENSOR MOUSE|TOF` selects which ESP32 sensor feeds `x` (USB mouse
  or VL6180X time-of-flight on GPIO8/9); `EVT TOF`; config keys `TOF_*`; `STATUS` adds
  `source tof tof_mm tof_samples tof_errors`. Fault bits 0/3 describe the *active* sensor.
* **v3 (firmware 2.1.0):** new `CHIRP` command (continuous frequency ramp), `EVT CHIRP_START`,
  `SINE_RAMP_DOWN reason=SWEEP_DONE`, config key `CHIRP_MAX_RATE_HZ_S`; commands take up to 4 numbers.
* **v2 changes (sensor = USB mouse, AS5600 retired):** fault bits 0/1/3 now describe the
  mouse (bits 2, 4, 10 unused); `EVT MAGNET` → `EVT SENSOR`; `STATUS` sensor fields;
  config keys `MOUSE_CPI`, `MOUSE_AXIS`, `PC_MOUSE_PHASE_DELAY_S`, `SENSOR_TYPE` replace
  `SENSOR_MM_PER_REV`, `I2C_CLOCK_HZ`; `ERR EN NO_MOTOR` from the "PC MOUSE ONLY" stand-in.
* Plain ASCII, one message per line, terminated by `\n` (a preceding `\r` is ignored).
* Commands are case-insensitive; arguments are separated by spaces (commas also accepted).
* Units: mm, mm/s, Hz, seconds; timestamps are ESP32 microseconds since boot.
* Easy to drive by hand from the Arduino Serial Monitor (set 921600 baud, "Newline").
  For manual testing send `WD 0` first (see `WD` below), and `STREAM 1 100` gives a
  readable 10 Hz telemetry stream.

---

## 1. Host → firmware commands

| Command | Arguments | Meaning | Req. |
|---|---|---|---|
| `PING` | – | Heartbeat. No reply. Any received line also counts as a heartbeat. | FW-17 |
| `GET_CONFIG` | – | Report all configuration constants (block below). | FW-16 |
| `STATUS` | – | One `STATUS` line with the current state. | UI-5 |
| `STREAM` | `0`\|`1` `[div]` | Telemetry off/on. `div` ≥ 1 sends every div-th sample (default 1). Off at boot. | FW-15 |
| `WD` | `<ms>` | Host-watchdog timeout; `0` disables, otherwise clamped to 100–600000 ms. Default `HOST_TIMEOUT_MS`. | FW-17 |
| `EN` | `0`\|`1` | Disable / enable the TB6600. Disabling stops all motion immediately and invalidates the motor zero. | FW-5 |
| `ZERO_SENSOR` | – | Current cart position becomes x = 0 (any mode). | FW-13 |
| `ZERO_MOTOR` | – | Current wall position becomes x_cmd = 0; motor zero becomes valid. Driver must be enabled and the wall stationary. | FW-2 |
| `JOG` | `-1`\|`0`\|`+1` | Jog left / stop (decelerate + hold) / right at `JOG_SPEED_MM_S`, stopping at the travel limit. | FW-4 |
| `GOTO` | `<x_mm> [speed_mm_s]` | Positioning move (default speed `MOVE_SPEED_MM_S`). | FW-1/3 |
| `STEP` | `<a_mm> <b_mm>` | Move to A and arm a step to B. | FW-6 |
| `START` | `[speed_mm_s] [accel_mm_s2]` | Execute the armed step A→B. Default `MAX_SPEED_MM_S` / `MAX_ACCEL_MM_S2`; values must be > 0 and are clamped to `STEP_MAX_SPEED_MM_S` / `STEP_MAX_ACCEL_MM_S2` (v5). `EVT STEP_START` reports the values used. | FW-6 |
| `SINE` | `<amp_mm> <f_hz> [cycles]` | Sinusoid about motor zero. `cycles` = number of full-amplitude cycles (0/omitted = until `STOP`). Moves to 0 first if needed. | FW-7/8 |
| `CHIRP` | `<amp_mm> <f0_hz> <f1_hz> <rate_hz_per_s>` | Continuous frequency ramp from f0 to f1 at `rate` (≤ `CHIRP_MAX_RATE_HZ_S`), about motor zero; amplitude reduced per frequency (see below). Ends by itself (ramp-down at f1). | §9 |
| `SENSOR` | `MOUSE`\|`TOF` (none: report) | Which ESP32 sensor feeds `x`. `ERR SENSOR TOF_NOT_FOUND` if no VL6180X answered. Both sensors are zeroed by `ZERO_SENSOR`. | v4 |
| `STOP` | – | Controlled stop within the accel limit, then hold. A sine or chirp ramps its envelope down. | FW-9 |
| `ESTOP` | – | Emergency: stop pulses immediately **and disable the driver** (motor zero becomes invalid). Processed in order with other commands (the queue is drained every 1 ms). | – |
| `CLEAR_FAULTS` | – | Clear latched fault flags. | – |
| `HELP` | – | Human-readable command list (`#` lines). | – |

Preconditions enforced by the firmware (authoritative, FW-18):

* Motion commands need the driver enabled (`ERR <cmd> DRIVER_DISABLED`).
* `GOTO`, `STEP`, `START`, `SINE` need a valid motor zero (`ERR <cmd> ZERO_INVALID`).
* `JOG` is allowed without a valid zero (so the operator can find the centre), but then the
  soft travel limit cannot be applied (`EVT JOG_UNLIMITED`).
* Positions are clamped to ±`TRAVEL_LIMIT_MM`; speeds to `MAX_SPEED_MM_S`; accelerations
  never exceed `MAX_ACCEL_MM_S2`; sine amplitude is reduced per FW-8. Every clamp is reported
  with `EVT CLAMP` **before** the command's `OK`.

## 2. Firmware → host messages

Every line starts with a type token:

| Prefix | Format | Notes |
|---|---|---|
| `D,` | `D,<seq>,<t_us>,<xcmd_mm>,<x_mm>,<en>,<state>,<flags>` | Telemetry (FW-15). `seq` increments by 1 per sample (gaps = drops). `xcmd_mm` = position of the steps actually issued (FW-19). |
| `OK` | `OK <CMD> [key=value ...]` | Command accepted. Exactly one `OK` or `ERR` per command (except `PING`, `GET_CONFIG`, `STATUS`, `HELP`). |
| `ERR` | `ERR <CMD> <REASON> [key=value ...]` | Command rejected. |
| `EVT` | `EVT <NAME> [key=value ...]` | Asynchronous event. |
| `CFG_BEGIN` / `CFG` / `CFG_END` | `CFG <KEY> <VALUE>` | Configuration block (FW-16). Sent at boot and on `GET_CONFIG`. |
| `STATUS` | `STATUS key=value ...` | Reply to `STATUS`. |
| `READY` | `READY OMTP <fw_version> <protocol_version>` | Printed once after boot. |
| `#` | free text | Human-readable info; the host logs it. |

### Error reasons
`UNKNOWN_COMMAND`, `BAD_ARGS`, `DRIVER_DISABLED`, `ZERO_INVALID`, `BUSY`, `NOT_ARMED`,
`OUT_OF_RANGE`, `QUEUE_FULL`, `INTERNAL`.

### Events
| Event | Fields |
|---|---|
| `STATE` | `from=<n> to=<n> name=<STATE_NAME>` — every motion-state change |
| `CLAMP` | `param=<name> requested=<v> applied=<v> reason=<TRAVEL_LIMIT\|MAX_SPEED\|MAX_ACCEL\|STEP_MAX_SPEED\|STEP_MAX_ACCEL\|STEP_MAX_ACCEL_NEG>` |
| `DRIVER` | `enabled=0\|1 zero_valid=0\|1` |
| `ZERO_MOTOR` / `ZERO_SENSOR` | – |
| `JOG_UNLIMITED` | jog with invalid motor zero (no soft limit) |
| `LIMIT` | `x_cmd=<mm>` — jog stopped at the travel limit |
| `STEP_ARMED` | `a=<mm> b=<mm>` |
| `STEP_START` | `t_us=<us> a=<mm> b=<mm> speed=<mm/s> accel=<mm/s²>` |
| `STEP_DONE` | `t_us=<us> x_cmd=<mm>` |
| `STEP_CANCELLED` | – |
| `SINE_START` | `t_us=<us> amp=<mm> f=<Hz> cycles=<n>` |
| `SINE_STEADY` | `t_us=<us>` — envelope reached full amplitude (queue-time) |
| `TOF` | `status=FOUND scaling=<1-3> period_ms=<n> max_range_mm=<n>` / `status=NOT_FOUND sda=8 scl=9` / `status=NOT_FOUND reason=I2C_ERRORS` |
| `CHIRP_START` | `t_us=<us> f0 f1 rate amp_f0 amp_f1 ramp_s sweep_s` |
| `SINE_RAMP_DOWN` | `t_us=<us> reason=<CYCLES_DONE\|SWEEP_DONE\|STOP\|HOST_TIMEOUT>` (sine and chirp) |
| `SINE_DONE` | `t_us=<us>` |
| `STOPPING` | `reason=<STOP\|HOST_TIMEOUT\|ESTOP\|DISABLE>` — a stop has begun (state then goes to `STOPPING`/`SINE_RAMP_DOWN` → `IDLE`, or `DISABLED`) |
| `HOST_TIMEOUT` | `silence_ms=<ms>` |
| `SENSOR` | `status=DISCONNECTED` at start-up (FW-14); `status=CONNECTED vid=0x.... pid=0x.... speed=<LOW\|FULL> interval_ms=<n> protocol=<REPORT\|BOOT> bits=<n> axis=<X\|Y>` when a mouse enumerates; `status=DISCONNECTED` when unplugged; `status=UNSUPPORTED reason=<...>` if the device is not a usable mouse |
| `FAULT` | `code=<NAME> ...` — internal fault (e.g. trajectory error) |
| `TELEMETRY_DROPPED` | `total=<n>` (rate-limited) |

### Motion states (`state` field)
| n | Name | Meaning |
|---|---|---|
| 0 | `DISABLED` | Driver disabled (motor free) |
| 1 | `IDLE` | Enabled, holding position |
| 2 | `JOG` | Jogging |
| 3 | `MOVING` | Positioning move (GOTO, to A, to zero before a sine) |
| 4 | `STEP_ARMED` | At A, waiting for `START` |
| 5 | `STEP_MOVING` | Step A→B in progress |
| 6 | `SINE_RAMP_UP` | Sine, envelope ramping up |
| 7 | `SINE_STEADY` | Sine at full amplitude |
| 8 | `SINE_RAMP_DOWN` | Sine, envelope ramping down |
| 9 | `STOPPING` | Controlled deceleration |

### Fault flags (`flags` field, decimal bit mask)
| Bit | Value | Name | Kind |
|---|---|---|---|
| 0 | 1 | `SENSOR_NOT_CONNECTED` | current (no mouse on the ESP32's USB host port) |
| 1 | 2 | `SENSOR_SATURATED` | latched (a mouse report hit its maximum: counts may be lost — move slower or lower the CPI) |
| 3 | 8 | `SENSOR_ERROR` | current (last USB transfer failed) |
| 5 | 32 | `MOTOR_ZERO_INVALID` | current |
| 6 | 64 | `AT_TRAVEL_LIMIT` | current |
| 7 | 128 | `HOST_TIMEOUT` | latched |
| 8 | 256 | `TELEMETRY_OVERFLOW` | latched |
| 9 | 512 | `TRAJ_UNDERRUN` | latched (sine step queue ran empty) |

Latched flags stay set until `CLEAR_FAULTS`.

### Configuration block
```
CFG_BEGIN
CFG FW_NAME OMTP
CFG FW_VERSION 2.0.0
CFG PROTOCOL_VERSION 2
CFG MOTOR_STEPS_PER_REV 200
CFG MICROSTEPS 8
CFG MOTOR_MM_PER_REV 40.000000
CFG MOUSE_CPI 800.000
CFG MOUSE_AXIS 1
CFG SENSOR_DIRECTION 1
CFG TRAVEL_LIMIT_MM 50.000000
CFG MAX_SPEED_MM_S 300.000000
CFG MAX_ACCEL_MM_S2 2000.000000
CFG STEP_MAX_SPEED_MM_S 1000.000000     (v5)
CFG STEP_MAX_ACCEL_MM_S2 30000.000000   (v5)
CFG STEP_MAX_ACCEL_NEG_MM_S2 10000.000000 (v7)
CFG HOME_OFFSET_MM 40.000000           (v6)
CFG JOG_SPEED_MM_S 20.000000
CFG SAMPLE_RATE_HZ 1000
CFG ENABLE_ACTIVE_LEVEL LOW
CFG PHASE_DELAY_S 0.0015000
CFG MOTOR_DIRECTION 1
CFG MOVE_SPEED_MM_S 50.000000
CFG MOVE_ACCEL_MM_S2 500.000000
CFG SINE_RAMP_CYCLES 2
CFG SINE_LIMIT_MARGIN 0.950000
CFG SINE_MAX_FREQ_HZ 20.000000
CFG CHIRP_MAX_RATE_HZ_S 5.000000
CFG SENSOR_TYPE USB_MOUSE,VL6180X
CFG TOF_RANGE_SCALING 2
CFG TOF_PERIOD_MS 20
CFG TOF_MAX_CONVERGENCE_MS 10
CFG TOF_DIRECTION 1
CFG TOF_GAIN 1.000000
CFG TOF_PHASE_DELAY_S 0.0120000
CFG HOST_TIMEOUT_MS 1000
CFG SERIAL_BAUD 921600
CFG PC_MOUSE_PHASE_DELAY_S 0.0030000
CFG SENSOR_TYPE USB_MOUSE
CFG STEPS_PER_MM 40.000000          (derived)
CFG MM_PER_STEP 0.025000            (derived)
CFG MM_PER_COUNT 0.03175000         (derived: 25.4 / MOUSE_CPI)
CFG MAX_MOTOR_RPM 450.000000        (derived)
CFG STEPPER_DRIVER MCPWM_PCNT
CFG_END
```
(The `(derived)` notes are documentation only; they are not sent.)

### Sine amplitude limit (FW-8), identical in firmware, simulator and UI
```
ω     = 2π f
A_max = min( TRAVEL_LIMIT_MM,
             SINE_LIMIT_MARGIN · MAX_SPEED_MM_S  / ω,
             SINE_LIMIT_MARGIN · MAX_ACCEL_MM_S2 / ω² )
```
`SINE_LIMIT_MARGIN` (default 0.95, at most 0.96) keeps the envelope ramps inside the
authoritative limits: the ramps, including a STOP at the worst phase, add at most 4.0 % peak
acceleration (numerically checked).

### Continuous frequency ramp (CHIRP, v3)
`x_cmd(t) = A(f(t)) · e(t) · sin(2π·c(t))`, c = cycles = ∫f dt.
* Ramp-up: `SINE_RAMP_CYCLES` cycles at f0 (raised cosine e).
* Sweep: f moves linearly from f0 to f1 at ±rate; the rate eases in and out (smoothstep)
  over `t_b = min(SINE_RAMP_CYCLES / min(f0, f1), |f1−f0| / rate)` at both ends;
  sweep time `|f1−f0|/rate + t_b`. f and c are continuous everywhere.
* Amplitude per frequency, `u = 2π·rate / ω²`, smooth minimum (p = 6):
  `A = (A_req⁻⁶ + TRAVEL⁻⁶ + A_v⁻⁶ + A_a⁻⁶)^(−1/6)`,
  `A_v = m·V_max / (ω(1+2u))`, `A_a = m·A_max / (ω²(1 + 5.5u + 6u²))`, m = `SINE_LIMIT_MARGIN`.
  Numerically checked (0.3–20 Hz, 0.05–5 Hz/s, STOP at any time): ≤ 0.93 V_max, ≤ 0.995 A_max.
* Ramp-down (end of sweep or STOP): the sweep keeps running while e goes 1 → 0 (Hermite,
  as for the sine) over `SINE_RAMP_CYCLES` cycles of the frequency reached; ends at 0.
* `OK CHIRP amp_f0= amp_f1= f0= f1= rate= duration_s=`; `EVT CLAMP ... reason=FREQUENCY_LIMIT`
  if the request exceeds the amplitude allowed at the top frequency.

### Sine envelope (FW-7)
`x_cmd(t) = A · e(t) · sin(2π f t)`, t measured from the start of the sine.
* Ramp-up over `T_r = SINE_RAMP_CYCLES / f`: `e = ½(1 − cos(π t / T_r))`.
* Ramp-down (STOP, host timeout, or after `cycles` full cycles) starting at `t_d` from the
  current envelope value `e₀` and slope `ė₀`, cubic Hermite over `T_r`:
  `e = h00(s)·e₀ + h10(s)·T_r·ė₀`, `s = (t − t_d)/T_r`, `h00 = 2s³ − 3s² + 1`,
  `h10 = s³ − 2s² + s`. Velocity is continuous at every transition.
* With `cycles = N`, the ramp-down starts at `t = T_r + N/f` and the wall ends exactly at 0.

### STATUS fields (v2)
`state state_name enabled zero_valid x_cmd x flags sensor=<CONNECTED|DISCONNECTED> vid pid
interval_ms reports usb_errors telemetry_drops event_drops streaming div wd_ms uptime_ms`

## 3. Connection sequence used by the host
1. Open the port with DTR/RTS de-asserted (avoids resetting the ESP32).
2. Send `STREAM 0`, then `GET_CONFIG`; wait for `CFG_END` (timeout → "no OMTP device").
3. Send `STATUS`, then `STREAM 1`.
4. Send `PING` every 250 ms while connected.

## 4. PC-mouse sensor mode (host side only — no protocol change)
With the sensor mouse plugged into the PC, the ESP32 still streams telemetry (its `x` is
ignored). The host reads the mouse with the Windows Raw Input API in a separate process,
estimates `offset = t_pc − t_esp` as the sliding 3-s minimum of (arrival time − newest
sample time), and replaces `x` in each telemetry row with the PC mouse position at
`t_esp + offset`, using `MOUSE_CPI`, `MOUSE_AXIS` and `SENSOR_DIRECTION` from `GET_CONFIG`.
Rows are held until the mouse events up to their instant are known (heartbeats every 5 ms).
The ESP32's sensor flags (bits 0, 1, 3) are cleared in this mode. Phase is corrected with
`PC_MOUSE_PHASE_DELAY_S` instead of `PHASE_DELAY_S`.

The host port **"PC MOUSE ONLY"** is a built-in stand-in with no ESP32 and no motor: it only
provides the telemetry clock so a PC mouse can be used on its own (`EN` → `ERR EN NO_MOTOR`).
