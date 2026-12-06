"""Plans of rig actions: parsing and running them (used by omtp_cli.py and by the
digital twin's predict / preflight, which run the same actions on the emulator).
Headless: no Qt.

A plan is actions separated by ';', each "name pos... key=value...", e.g.
    "home; tag session=S1 role=bookend_start; step 0 20 speed=1000 accel=15000"
"""

from __future__ import annotations

import math

def _num(v: str):
    try:
        f = float(v)
    except ValueError:
        return v
    return int(f) if f.is_integer() and "." not in v and "e" not in v.lower() else f


def _bool(v) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "on", "y")


def parse_plan(text: str) -> list[tuple[str, list, dict, str]]:
    plan = []
    for part in text.split(";"):
        toks = part.split()
        if not toks:
            continue
        name = toks[0].lower().replace("-", "_")
        pos, kw = [], {}
        for t in toks[1:]:
            if "=" in t:
                k, v = t.split("=", 1)
                kw[k.lower()] = _num(v)
            else:
                pos.append(_num(t))
        plan.append((name, pos, kw, part.strip()))
    return plan


def _clean(v):
    """JSON-safe values (numpy scalars, NaN -> None)."""
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            v = v.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return str(v)


def _f(v, fmt=".4g") -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "-"
    return format(v, fmt) if isinstance(v, (int, float)) else str(v)


def describe(rec) -> list[str]:
    """Short human summary of a TestRecord."""
    s, r = rec.summary, rec.result
    out = []
    if rec.error:
        out.append(f"  error: {rec.error}")
    if rec.kind == "step" and r is not None:
        out.append(
            f"  G {_f(r.G)}  fn {_f(r.fn, '.4f')} Hz  zeta {_f(r.zeta)} ({r.zeta_source})  "
            f"log-dec {_f(r.zeta_dec)}  viscous {_f(r.zeta_viscous)}  PO {_f(r.PO, '.1f')} %"
        )
        out.append(
            f"  x0 {_f(r.x0, '.3f')}  xf {_f(r.xf, '.3f')} mm  Td {_f(r.Td_peaks)} s  wall move {_f(r.move_time)} s  "
            f"peaks {len(r.ringing_peak_times)}  friction drop {_f(r.fc_drop_mm)} mm/cycle  Fc {_f(r.fc_fit_N)} N"
        )
        if r.k_eff is not None:
            out.append(f"  k_eff {_f(r.k_eff)}  k1 {_f(r.k1)}  k2 {_f(r.k2)} N/m  c {_f(r.c)} N s/m")
    elif rec.kind == "sine" and r is not None:
        out.append(
            f"  f {_f(r.f)} Hz  Xin {_f(r.xin_amp)}  X {_f(r.x_amp)} mm  X/Xin {_f(r.ratio)} ({_f(r.ratio_db, '.2f')} dB)  "
            f"phase raw {_f(r.phase_raw_deg, '.1f')} corr {_f(r.phase_deg, '.1f')} deg  drift {_f(r.x_drift_mm_s)} mm/s"
        )
    elif rec.kind == "sweep":
        for row in rec.table or []:
            out.append(
                f"  {row['f_hz']:7.3f} Hz  A {row['amp_mm']:.3f}  X/Xin {row['ratio']:.4f} ({row['ratio_db']:6.2f} dB)  "
                f"phase {row['phase_corrected_deg']:7.1f} deg"
            )
    else:
        for k, v in s.items():
            out.append(f"  {k}: {_f(v) if isinstance(v, float) else v}")
    for w in rec.warnings:
        out.append(f"  ! {w}")
    if rec.path:
        out.append(f"  saved {rec.path}")
    if rec.table_path:
        out.append(f"  table {rec.table_path}")
    return out


def run_action(rig, name: str, pos: list, kw: dict, say) -> dict:
    """One plan action. Returns a JSON-able dict."""
    out: dict = {}

    def need(n):
        if len(pos) < n:
            raise ValueError(f"'{name}' needs {n} value(s)")

    if name == "status":
        out["status"] = rig.status()
        st = out["status"]
        say(
            f"  driver {'ON' if st['enabled'] else 'off'}, motor zero {'set' if st['motor_zero_set'] else 'NOT set'}, "
            f"{st['state']}, x_cmd {st['x_cmd_mm']} mm, x {st['x_mm']} mm, sensor {st['sensor']}"
            + (f" ({st['sensor_mouse']})" if st["sensor_mouse"] else "")
            + (f", flags {','.join(st['flags'])}" if st["flags"] else "")
        )
    elif name == "home":
        out["home"] = rig.home(relax_s=float(kw.get("relax", 6.0)), offset_mm=kw.get("offset"),
                               zero_sensor=_bool(kw.get("zero_sensor", 1)))
    elif name == "tag":
        # tag key=value ... : tags for all following runs (TW-A7); key= (empty) removes; 'tag clear'
        if pos and str(pos[0]).lower() == "clear":
            rig.tags.clear()
        for k, v in kw.items():
            if v in ("", None):
                rig.tags.pop(k, None)
            else:
                rig.tags[k] = v
        out["tags"] = dict(rig.tags)
        say(f"  tags: {', '.join(f'{k}={v}' for k, v in rig.tags.items()) or '(none)'}")
    elif name == "sim_load":
        need(1)
        out["sim_load"] = rig.sim_load(str(pos[0]), kw.get("config"))
    elif name in ("enable", "disable"):
        rig.enable(name == "enable")
    elif name == "zero_motor":
        rig.zero_motor()
    elif name == "zero_sensor":
        rig.zero_sensor()
    elif name == "clear_faults":
        rig.clear_faults()
    elif name == "stop":
        rig.stop()
    elif name == "wait":
        need(1)
        rig.wait(float(pos[0]))
    elif name == "goto":
        need(1)
        out["x_cmd_mm"] = rig.goto(float(pos[0]), kw.get("speed"))
        say(f"  wall at {out['x_cmd_mm']:.3f} mm")
    elif name == "step":
        need(2)
        a, b = float(pos[0]), float(pos[1])
        repeat, back = int(kw.get("repeat", 1)), _bool(kw.get("back", 0))
        recs = []
        for i in range(repeat):
            if i > 0:
                say(f"  back to A = {a:g} mm, settling {float(kw.get('settle', 3)):g} s")
                rig.goto(a)
                rig.wait(float(kw.get("settle", 3.0)))
            if repeat > 1:
                say(f"  run {i + 1}/{repeat}")
            rec = rig.step(a, b, kw.get("speed"), kw.get("accel"), float(kw.get("record", 7.0)),
                           kw.get("damping"), kw.get("peaks"))
            for line in describe(rec):
                say(line)
            recs.append(rec.to_dict())
        if back:
            rig.goto(a)
            say(f"  back at A = {a:g} mm")
        out["records"] = recs
    elif name == "sine":
        need(2)
        rec = rig.sine(float(pos[0]), float(pos[1]), kw.get("time"), float(kw.get("settle", 15.0)))
        for line in describe(rec):
            say(line)
        out["records"] = [rec.to_dict()]
    elif name == "sweep":
        need(4)
        rec = rig.sweep(float(pos[0]), float(pos[1]), int(pos[2]), float(pos[3]),
                        log_spacing=not _bool(kw.get("lin", 0)), cart_limit_mm=kw.get("cart_limit"),
                        settle_timeout_s=float(kw.get("settle", 10.0)))
        for line in describe(rec):
            say(line)
        out["records"] = [rec.to_dict()]
    elif name == "ramp":
        need(4)
        rec = rig.ramp(float(pos[0]), float(pos[1]), float(pos[2]), float(pos[3]))
        for line in describe(rec):
            say(line)
        out["records"] = [rec.to_dict()]
    elif name == "free":
        rec = rig.free(float(kw.get("threshold", 0.2)), float(kw.get("displace", 1.0)), float(kw.get("timeout", 60.0)))
        for line in describe(rec):
            say(line)
        out["records"] = [rec.to_dict()]
    elif name == "sim_set":
        need(4)
        rig.sim_set(*(float(v) for v in pos[:5]))
    else:
        raise ValueError(f"unknown action '{name}' (see --help)")
    return out


