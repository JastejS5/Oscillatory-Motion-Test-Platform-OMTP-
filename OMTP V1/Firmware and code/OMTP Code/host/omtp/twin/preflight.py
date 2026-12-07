"""Preflight (OMTP-TWIN-REQ §8.4, TW-A12/A13): predict and check a plan before
any real run.

For every action: peak cart excursion against the cart travel limit (with a
margin), wall speed and acceleration against the firmware maxima (clamps are
reported), wall force and stepper torque margin (TW-M9), expected duration, and
for sweeps the dwell each point needs (2 % settling ~ 4 / (zeta wn)) against
the `settle` setting. Verdict per action and overall: pass / warn / refuse.

Amplitudes: steps are simulated on the firmware's trapezoid wall profile;
sines, sweeps and ramps use the steady-state response |H(f)| A (linear M1) and
the describing function with Coulomb friction (M2); the larger is used (TW-A13:
the conservative choice, as no measured amplitude is given).
"""

from __future__ import annotations

import math

import numpy as np

from ..analysis.sine_response import max_sine_amplitude
from ..config import FirmwareConfig
from ..plan import _bool, parse_plan
from .blocks import parse_level
from .frf import df_response
from .params import ParamSet
from .plant import simulate, torque_check

CART_MARGIN = 0.9  # refuse above 90 % of the cart travel limit
WARN_MARGIN = 0.75
TORQUE_REFUSE, TORQUE_WARN = 1.0, 1.5
MOTION_ACTIONS = ("step", "sine", "sweep", "ramp", "goto", "home", "free")


def trapezoid(a_mm: float, b_mm: float, v: float, acc: float, dt: float = 1e-3, pre_s: float = 0.2,
              post_s: float = 2.0) -> tuple[np.ndarray, np.ndarray, float]:
    """Wall profile of a ramped move A -> B (the firmware's ramp generator): t, x_w, move time."""
    d = abs(b_mm - a_mm)
    s = 1.0 if b_mm >= a_mm else -1.0
    if d * acc < v * v:  # triangle
        ta = math.sqrt(d / acc)
        v = acc * ta
        tc = 0.0
    else:
        ta = v / acc
        tc = (d - v * ta) / v
    T = 2 * ta + tc
    t = np.arange(0.0, pre_s + T + post_s, dt)
    tm = np.clip(t - pre_s, 0.0, T)
    pos = np.where(tm < ta, 0.5 * acc * tm**2,
                   np.where(tm < ta + tc, 0.5 * acc * ta**2 + v * (tm - ta),
                            d - 0.5 * acc * (T - tm) ** 2))
    return t, a_mm + s * pos, T


def _verdict(reasons: list[tuple[str, str]]) -> str:
    levels = [lvl for lvl, _ in reasons]
    return "refuse" if "refuse" in levels else ("warn" if "warn" in levels else "pass")


def _cart_check(peak_mm: float, limit_mm: float, reasons: list) -> None:
    if peak_mm > CART_MARGIN * limit_mm:
        reasons.append(("refuse", f"predicted cart excursion {peak_mm:.1f} mm exceeds {CART_MARGIN:.0%} of the cart "
                                  f"travel limit {limit_mm:g} mm"))
    elif peak_mm > WARN_MARGIN * limit_mm:
        reasons.append(("warn", f"predicted cart excursion {peak_mm:.1f} mm is above {WARN_MARGIN:.0%} of the limit "
                                f"{limit_mm:g} mm"))


def _torque_reason(margin, reasons: list, where: str) -> None:
    if margin is None:
        return
    if margin < TORQUE_REFUSE:
        reasons.append(("refuse", f"{where}: required torque exceeds the pull-out torque (margin {margin:.2f})"))
    elif margin < TORQUE_WARN:
        reasons.append(("warn", f"{where}: torque margin only {margin:.2f}"))


def _sine_point(f, amp, plants, actuator, cfg, measured_peak_ratio: float | None = None) -> dict:
    """Steady-state cart amplitude, wall force, torque margin at one frequency.

    Amplitude: the larger of M1 (linear) and M2 (describing function). TW-A13: when a
    measured sweep shows M1 over-predicting the resonant peak (measured_peak_ratio given),
    M2 is used, but never less than measured_peak_ratio x amplitude."""
    w = 2 * math.pi * f
    pl1, pl2 = plants
    x1 = df_response(pl1, f, amp, friction=False)
    x2 = df_response(pl2, f, amp, friction=True)
    x2a = x2["X_mm"] if x2["X_mm"] is not None else 0.0
    if measured_peak_ratio:
        X = max(x2a, min(x1["X_mm"], measured_peak_ratio * amp))
    else:
        X = max(x1["X_mm"], x2a)
    H = complex(x1["ratio"] * math.cos(math.radians(x1["phase_deg"])),
                x1["ratio"] * math.sin(math.radians(x1["phase_deg"])))
    m_wall = float(actuator.get("m_wall_kg", 0.0) or 0.0)
    F = abs(pl1.k1 * (1 - H)) * amp * 1e-3 + m_wall * w * w * amp * 1e-3
    r_p = cfg.motor_mm_per_rev * 1e-3 / (2 * math.pi)
    rpm = amp * w / cfg.motor_mm_per_rev * 60.0
    out = {"f_Hz": f, "amp_mm": amp, "cart_amp_M1_mm": x1["X_mm"], "cart_amp_M2_mm": x2["X_mm"],
           "cart_amp_mm": X, "wall_speed_mm_s": amp * w, "wall_accel_mm_s2": amp * w * w,
           "F_wall_N": F, "torque_Nm": F * r_p, "rpm": rpm}
    table = actuator.get("pullout_torque_Nm_vs_rpm") or []
    if len(table) >= 2 and F > 0:
        tab = np.asarray(sorted(table), dtype=float)
        out["torque_margin"] = float(np.interp(rpm, tab[:, 0], tab[:, 1]) / (F * r_p))
    return out


def preflight_action(name: str, pos: list, kw: dict, params: ParamSet | None, cfg: FirmwareConfig,
                     config=None) -> dict:
    reasons: list[tuple[str, str]] = []
    pred: dict = {}
    duration = 0.0
    if name not in MOTION_ACTIONS:
        return {"verdict": "pass", "reasons": [], "predicted": {}, "duration_s": 0.0}
    if params is None:
        reasons.append(("warn", "no parameter set: only the firmware limits are checked"))
        plants = None
        cart_limit = cfg.travel_limit_mm
    else:
        plants = (params.plant(config, friction=False), params.plant(config))
        ev = (params.data.get("evidence") or {}).get("measured_peak_ratio")
        m1_peak = plants[0].G0 / (2 * plants[0].zeta) if plants[0].zeta > 0 else float("inf")
        # TW-A13: measured evidence that M1 over-predicts the peak -> M2 near resonance
        peak_ev = float(ev) if ev and m1_peak > float(ev) else None
        if peak_ev:
            pred["amplitude_model"] = f"M2 (measured peak ratio {peak_ev:.3g} < M1's {m1_peak:.3g})"
        cl = params.get("cart_travel_limit_mm")
        cart_limit = cl if cl and cl > 0 else cfg.travel_limit_mm
    actuator = params.actuator() if params else {}
    pred["cart_travel_limit_mm"] = cart_limit
    if name == "step":
        a, b = float(pos[0]), float(pos[1])
        v = float(kw.get("speed") or cfg.max_speed_mm_s)
        acc = float(kw.get("accel") or cfg.max_accel_mm_s2)
        acc_lim = cfg.step_max_accel_neg_mm_s2 if b < a else cfg.step_max_accel_mm_s2  # -x: against the spring
        for which, val, lim in (("speed", v, cfg.step_max_speed_mm_s), ("accel", acc, acc_lim)):
            if val > lim:
                reasons.append(("warn", f"step {which} {val:g} will be clamped to {lim:g} by the firmware"))
        v, acc = min(v, cfg.step_max_speed_mm_s), min(acc, acc_lim)
        for p in (a, b):
            if abs(p) > cfg.travel_limit_mm:
                reasons.append(("warn", f"wall position {p:g} mm will be clamped to the travel limit"))
        rec = float(kw.get("record", 7.0))
        t, xw, T = trapezoid(max(-cfg.travel_limit_mm, min(a, cfg.travel_limit_mm)),
                             max(-cfg.travel_limit_mm, min(b, cfg.travel_limit_mm)), v, acc, post_s=rec)
        pred.update({"wall_speed_peak_mm_s": min(v, math.sqrt(abs(b - a) * acc)), "wall_accel_mm_s2": acc,
                     "move_time_s": T})
        repeat = int(kw.get("repeat", 1))
        duration = repeat * (rec + T + 3.0) + (repeat - 1 + int(_bool(kw.get("back", 0)))) * (
            abs(b - a) / cfg.move_speed_mm_s + float(kw.get("settle", 3.0)))
        if plants:
            peaks = []
            for lvl, pl in zip(("M1", "M2"), plants):
                sim = simulate(t, xw, pl, parse_level(lvl), pl.G0 * xw[0], 0.0)
                peaks.append(float(np.max(np.abs(sim.x_mm))))
                if lvl == "M1":
                    tq = torque_check(t, xw, sim.x_mm, pl, actuator, cfg.motor_mm_per_rev)
                    pred["F_wall_max_N"] = tq["F_wall_max_N"]
                    pred["torque_max_Nm"] = tq["torque_max_Nm"]
                    pred["torque_margin_min"] = tq.get("torque_margin_min")
                    _torque_reason(tq.get("torque_margin_min"), reasons, "step")
            pred.update({"cart_peak_M1_mm": peaks[0], "cart_peak_M2_mm": peaks[1], "cart_peak_mm": max(peaks)})
            _cart_check(max(peaks), cart_limit, reasons)
    elif name in ("sine", "sweep"):
        if name == "sine":
            freqs, amp = [float(pos[0])], float(pos[1])
        else:
            from ..experiments import sweep_frequencies

            freqs = sweep_frequencies(float(pos[0]), float(pos[1]), int(pos[2]), not _bool(kw.get("lin", 0)))
            amp = float(pos[3])
        settle = float(kw.get("settle", 15.0 if name == "sine" else 10.0))
        pts = []
        for f in freqs:
            if f > cfg.sine_max_freq_hz:
                reasons.append(("refuse", f"{f:g} Hz is above SINE_MAX_FREQ_HZ {cfg.sine_max_freq_hz:g}"))
                continue
            a_lim, why = max_sine_amplitude(f, cfg.travel_limit_mm, cfg.max_speed_mm_s, cfg.max_accel_mm_s2,
                                            cfg.sine_limit_margin)
            a = min(amp, a_lim)
            if a < amp:
                reasons.append(("warn", f"{f:.3g} Hz: amplitude {amp:g} -> {a:.3g} mm ({why})"))
            if plants:
                pts.append(_sine_point(f, a, plants, actuator, cfg, peak_ev))
            else:
                pts.append({"f_Hz": f, "amp_mm": a})
            ramp = cfg.sine_ramp_cycles / f
            meas = max(3, math.ceil(2 * f)) / f
            dwell = settle
            if plants:
                pl = plants[0]
                need = 4.0 / max(pl.zeta * pl.wn, 1e-9)
                pts[-1]["dwell_needed_s"] = need
                pts[-1]["settle_s"] = settle
                if need > settle:
                    pts[-1]["may_not_settle"] = True
                dwell = min(need, settle)
            duration += 2 * ramp + dwell + meas + (float(kw.get("time")) if kw.get("time") else 0.0)
        if plants and pts:
            peak = max(p["cart_amp_mm"] for p in pts) * 1.1  # +10 % for the ramp-up transient
            pred["cart_peak_mm"] = peak
            _cart_check(peak, cart_limit, reasons)
            unsettled = [p["f_Hz"] for p in pts if p.get("may_not_settle")]
            if unsettled:
                reasons.append(("warn", f"{len(unsettled)} point(s) need longer than settle={settle:g} s to reach "
                                        f"steady state (2 % settling ~ 4/(zeta wn) = "
                                        f"{pts[0]['dwell_needed_s']:.1f} s): they may be reported unsettled"))
            for p in pts:
                _torque_reason(p.get("torque_margin"), reasons, f"{p['f_Hz']:.3g} Hz")
        pred["points"] = pts
    elif name == "ramp":
        from ..chirp import ChirpProfile

        amp, f0, f1, rate = (float(v) for v in pos[:4])
        prof = ChirpProfile.from_config(cfg, amp, f0, f1, rate)
        duration = prof.duration_s
        fs = np.linspace(min(f0, f1), max(f0, f1), 80)
        if plants:
            pts = [_sine_point(f, prof.amp(f), plants, actuator, cfg, peak_ev) for f in fs]
            peak = max(p["cart_amp_mm"] for p in pts) * 1.1
            pred.update({"cart_peak_mm": peak, "f_at_peak_Hz": float(fs[int(np.argmax([p['cart_amp_mm'] for p in pts]))])})
            _cart_check(peak, cart_limit, reasons)
            for p in pts:
                _torque_reason(p.get("torque_margin"), reasons, f"ramp at {p['f_Hz']:.3g} Hz")
    elif name == "goto":
        x = float(pos[0])
        if abs(x) > cfg.travel_limit_mm:
            reasons.append(("warn", f"goto {x:g} mm will be clamped to the travel limit {cfg.travel_limit_mm:g}"))
        duration = abs(x) / cfg.move_speed_mm_s + 1.0
        if plants:
            pred["cart_static_mm"] = plants[0].G0 * x
            _cart_check(abs(plants[0].G0 * x), cart_limit, reasons)
    elif name == "home":
        duration = float(kw.get("relax", 6.0)) + 2 * cfg.home_offset_mm / cfg.move_speed_mm_s + 5.0
        if plants and cfg.home_offset_mm:
            pred["cart_at_end_stop_mm"] = plants[0].G0 * cfg.home_offset_mm
    elif name == "free":
        x0 = float(kw.get("x0", kw.get("displace", 1.0)))
        duration = float(kw.get("timeout", 60.0))
        _cart_check(abs(x0), cart_limit, reasons)
    return {"verdict": _verdict(reasons), "reasons": [{"level": lvl, "text": t} for lvl, t in reasons],
            "predicted": pred, "duration_s": duration}


def preflight(plan_text: str, params: ParamSet | None, cfg: FirmwareConfig | None = None, config=None) -> dict:
    """Check every action of a plan ('a; b; c'). Overall verdict = worst action verdict."""
    cfg = cfg or FirmwareConfig.defaults()
    actions = []
    for name, pos, kw, text in parse_plan(plan_text):
        try:
            res = preflight_action(name, pos, kw, params, cfg, config)
        except (IndexError, ValueError, TypeError) as exc:
            res = {"verdict": "refuse", "reasons": [{"level": "refuse", "text": f"cannot check: {exc}"}],
                   "predicted": {}, "duration_s": 0.0}
        actions.append({"action": text, **res})
    order = {"pass": 0, "warn": 1, "refuse": 2}
    worst = max((a["verdict"] for a in actions), key=order.get, default="pass")
    return {"verdict": worst, "actions": actions, "duration_s_total": sum(a["duration_s"] for a in actions),
            "params": params.name if params else None}
