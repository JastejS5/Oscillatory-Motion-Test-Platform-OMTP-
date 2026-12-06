"""Digital-twin verification (OMTP-TWIN-REQ §11, TW-T1 to TW-T12)."""

import json
import math
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

from omtp.buffer import Run
from omtp.config import FirmwareConfig
from omtp.export import load_run_csv, save_run_csv
from omtp.simulator import RigPhysics
from omtp.twin import frf as F
from omtp.twin.blocks import parse_level, parse_levels
from omtp.twin.params import ParamSet
from omtp.twin.plant import simulate
from omtp.twin.solvers import free_response_analytic

HOST = Path(__file__).resolve().parents[1]


def emu_params(**kw) -> ParamSet:
    phys = RigPhysics(**{"m": 0.5, "k1": 320.0, "k2": 300.0, "c": 0.3, "fc": 0.0, **kw})
    return ParamSet.from_emulator(phys, "test_emulator")


def emulator_runs(tmp_path, plan: str, phys: RigPhysics) -> list[Path]:
    from omtp.plan import parse_plan, run_action
    from omtp.rig import Rig

    rig = Rig("SIMULATOR", out_dir=tmp_path, log=None, sim_physics=phys)
    rig.connect()
    try:
        rig.enable(True)
        rig.zero_motor()
        rig.zero_sensor()
        for name, pos, kw, _ in parse_plan(plan):
            run_action(rig, name, pos, kw, lambda *_: None)
    finally:
        rig.close()
    return [Path(r.path) for r in rig.records if r.path]


# TW-T1 -----------------------------------------------------------------
def test_T1_rk4_exact_and_analytic_agree():
    pl = emu_params().plant()
    t = np.arange(0.0, 10.0, 1e-3)
    an = free_response_analytic(t, pl.m_total, pl.k, pl.c, 5.0, 0.0)
    for solver in ("rk4", "exact"):
        r = simulate(t, np.zeros_like(t), pl, parse_level("M1"), 5.0, 0.0, solver=solver)
        assert np.max(np.abs(r.x_mm - an)) / 5.0 < 1e-6, solver
    # the exact solver is the existing ExactStepper discretisation
    old = pl.model().simulate(t, np.sin(2 * np.pi * 3 * t), 0.0, 0.0)
    new = simulate(t, np.sin(2 * np.pi * 3 * t), pl, parse_level("M1"), 0.0, 0.0, solver="exact").x_mm
    assert np.max(np.abs(old - new)) < 1e-9


def test_T1_stick_slip_same_rule_in_both_solvers():
    ps = emu_params(fc=0.15)
    pl = ps.plant()
    t = np.arange(0.0, 4.0, 1e-3)
    u = np.where(t > 0.2, 20.0, 0.0)
    a = simulate(t, u, pl, parse_level("M2"), 0.0, 0.0, solver="rk4")
    b = simulate(t, u, pl, parse_level("M2"), 0.0, 0.0, solver="exact")
    assert a.stuck[-1] and b.stuck[-1]  # both come to rest held by friction
    assert abs(a.x_mm[-1] - b.x_mm[-1]) < 0.05
    assert abs(a.x_mm[-1] - pl.G0 * 20.0) <= 1e3 * pl.Fs / pl.k + 1e-6  # inside the dead band


# TW-T2 -----------------------------------------------------------------
def test_T2_simulated_sweep_matches_analytic_frf(tmp_path):
    from omtp.twin.predict import predict

    ps = emu_params(c=2.0)  # zeta ~ 0.057: settles quickly
    res = predict("sweep 3 8 5 1 lin=1 settle=10", ps, parse_level("M1"), out_dir=tmp_path)
    from omtp.export import load_table_csv

    _, rows = load_table_csv(res["outputs"]["tables"][0])
    th = F.theoretical(ps.plant(), [r["f_hz"] for r in rows])
    for r, g, ph in zip(rows, th["gain_dB"], th["phase_deg"]):
        assert r["ratio_db"] == pytest.approx(g, abs=0.1)
        assert (r["phase_raw_deg"] - ph + 180) % 360 - 180 == pytest.approx(0.0, abs=0.5)


# TW-T3 -----------------------------------------------------------------
def test_T3_replay_of_emulator_run_below_one_count(tmp_path):
    from omtp.twin.replay import replay

    phys = RigPhysics(m=0.5, k1=320.0, k2=300.0, c=1.0, fc=0.0, sensor_delay_s=0.0)
    runs = emulator_runs(tmp_path, "step 0 10 record=3; wait 6; sine 4 2 time=3", phys)  # at rest before the sine
    ps = ParamSet.from_emulator(phys, "emu")
    ps.params["sensor"]["delay_s"] = 0.0
    res = replay(runs, ps, parse_levels("M3"), out_dir=tmp_path / "twin", sensor_mode="esp")
    q = 25.4 / FirmwareConfig.defaults().mouse_cpi
    for row in res["summary"]["ablation"]:
        assert row["rms_residual_mm"] < q, row


# TW-T4 -----------------------------------------------------------------
def test_T4_identification_recovers_emulator_parameters(tmp_path):
    from omtp.twin.identify import identify_free, identify_mass

    m_cart, m_hidden, k1, k2, c, fc = 0.50, 0.040, 320.0, 300.0, 0.6, 0.03
    runs, masses = [], []
    for added in (0.0, 0.1, 0.2):
        phys = RigPhysics(m=m_cart + added + m_hidden, k1=k1, k2=k2, c=c, fc=fc, sensor_delay_s=0.0)
        runs += emulator_runs(tmp_path / f"m{added}", "free threshold=0.1 displace=1", phys)
        masses.append(added * 1e3)
    # free decay at the nominal mass: fn, zeta (viscous), Fc
    m0 = m_cart + m_hidden
    r = identify_free(runs[:1], mass_kg=m0, threshold_mm=0.1)["summary"]
    wn = math.sqrt((k1 + k2) / m0)
    assert r["fn_Hz"] == pytest.approx(wn / (2 * math.pi), rel=0.005)
    assert r["zeta_viscous"] == pytest.approx(c / (2 * math.sqrt((k1 + k2) * m0)), rel=0.05)
    assert r["Fc_N"] == pytest.approx(fc, rel=0.10)
    # mass scaling: k and m_hidden
    ps = ParamSet.template("t4")
    ps.set("m_cart_kg", m_cart, "scale")
    ms = identify_mass(runs, ps, masses)["summary"]
    assert ms["status"] == "ok"
    assert ms["m_hidden_kg"] == pytest.approx(m_hidden, rel=0.10)
    assert ms["k_N_m"] == pytest.approx(k1 + k2, rel=0.01)


# TW-T5 -----------------------------------------------------------------
def test_T5_describing_function_matches_time_domain_coulomb():
    from omtp.analysis import analyze_sine

    pl = emu_params(c=0.2, fc=0.12).plant()
    for f in (3.0, 4.5, 7.0, 9.0):
        xin = 2.0
        t = np.arange(0.0, 25.0, 1e-3)
        sim = simulate(t, xin * np.sin(2 * np.pi * f * t), pl, parse_level("M2"), 0.0, 0.0)
        m = t > 18.0
        r = analyze_sine(t[m], xin * np.sin(2 * np.pi * f * t[m]), sim.x_mm[m], f)
        if sim.stuck[m].mean() > 0.05:
            continue  # the describing function does not apply where the cart sticks
        df = F.df_response(pl, f, xin)
        assert 20 * math.log10(r.ratio) == pytest.approx(20 * math.log10(df["ratio"]), abs=1.0)
        assert (r.phase_raw_deg - df["phase_deg"] + 180) % 360 - 180 == pytest.approx(0.0, abs=5.0)


def test_T5_df_reproduces_low_frequency_lag_and_inverts_to_fc():
    pl = emu_params(c=0.2, fc=0.12).plant()
    lin = F.df_response(pl, 4.0, 1.1, friction=False)
    df = F.df_response(pl, 4.0, 1.1)
    assert abs(lin["phase_deg"]) < 2.0 and df["phase_deg"] < -25.0  # friction makes the off-resonance lag
    inv = F.fc_from_phase(pl, 4.0, df["phase_deg"], df["X_mm"])
    assert inv["Fc_N"] == pytest.approx(0.12, rel=1e-6)


# TW-T6 -----------------------------------------------------------------
def test_T6_twin_imports_without_qt_or_serial():
    code = (
        "import sys, importlib.abc\n"
        "class Block(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, name, path, target=None):\n"
        "        if name.split('.')[0] in ('PySide6', 'pyqtgraph', 'serial', 'matplotlib'):\n"
        "            raise ImportError('blocked ' + name)\n"
        "sys.meta_path.insert(0, Block())\n"
        f"sys.path.insert(0, {str(HOST)!r})\n"
        "import omtp.twin, omtp.twin.params, omtp.twin.blocks, omtp.twin.solvers, omtp.twin.plant\n"
        "import omtp.twin.sensors, omtp.twin.replay, omtp.twin.predict, omtp.twin.identify, omtp.twin.frf\n"
        "import omtp.twin.compare, omtp.twin.preflight, omtp.twin.io, omtp.twin.validate, omtp.twin.demo\n"
        "import omtp.twin.figures\n"
        "print('ok')\n"
    )
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=120)
    assert out.stdout.strip() == "ok", out.stderr


# TW-T7 -----------------------------------------------------------------
ENVELOPE_KEYS = {"ok", "schema", "command", "version", "job_id", "outputs", "summary", "warnings", "provenance"}


def _twin(argv, capsys):
    from omtp_twin import main

    code = main(["--json", *argv])
    return code, json.loads(capsys.readouterr().out)


def test_T7_cli_json_envelopes_and_exit_codes(tmp_path, capsys, monkeypatch):
    from omtp.twin import params as P

    monkeypatch.setattr(P, "PARAMS_DIR", tmp_path / "params")
    code, env = _twin(["params", "new", "t7", "--from-emulator"], capsys)
    assert code == 0 and set(env) == ENVELOPE_KEYS and env["schema"] == "omtp.twin/1"
    code, env = _twin(["params", "set", "t7", "Fc_N=0.05", "--source", "manual"], capsys)
    assert code == 0 and env["summary"]["params"]["Fc_N"]["source"] == "manual"
    code, env = _twin(["frf", "--params", "t7", "--f", "1:5:1", "--select", "2.5"], capsys)
    assert code == 0 and env["summary"]["selected"]["pointwise"]["status"] == "ok"
    code, env = _twin(["predict", "free x0=3 duration=3", "--params", "t7", "--out", str(tmp_path)], capsys)
    assert code == 0 and env["job_id"] and Path(env["outputs"]["runs"][0]).exists()
    run = env["outputs"]["runs"][0]
    assert load_run_csv(run).tags["source"] == "twin"
    code, env = _twin(["replay", run, "--params", "t7", "--levels", "M1,M2", "--out", str(tmp_path)], capsys)
    assert code == 0 and len(env["summary"]["ablation"]) == 2
    # errors: usage 1, input 2, preflight refused 4
    code, env = _twin(["replay"], capsys)
    assert code == 1 and env["ok"] is False and env["error"]["code"] == "USAGE"
    code, env = _twin(["replay", str(tmp_path / "missing.csv"), "--params", "t7"], capsys)
    assert code == 2 and env["error"]["code"] == "INPUT_NOT_FOUND"
    code, env = _twin(["params", "set", "t7", "cart_travel_limit_mm=30", "--source", "bench"], capsys)
    code, env = _twin(["preflight", "step 0 60 speed=1000 accel=30000", "--params", "t7"], capsys)
    assert code == 4 and env["summary"]["verdict"] == "refuse"
    # every command is documented
    doc = (HOST.parent / "docs" / "TWIN.md").read_text(encoding="utf-8")
    for cmd in ("params", "runs", "replay", "predict", "identify", "frf", "crossval", "table", "bookend",
                "figures", "preflight", "damping"):
        assert f"### {cmd}" in doc, cmd


# TW-T8 -----------------------------------------------------------------
def _strip(path: Path) -> list[str]:
    return [ln for ln in path.read_text(encoding="utf-8").splitlines()
            if not any(k in ln for k in ("created", "job_id", "twin.job_id", "folder", "_twin_predict_"))]


def test_T8_deterministic(tmp_path):
    from omtp.twin.predict import predict
    from omtp.twin.replay import replay

    ps = emu_params(fc=0.1)
    a = predict("step 0 10 record=2", ps, parse_level("M3"), out_dir=tmp_path / "a")
    b = predict("step 0 10 record=2", ps, parse_level("M3"), out_dir=tmp_path / "b")
    ra, rb = Path(a["outputs"]["runs"][0]), Path(b["outputs"]["runs"][0])
    assert _strip(ra) == _strip(rb)
    ma = replay([ra], ps, parse_levels("M1,M2,M3"), out_dir=tmp_path / "ra")["summary"]
    mb = replay([ra], ps, parse_levels("M1,M2,M3"), out_dir=tmp_path / "rb")["summary"]
    assert ma == mb


# TW-T9 -----------------------------------------------------------------
def test_T9_preflight_refuses_over_travel_and_passes_otherwise():
    from omtp.twin.preflight import preflight

    ps = emu_params(c=1.0, fc=0.1)
    ps.set("cart_travel_limit_mm", 40.0, "bench")  # the cart's own travel (bench measurement)
    ok = preflight("step 0 20 speed=800 accel=10000; sine 3 2", ps)
    assert ok["verdict"] == "pass", ok
    bad = preflight("step 0 20 speed=800 accel=10000; step 0 60 speed=1000 accel=30000", ps)
    assert bad["verdict"] == "refuse"
    assert bad["actions"][0]["verdict"] == "pass"
    assert any("travel limit" in r["text"] for r in bad["actions"][1]["reasons"])


# TW-T10 ----------------------------------------------------------------
def test_T10_first_order_lowpass():
    from omtp import filters

    fs, fc = 1000.0, 5.0
    h = filters.frequency_response("lowpass1", fs, fc, fc, discretization="tustin")[0]
    assert 20 * math.log10(abs(h)) == pytest.approx(-3.0103, abs=0.001)
    assert math.degrees(np.angle(h)) == pytest.approx(-45.0, abs=0.01)
    h = filters.frequency_response("lowpass1", fs, 1.0, 1.0)[0]  # RC form, fc << fs
    assert 20 * math.log10(abs(h)) == pytest.approx(-3.01, abs=0.02)
    assert math.degrees(np.angle(h)) == pytest.approx(-45.0, abs=0.2)
    # zero-phase mode in the time domain: no lag
    from omtp.analysis import fit_sinusoid

    t = np.arange(0, 20, 1 / fs)
    x = np.sin(2 * np.pi * fc * t)
    y, meta = filters.apply(x, fs, {"type": "lowpass1", "fc_hz": fc, "mode": "zero_phase"})
    m = (t > 5) & (t < 15)
    assert fit_sinusoid(t[m], y[m], fc).phase_deg - fit_sinusoid(t[m], x[m], fc).phase_deg == pytest.approx(0, abs=0.01)
    assert meta["filter.type"] == "lowpass1" and meta["filter.mode"] == "zero_phase"
    y, _ = filters.apply(x, fs, {"type": "lowpass1", "fc_hz": fc, "mode": "causal", "discretization": "tustin"})
    assert fit_sinusoid(t[m], y[m], fc).phase_deg - fit_sinusoid(t[m], x[m], fc).phase_deg == pytest.approx(-45, abs=0.05)


# TW-T11 ----------------------------------------------------------------
def test_T11_pointwise_on_the_ideal_model():
    pl = emu_params(c=1.5).plant()
    ok = bad = 0
    for r in np.linspace(0.1, 3.0, 40):
        f = r * pl.wn / (2 * math.pi)
        th = F.theoretical(pl, [f])
        p = F.pointwise(f, float(th["ratio"][0]), float(th["phase_deg"][0]), pl.G0)
        M = th["ratio"][0] / pl.G0
        a = math.cos(math.radians(th["phase_deg"][0])) / M
        if 1 - a > 0:
            assert p["status"] == "ok"
            assert p["wn_rad_s"] == pytest.approx(pl.wn, rel=1e-9)
            assert p["zeta"] == pytest.approx(pl.zeta, rel=1e-9)
            ok += 1
        else:
            assert p["status"] == "not_identifiable"
            bad += 1
    assert ok > 10 and p["validity"].startswith("valid only")


# TW-T12 ----------------------------------------------------------------
def test_T12_replay_60_s_through_M3_under_10_s(tmp_path):
    from omtp.twin.replay import replay

    ps = emu_params(fc=0.1)
    t = np.arange(0.0, 60.0, 1e-3)
    xcmd = 1.5 * np.sin(2 * np.pi * 5.0 * t)
    x = simulate(t, xcmd, ps.plant(), parse_level("M2"), 0.0, 0.0).x_mm
    n = len(t)
    run = Run(seq=np.arange(n), t=t, xcmd=xcmd, x=x, en=np.ones(n, np.int8), state=np.ones(n, np.int8),
              flags=np.zeros(n, np.int64))
    path = save_run_csv(tmp_path / "omtp_sine_60s.csv", run, "sine", FirmwareConfig.defaults(), {"f_hz": 5.0})
    t0 = time.perf_counter()
    res = replay([path], ps, parse_levels("M3"), out_dir=tmp_path)
    assert time.perf_counter() - t0 < 10.0
    assert res["summary"]["ablation"][0]["rms_residual_mm"] < 0.1
