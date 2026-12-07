"""Drive the OMTP rig (or the simulator) from the command line: a plan of actions
over one connection. Uses the same code as the UI (omtp/rig.py, omtp/plan.py).

    py -3.14 omtp_cli.py [options] "ACTION args key=value; ACTION ...; ..."
    py -3.14 omtp_cli.py [options] --plan session.json

Examples
    py -3.14 omtp_cli.py status
    py -3.14 omtp_cli.py --params rig_id1 "home; step 0 20 speed=1000 accel=15000 repeat=2 back=1"
    py -3.14 omtp_cli.py --params rig_id1 --plan S1.json --dry-run      (simulator, identified physics)
    py -3.14 omtp_cli.py --params rig_id1 --plan S1.json --json         (real rig, JSON Lines progress)

Only one program can use the port: press Disconnect in the OMTP program first.
Motion is refused (nothing moves) unless the driver is enabled and the motor
zero is set - 'home' does both. Before any real run the plan is preflighted
(OMTP-TWIN-REQ §8.4): predicted cart excursion, wall speed/accel, torque margin,
duration; a refused preflight stops with exit code 4 before anything is sent.
Exit codes: 0 ok, 1 usage, 2 input/file, 4 preflight refused, 5 rig or port refused.
Runs are saved to data/runs/ with the tags (File > Open run CSV re-analyses them).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omtp.plan import _clean, parse_plan, run_action  # noqa: E402

EXIT_OK, EXIT_USAGE, EXIT_INPUT, EXIT_PREFLIGHT, EXIT_RIG = 0, 1, 2, 4, 5

ACTIONS_HELP = """actions (separate with ';'; key=value options are optional):
  status                                  connection, driver, zero, positions, flags, limits
  home [relax=6] [offset=HOME_OFFSET_MM] [zero_sensor=1]
                                          driver off -> spring to the end stop -> -offset -> zero
  tag key=value ...                       tags for all following runs (key= removes; 'tag clear')
  enable | disable                        driver on / off (off loses the motor zero)
  zero_motor | zero_sensor | clear_faults | stop
  goto X [speed=MM_S]                     positioning move
  wait SECONDS                            let things settle
  step A B [speed=] [accel=] [record=7] [damping=decrement|friction|po] [peaks=N]
           [repeat=1] [back=0] [settle=3]
                                          step A->B; repeat=N goes back to A between runs; back=1 also at the end
  sine F AMP [time=S] [settle=15]         sine at F Hz, AMP mm (no time: stops at steady state)
  sweep F0 F1 N AMP [lin=0] [cart_limit=MM] [settle=10]
                                          stepped-sine Bode sweep (table with each point's segment)
  ramp AMP F0 F1 RATE                     continuous frequency ramp (chirp)
  free [threshold=0.2] [displace=1] [timeout=60]
                                          free response (rig: displace by hand; simulator: automatic)
  sim_set M K1 K2 C [FC]                  simulator physics
  sim_load PARAMS [config=NAME]           simulator physics from a twin parameter set

session file (--plan):
  {"session": "S1", "tags": {"config": "nominal_nodamper", "added_mass_g": 0, "damper": "off"},
   "actions": [{"do": "home"},
               {"do": "step 0 20 speed=1000 accel=15000 record=7", "tags": {"role": "bookend_start"}}, ...]}"""


class Usage(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Usage(message)


def load_session(path: str) -> tuple[list, dict]:
    """--plan file -> ([(name, pos, kw, text, action_tags)], base_tags)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FileNotFoundError(f"cannot read the session file {path}: {exc}") from exc
    base = dict(data.get("tags", {}))
    if data.get("session"):
        base["session"] = data["session"]
    items = []
    for act in data.get("actions", []):
        extra = dict(act.get("tags", {}))
        for name, pos, kw, text in parse_plan(act["do"]):
            items.append((name, pos, kw, text, extra))
    return items, base


def plan_text(items) -> str:
    return "; ".join(text for *_, text, _x in items)


def main(argv: list[str] | None = None) -> int:
    ap = Parser(prog="omtp_cli.py", description=__doc__.split("\n\n")[0], epilog=ACTIONS_HELP,
                formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan", nargs="*", help="actions separated by ';' (quote the whole plan)")
    ap.add_argument("--plan", dest="plan_file", help="a session file (JSON) instead of a plan string")
    ap.add_argument("--port", default="auto", help="COMx, 'auto' (USB-serial adapter) or SIMULATOR")
    ap.add_argument("--sensor", default="auto", choices=("auto", "esp", "pc", "tof"))
    ap.add_argument("--params", default=None, help="twin parameter set for preflight / dry runs (host/params/NAME.json)")
    ap.add_argument("--tag", action="append", default=[], help="key=value tag for every run (repeatable)")
    ap.add_argument("--dry-run", action="store_true", help="run the plan on SIMULATOR with the parameter set's physics")
    ap.add_argument("--mass", type=float, default=None, help="moving mass [kg] (default: the UI's value)")
    ap.add_argument("--out", default=None, help="folder for run CSVs (default data/runs; dry runs: not saved)")
    ap.add_argument("--no-save", action="store_true", help="do not write CSV files")
    ap.add_argument("--json", action="store_true",
                    help="JSON Lines on stdout: one record per action, then a report (messages go to stderr)")
    ap.add_argument("--realtime-sim", action="store_true", help="simulator in real time (default: as fast as possible)")
    ap.add_argument("--sim-physics", default=None, help="simulator physics, e.g. m=0.5,k1=263,k2=349,c=0.15,fc=0.17")

    try:  # UTF-8 output also through pipes on Windows
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    as_json = "--json" in (argv if argv is not None else sys.argv[1:])
    stream = sys.stderr if as_json else sys.stdout

    def say(text: str) -> None:
        print(text, file=stream, flush=True)

    def emit(record: dict) -> None:
        if as_json:
            print(json.dumps(_clean(record)), flush=True)

    report: dict = {"type": "report", "port": None, "actions": [], "error": None}
    try:
        args = ap.parse_args(argv)
        tags = {}
        for t in args.tag:
            if "=" not in t:
                raise Usage(f"--tag expects key=value, got {t!r}")
            k, v = t.split("=", 1)
            tags[k] = v
        if args.plan_file:
            items, base = load_session(args.plan_file)
            tags = {**base, **tags}
        else:
            items = [(n, p, k, t, {}) for n, p, k, t in parse_plan(" ".join(args.plan) or "status")]
    except Usage as exc:
        report["error"] = f"usage: {exc}"
        say(f"ERROR: {exc} (see --help)")
        emit(report)
        return EXIT_USAGE
    except FileNotFoundError as exc:
        report["error"] = str(exc)
        say(f"ERROR: {exc}")
        emit(report)
        return EXIT_INPUT

    port = "SIMULATOR" if args.dry_run else args.port
    real = port.upper() not in ("SIM", "SIMULATOR")
    params = None
    if args.params:
        from omtp.twin.params import ParamError, ParamSet

        try:
            params = ParamSet.load(args.params)
        except ParamError as exc:
            report["error"] = str(exc)
            say(f"ERROR: {exc}")
            emit(report)
            return EXIT_INPUT

    # preflight: mandatory before a real run, reported in a dry run (OMTP-TWIN-REQ §8.3/8.4)
    pf = None
    if real or args.dry_run:
        from omtp.twin.preflight import preflight

        cfg_name = tags.get("config") if params is not None and tags.get("config") in params.data.get("configs", {}) else None
        pf = preflight(plan_text(items), params, config=cfg_name if cfg_name else (params.config_from_tags(tags) if params else None))
        report["preflight"] = pf
        emit({"type": "preflight", **pf})
        say(f"preflight: {pf['verdict'].upper()} (about {pf['duration_s_total'] / 60:.1f} min"
            + (f", parameter set {params.name}" if params else ", no parameter set: firmware limits only") + ")")
        for a in pf["actions"]:
            for r in a["reasons"]:
                say(f"  [{r['level']}] {a['action']}: {r['text']}")
        if pf["verdict"] == "refuse" and real:
            report["error"] = "preflight refused the plan: nothing was sent"
            say("ERROR: preflight refused the plan - nothing was sent to the rig")
            emit(report)
            return EXIT_PREFLIGHT

    from omtp.rig import Rig, RigError

    physics = None
    if args.sim_physics:
        from omtp.simulator import RigPhysics

        physics = RigPhysics(**{k.strip(): float(v) for k, v in (p.split("=") for p in args.sim_physics.split(","))})
    elif args.dry_run and params is not None:
        physics = params.to_physics(params.config_from_tags(tags))
    save = not args.no_save and not (args.dry_run and not args.out)
    code = EXIT_OK
    rig = Rig(port, sensor=args.sensor, out_dir=args.out, mass_kg=args.mass, save=save, log=say,
              realtime_sim=args.realtime_sim, sim_physics=physics, tags=tags)
    try:
        rig.connect()
        report["port"] = rig.port
        if args.dry_run:
            say("dry run on the simulator" + (f" with the physics of {params.name}" if params else ""))
            if pf is not None:
                rig.enable(True)
                rig.zero_motor()  # the simulated wall starts centred
        for i, (name, pos, kw, text, extra) in enumerate(items):
            say(f"== {text}")
            entry = {"type": "action", "index": i, "action": text, "ok": True}
            saved_tags = dict(rig.tags)
            rig.tags.update(extra)
            n0 = len(rig.records)
            t0 = rig.now()
            try:
                entry.update(run_action(rig, name, pos, kw, say))
            except (RigError, ValueError) as exc:
                entry["ok"] = False
                entry["error"] = str(exc)
                report["actions"].append(entry)
                emit(entry)
                raise
            finally:
                if name != "tag":
                    rig.tags = saved_tags
            entry["duration_s"] = rig.now() - t0
            if args.dry_run:
                entry["predicted"] = [_amplitudes(r) for r in rig.records[n0:]]
            report["actions"].append(entry)
            emit(entry)
    except Usage as exc:
        report["error"] = str(exc)
        code = EXIT_USAGE
    except ValueError as exc:
        report["error"] = str(exc)
        say(f"ERROR: {exc} - plan stopped")
        code = EXIT_USAGE
    except RigError as exc:
        report["error"] = str(exc)
        say(f"ERROR: {exc} - plan stopped")
        code = EXIT_RIG
    except KeyboardInterrupt:
        report["error"] = "interrupted"
        say("interrupted: stopping the wall")
        code = 130
    finally:
        try:
            rig.close()
        except Exception:
            pass
    if args.dry_run:
        report["dry_run"] = {"simulated_duration_s": sum(a.get("duration_s", 0) for a in report["actions"])}
        say(f"dry run: {report['dry_run']['simulated_duration_s'] / 60:.1f} min simulated")
    emit(report)
    return code


def _amplitudes(rec) -> dict:
    """What a dry run predicts for one recorded test (peak cart / wall motion)."""
    import numpy as np

    out = {"kind": rec.kind}
    run = rec.run
    if run is not None and len(run):
        x0 = float(np.mean(run.x[: min(200, len(run))]))
        out.update({"cart_peak_mm": float(np.max(np.abs(run.x))), "cart_peak_from_start_mm": float(np.max(np.abs(run.x - x0))),
                    "wall_range_mm": [float(run.xcmd.min()), float(run.xcmd.max())], "duration_s": float(run.t[-1] - run.t[0])})
    for k in ("peak X/Xin", "f at peak [Hz]", "X [mm]", "X/Xin"):
        if k in rec.summary:
            out[k] = rec.summary[k]
    return out


if __name__ == "__main__":
    sys.exit(main())
