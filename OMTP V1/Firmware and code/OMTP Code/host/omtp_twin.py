"""OMTP digital twin, offline command line (OMTP-TWIN-REQ §8.1). Never opens a
serial port; non-interactive (TW-A1). With --json only the result envelope goes
to stdout, messages to stderr (TW-A2). Exit codes (TW-A3): 0 ok, 1 usage,
2 input or file error, 3 numerical failure, 4 preflight refused, 5 rig/port.

    py -3.14 omtp_twin.py --json params show NAME
    py -3.14 omtp_twin.py --json replay "step:session=S1" --params NAME --levels M0,M1,M2,M3
    py -3.14 omtp_twin.py --json predict "sweep 4 8 41 1.1" --params NAME --level M2
    py -3.14 omtp_twin.py --json identify free "free:*" "step:*" --mass 0.5 --save-params NAME
Full reference: docs/TWIN.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omtp.twin import io  # noqa: E402  (numpy + scipy only)


class Usage(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):  # usage errors exit 1 (TW-A3), not argparse's 2
        raise Usage(message)


def _say(*a):
    print(*a, file=sys.stderr, flush=True)


def _params(name, required=True):
    from omtp.twin.params import ParamError, ParamSet

    if not name:
        if required:
            raise io.TwinError("MISSING_PARAMS", "a parameter set is needed (--params NAME)",
                               "list them with: omtp_twin.py params list", io.EXIT_USAGE)
        return None
    try:
        return ParamSet.load(name)
    except ParamError as exc:
        raise io.TwinError("PARAMS_INVALID", str(exc), "omtp_twin.py params list / params new NAME") from exc


def _sel(args_runs, session=None):
    specs = list(args_runs or [])
    for s in session or []:
        specs.append(f"*:session={s}")
    if not specs:
        raise io.TwinError("MISSING_INPUT", "no runs given", "paths, globs or selectors like step:session=S1",
                           io.EXIT_USAGE)
    return io.select_runs(specs)


def _range(text: str):
    import numpy as np

    a, b, s = (float(v) for v in text.split(":"))
    return np.arange(a, b + s / 2, s)


def cmd_params(a):
    from omtp.twin.params import ParamSet, list_sets

    if a.op == "list":
        return {"summary": {"parameter_sets": list_sets()}}
    if a.op == "new":
        if a.from_emulator:
            from omtp.simulator import RigPhysics

            ps = ParamSet.from_emulator(RigPhysics(), a.name)
        else:
            ps = ParamSet.template(a.name)
        path = ps.save()
        return {"summary": ps.show(), "outputs": {"params": str(path)}}
    ps = _params(a.name)
    if a.op == "show":
        return {"summary": ps.show()}
    if a.op == "validate":
        return {"summary": {"valid": not ps.validate(), "errors": ps.validate()}}
    if a.op == "set":
        for item in a.values:
            if "=" not in item:
                raise Usage(f"params set expects key=value, got {item!r}")
            k, v = item.split("=", 1)
            if k in ("sensor.mouse_bias", "sensor.delay_s", "sensor.cpi", "sensor.poll_s"):
                ps.params["sensor"][k.split(".", 1)[1]] = v if v == "from_run_cfg" else float(v)
            elif k.startswith("actuator."):
                ps.params["actuator"][k.split(".", 1)[1]] = json.loads(v)
            elif k.startswith("damper."):
                _, dname, field = k.split(".", 2)
                ps.params["damper"].setdefault(dname, {})[field] = float(v)
            elif k.startswith("config."):
                _, cname, field = k.split(".", 2)
                ps.data["configs"].setdefault(cname, {})[field] = v if field == "damper" else float(v)
            else:
                ps.set(k, float(v), source=a.source, sigma=a.sigma, bench=a.bench)
        path = ps.save()
        return {"summary": ps.show(), "outputs": {"params": str(path)}}
    raise Usage(f"unknown params operation {a.op}")


def cmd_runs(a):
    paths = io.select_runs(a.runs or ["*:*"])
    out = []
    for p in paths:
        lr = io.load_run(p)
        out.append({"run": p.name, "kind": lr.kind, "samples": len(lr.run), "tags": lr.tags,
                    "sensor_mode": lr.params.get("sensor_mode"), "x_raw": lr.has_raw})
    return {"summary": {"runs": out}}


def cmd_replay(a):
    from omtp.twin.blocks import parse_levels
    from omtp.twin.replay import replay

    instruments = None
    if a.accel:
        instruments = {"fa_hz": a.fa, "zeta_a": a.zeta_a, "diff": a.diff}
        if a.filter:
            instruments["filter"] = json.loads(a.filter)
    window = tuple(float(v) for v in a.window.split(":")) if a.window else None
    return replay(_sel(a.runs, a.session), _params(a.params), parse_levels(a.levels), a.out, a.solver,
                  a.substeps, a.compare, a.x0, a.config, a.sensor_mode, window, instruments,
                  a.include_unsettled, a.figures, progress=_say)


def cmd_predict(a):
    from omtp.twin.blocks import parse_level
    from omtp.twin.predict import predict

    tags = dict(t.split("=", 1) for t in a.tag or [])
    return predict(a.action, _params(a.params), parse_level(a.level), tags, a.config, a.out, a.sensor_mode,
                   a.seed, progress=_say)


def cmd_identify(a):
    from omtp.twin import identify as idf

    params = _params(a.params, required=False)
    paths = _sel(a.runs, a.session)
    runs = [p.name for p in paths]
    if a.method == "free":
        res = idf.identify_free(paths, params, a.mass, a.threshold, not a.no_step_tail, a.cycles)
        keys = ["c_N_s_m", "Fc_N"]
    elif a.method == "step":
        res = idf.identify_step(paths, params, a.mass)
        keys = ["k1_N_m", "k2_N_m", "c_N_s_m", "Fc_N"]
    elif a.method == "frf":
        m = a.mass or (params.plant().m_total if params else None)
        res = idf.identify_frf(paths, a.fit_delay, a.weighting, a.include_unsettled, m)
        keys = ["k1_N_m", "k2_N_m", "c_N_s_m"]
    elif a.method == "mass":
        masses = [float(v) for v in a.masses.split(",")] if a.masses else None
        res = idf.identify_mass(paths, params, masses)
        keys = ["m_hidden_kg"]
        if res["summary"].get("status") == "ok" and params is not None:
            g0 = params.plant().G0
            res["summary"]["k1_N_m"] = g0 * res["summary"]["k_N_m"]
            res["summary"]["k2_N_m"] = (1 - g0) * res["summary"]["k_N_m"]
            keys += ["k1_N_m", "k2_N_m"]
    elif a.method == "oe":
        if params is None:
            raise io.TwinError("MISSING_PARAMS", "the output-error fit starts from a parameter set (--params)",
                               exit_code=io.EXIT_USAGE)
        res = idf.identify_oe(paths, params, a.names.split(","), a.level)
        keys = a.names.split(",")
    else:
        raise Usage(f"unknown identification method {a.method}")
    out = {"summary": res}
    if a.save_params:
        from omtp.twin.params import ParamError, ParamSet

        try:
            target = ParamSet.load(a.save_params)
        except ParamError:
            target = ParamSet.template(a.save_params) if params is None else ParamSet(dict(params.data), None)
            target.data["name"] = a.save_params
        written = idf.save_identified(target, res, keys, runs)
        path = target.save()
        out["outputs"] = {"params": str(path)}
        out["summary"]["written"] = written
    if a.method == "mass" and a.figures and res["summary"].get("status") == "ok":
        from omtp.twin import figures

        job_id, folder = io.new_job("identify_mass", a.out, ",".join(runs))
        out.setdefault("outputs", {})["figures"] = figures.mass_regression(res, folder)
        out["job_id"] = job_id
    out["provenance"] = io.provenance([str(p) for p in paths], params, command=f"identify {a.method}")
    return out


def cmd_frf(a):
    from omtp.twin import frf as F

    ps = _params(a.params)
    plant = ps.plant(a.config)
    f = _range(a.f) if a.f else None
    summ = {}
    if f is not None:
        th = F.theoretical(plant, f)
        summ["theoretical"] = {k: v for k, v in th.items()}
    else:
        th = F.theoretical(plant, [plant.wn / 6.283185307])
        summ["theoretical"] = {k: v for k, v in th.items() if k not in ("f_Hz", "ratio", "gain_dB", "phase_deg")}
    if a.select is not None:
        r, ph = F.theoretical(plant, [a.select])["ratio"][0], F.theoretical(plant, [a.select])["phase_deg"][0]
        summ["selected"] = {"f_Hz": a.select, "w_rad_s": 6.283185307 * a.select, "ratio": float(r),
                            "M_normalised": float(r / plant.G0), "phase_deg": float(ph),
                            "pointwise": F.pointwise(a.select, float(r), float(ph), plant.G0)}
    if a.friction_df:
        k, v = a.friction_df.split("=")
        fr = f if f is not None else _range(f"{0.5 * plant.wn / 6.283:.3f}:{1.5 * plant.wn / 6.283:.3f}:0.05")
        summ["describing_function"] = (F.df_frf(plant, fr, xin_mm=float(v)) if k.lower() in ("x", "xin")
                                       else F.df_frf(plant, fr, x_target_mm=float(v)))
    if a.fc_from_phase:
        fq, ph, X = (float(v) for v in a.fc_from_phase.split(","))
        summ["fc_from_phase"] = F.fc_from_phase(plant, fq, ph, X, a.delay)
    if a.table:
        from omtp.twin.identify import frf_points_from

        pts, used = frf_points_from(io.select_runs([a.table]), True)
        summ["order"] = F.order_note([p["f"] for p in pts], [p["ratio"] for p in pts], [p["phase_corr"] for p in pts])
        if a.select is not None:
            p = min(pts, key=lambda q: abs(q["f"] - a.select))
            summ["pointwise_measured"] = F.pointwise(p["f"], p["ratio"], p["phase_corr"], a.g0 or plant.G0)
    if a.figures:
        from omtp.twin import figures

        job_id, folder = io.new_job("frf", a.out, ps.hash())
        fr = f if f is not None else _range(f"{0.5 * plant.wn / 6.283:.3f}:{1.5 * plant.wn / 6.283:.3f}:0.01")
        th = F.theoretical(plant, fr)
        files = figures.splane({ps.name: th["poles"]}, folder / "figures")
        return {"summary": summ, "outputs": {"figures": files, "folder": str(folder)}, "job_id": job_id}
    return {"summary": summ, "provenance": io.provenance([], ps, command="frf")}


def cmd_crossval(a):
    from omtp.twin.blocks import parse_levels
    from omtp.twin.validate import crossval

    fit = io.select_runs(io.split_selectors(a.fit))
    pred = io.select_runs(io.split_selectors(a.predict))
    if a.session:
        fit = [p for p in fit if io.load_run(p).tags.get("session") in a.session]
        pred = [p for p in pred if io.load_run(p).tags.get("session") in a.session]
    return crossval(fit, pred, _params(a.params), parse_levels(a.levels), a.mass, a.out, a.update_k)


def cmd_table(a):
    from omtp.twin.validate import validation_table

    return validation_table(_sel(a.runs, a.session), _params(a.params, required=False), a.mass, a.out)


def cmd_bookend(a):
    from omtp.twin.validate import bookend

    return bookend(_sel(a.runs, a.session), _params(a.params, required=False), a.mass, a.tol_fn, a.tol_zeta, a.tol_fc)


def cmd_figures(a):
    from omtp.twin.figures import figures_for_job

    folder = Path(a.folder)
    if not (folder / "metrics.json").exists():
        raise io.TwinError("INPUT_NOT_FOUND", f"{folder} is not a replay job folder (no metrics.json)")
    return {"outputs": {"figures": figures_for_job(folder)}}


def cmd_preflight(a):
    from omtp.twin.preflight import preflight

    res = preflight(a.plan, _params(a.params, required=False), config=a.config)
    out = {"summary": res}
    if res["verdict"] == "refuse":
        out["_exit"] = io.EXIT_PREFLIGHT
    return out


def cmd_damping(a):
    from omtp.twin.demo import damping_demo

    return damping_demo(_params(a.params), tuple(float(v) for v in a.factors.split(",")), out_dir=a.out,
                        figures=not a.no_figures)


def build_parser() -> Parser:
    ap = Parser(prog="omtp_twin.py", description="OMTP digital twin (offline). Reference: docs/TWIN.md")
    ap.add_argument("--json", action="store_true", help="JSON envelope on stdout (messages on stderr)")
    ap.add_argument("--runs-dir", help="where selectors look for runs (default data/runs)")
    sub = ap.add_subparsers(dest="command", parser_class=Parser)

    p = sub.add_parser("params", help="parameter sets: list, show, new, set, validate")
    p.add_argument("op", choices=("list", "show", "new", "set", "validate"))
    p.add_argument("name", nargs="?")
    p.add_argument("values", nargs="*", help="key=value (scalars, sensor.*, actuator.*, damper.NAME.field, config.NAME.field)")
    p.add_argument("--source", default="manual")
    p.add_argument("--sigma", type=float)
    p.add_argument("--bench", type=float, help="bench value (used by M0)")
    p.add_argument("--from-emulator", action="store_true", help="new: copy the emulator's physics")
    p.set_defaults(func=cmd_params)

    p = sub.add_parser("runs", help="list runs with their kind and tags")
    p.add_argument("runs", nargs="*")
    p.set_defaults(func=cmd_runs)

    def common_runs(p):
        p.add_argument("runs", nargs="*", help="paths, globs or selectors kind:key=value,...")
        p.add_argument("--session", nargs="*", help="add all runs of these sessions")

    p = sub.add_parser("replay", help="recorded runs through model levels (TW-F1)")
    common_runs(p)
    p.add_argument("--params", required=True)
    p.add_argument("--levels", default="M0,M1,M2,M3")
    p.add_argument("--solver", default="auto", choices=("auto", "rk4", "exact"))
    p.add_argument("--substeps", type=int)
    p.add_argument("--compare", default="corrected", choices=("corrected", "raw"))
    p.add_argument("--x0", default="pre", help="pre (measured pre-trigger mean), equilibrium, or a value in mm")
    p.add_argument("--config", help="parameter-set configuration (default: from the run tags)")
    p.add_argument("--sensor-mode", choices=("esp", "pc", "tof"))
    p.add_argument("--window", help="metrics window T0:T1 [s]")
    p.add_argument("--accel", action="store_true", help="virtual instruments: measured, true, accelerometer, filtered")
    p.add_argument("--fa", type=float, default=100.0, help="accelerometer natural frequency [Hz]")
    p.add_argument("--zeta-a", type=float, default=0.7)
    p.add_argument("--diff", default="savgol", choices=("savgol", "central"))
    p.add_argument("--filter", help='JSON, e.g. {"type": "lowpass1", "fc_hz": 20, "mode": "causal"}')
    p.add_argument("--include-unsettled", action="store_true")
    p.add_argument("--figures", action="store_true")
    p.add_argument("--out")
    p.set_defaults(func=cmd_replay)

    p = sub.add_parser("predict", help="test plan -> simulated run CSV (TW-F2, F3)")
    p.add_argument("action")
    p.add_argument("--params", required=True)
    p.add_argument("--level", default="M2")
    p.add_argument("--tag", action="append")
    p.add_argument("--config")
    p.add_argument("--sensor-mode", default="esp", choices=("esp", "pc", "tof"))
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--out")
    p.set_defaults(func=cmd_predict)

    p = sub.add_parser("identify", help="parameters from runs (TW-F5 to F9)")
    p.add_argument("method", choices=("free", "step", "frf", "mass", "oe"))
    common_runs(p)
    p.add_argument("--params")
    p.add_argument("--mass", type=float, help="total moving mass [kg] (default: parameter set + run tags)")
    p.add_argument("--threshold", type=float, default=0.2)
    p.add_argument("--cycles", type=int, help="free: log decrement over N cycles (default all)")
    p.add_argument("--no-step-tail", action="store_true", help="free: do not use the decay after steps")
    p.add_argument("--fit-delay", action="store_true")
    p.add_argument("--weighting", default="relative", choices=("relative", "none"))
    p.add_argument("--include-unsettled", action="store_true")
    p.add_argument("--masses", help="mass: added masses in g, one per run")
    p.add_argument("--names", default="m_hidden_kg,c_N_s_m,Fc_N", help="oe: parameters to fit")
    p.add_argument("--level", default="M2", help="oe: model level")
    p.add_argument("--save-params", help="write the identified values into this parameter set")
    p.add_argument("--figures", action="store_true")
    p.add_argument("--out")
    p.set_defaults(func=cmd_identify)

    p = sub.add_parser("frf", help="theoretical FRF, poles, pointwise, describing function (TW-F10 to F13)")
    p.add_argument("--params", required=True)
    p.add_argument("--config")
    p.add_argument("--f", help="F0:F1:STEP [Hz]")
    p.add_argument("--select", type=float, help="frequency for the pointwise readout [Hz]")
    p.add_argument("--friction-df", help="X=MM (constant input amplitude) or XTARGET=MM (constant response)")
    p.add_argument("--fc-from-phase", help="F,PHASE_DEG,X_MM: Fc from a measured phase lag")
    p.add_argument("--delay", type=float, default=0.0, help="sensor delay to remove from measured phases [s]")
    p.add_argument("--table", help="a sweep table: likely order and pointwise on measured points")
    p.add_argument("--g0", type=float, help="static gain for the pointwise method (default: the parameter set's)")
    p.add_argument("--figures", action="store_true")
    p.add_argument("--out")
    p.set_defaults(func=cmd_frf)

    p = sub.add_parser("crossval", help="identify on one run set, predict another (TW-F16)")
    p.add_argument("--fit", required=True, help="selector(s), e.g. free:*  (several: separate with ';')")
    p.add_argument("--predict", required=True)
    p.add_argument("--params", required=True)
    p.add_argument("--levels", default="M1,M2")
    p.add_argument("--session", nargs="*")
    p.add_argument("--mass", type=float)
    p.add_argument("--update-k", action="store_true", help="also re-identify k1, k2")
    p.add_argument("--out")
    p.set_defaults(func=cmd_crossval)

    p = sub.add_parser("table", help="validation table, CSV and Markdown (TW-F17)")
    common_runs(p)
    p.add_argument("--params")
    p.add_argument("--mass", type=float)
    p.add_argument("--out")
    p.set_defaults(func=cmd_table)

    p = sub.add_parser("bookend", help="drift between the start and end bookends of a session (TW-F18)")
    common_runs(p)
    p.add_argument("--params")
    p.add_argument("--mass", type=float)
    p.add_argument("--tol-fn", type=float, default=1.0)
    p.add_argument("--tol-zeta", type=float, default=20.0)
    p.add_argument("--tol-fc", type=float, default=20.0)
    p.set_defaults(func=cmd_bookend)

    p = sub.add_parser("figures", help="(re)make the report figures of a replay job (TW-F19)")
    p.add_argument("folder")
    p.add_argument("--style", default="report")
    p.set_defaults(func=cmd_figures)

    p = sub.add_parser("preflight", help="predict and check a plan before a real run (TW-A12)")
    p.add_argument("plan")
    p.add_argument("--params")
    p.add_argument("--config")
    p.set_defaults(func=cmd_preflight)

    p = sub.add_parser("damping", help="under/critically/over-damped demonstration (TW-F4)")
    p.add_argument("--params", required=True)
    p.add_argument("--factors", default="0.1,1,3")
    p.add_argument("--no-figures", action="store_true")
    p.add_argument("--out")
    p.set_defaults(func=cmd_damping)
    return ap


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    ap = build_parser()
    as_json = "--json" in (argv if argv is not None else sys.argv[1:])
    command = "?"
    try:
        a = ap.parse_args(argv)
        command = a.command or "?"
        if a.runs_dir:
            io.RUNS_DIR = Path(a.runs_dir)
        if not a.command:
            raise Usage("no command given (see --help)")
        res = a.func(a)
        code = res.pop("_exit", io.EXIT_OK) if isinstance(res, dict) else io.EXIT_OK
        env = io.envelope(command, res.get("summary"), res.get("outputs"), res.get("warnings"),
                          res.get("provenance"), res.get("job_id"))
        if code != io.EXIT_OK:
            env["ok"] = False
            env["error"] = {"code": "PREFLIGHT_REFUSED", "message": "preflight refused the plan",
                            "hint": "see summary.actions[].reasons"}
        if as_json:
            print(json.dumps(env, indent=1))
        else:
            _human(env)
        return code
    except Usage as exc:
        err = io.TwinError("USAGE", str(exc), "omtp_twin.py --help", io.EXIT_USAGE)
    except io.TwinError as exc:
        err = exc
    except (OSError, ValueError, KeyError) as exc:
        err = io.TwinError("INPUT_ERROR", f"{type(exc).__name__}: {exc}", "", io.EXIT_INPUT)
    except (ArithmeticError, FloatingPointError) as exc:
        err = io.TwinError("NUMERICAL_FAILURE", str(exc), "", io.EXIT_NUMERIC)
    if as_json:
        print(json.dumps(io.error_envelope(command, err), indent=1))
    else:
        _say(f"ERROR [{err.code}]: {err.message}" + (f"  ({err.hint})" if err.hint else ""))
    return err.exit_code


def _human(env: dict) -> None:
    """Readable output when --json is not given."""
    print(f"{env['command']}: ok" + (f"  (job {env['job_id']})" if env.get("job_id") else ""))
    s = env.get("summary") or {}
    abl = s.get("ablation") if isinstance(s, dict) else None
    if abl:
        print(f"  {'run':40s} {'level':12s} {'RMS mm':>8s} {'NRMSE %':>8s} {'R2':>7s} {'dB rms':>7s} {'deg rms':>8s}")
        for r in abl:
            def f(v, fmt):
                return format(v, fmt) if isinstance(v, (int, float)) else "-"
            print(f"  {r['run'][-40:]:40s} {r['level']:12s} {f(r['rms_residual_mm'], '8.3f')} "
                  f"{f(r['nrmse_pct'], '8.2f')} {f(r['r2'], '7.3f')} {f(r['gain_err_rms_dB'], '7.2f')} "
                  f"{f(r['phase_err_rms_deg'], '8.1f')}")
    else:
        print(json.dumps(s, indent=1)[:4000])
    for k, v in (env.get("outputs") or {}).items():
        if isinstance(v, str):
            print(f"  {k}: {v}")
    for w in env.get("warnings") or []:
        print(f"  ! {w}")


if __name__ == "__main__":
    sys.exit(main())
