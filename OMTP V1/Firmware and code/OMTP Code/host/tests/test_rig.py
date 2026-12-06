"""Scripted driver (omtp/rig.py, omtp_cli.py) against the fast simulator."""

import json

import pytest

from omtp.export import load_run_csv
from omtp.rig import Rig, RigError


@pytest.fixture
def rig(tmp_path):
    r = Rig("SIMULATOR", out_dir=tmp_path, log=None)
    r.connect()
    yield r
    r.close()


def test_motion_refused_until_homed(rig):
    with pytest.raises(RigError, match="driver is disabled"):
        rig.step(0, 10)
    assert rig.sim.m_steps == 0  # nothing moved


def test_home_recovers_the_true_zero_from_a_wrong_one(rig):
    """Zero set 15 mm off centre; homing (driver off -> end stop -> -HOME_OFFSET_MM) restores it."""
    sim = rig.sim
    rig.enable()
    rig.zero_motor()
    rig.goto(15.0)
    rig.zero_motor()  # wrong zero: the physical wall is at +15 mm
    assert sim.m_steps == round(15.0 * rig.config.steps_per_mm)
    info = rig.home(relax_s=4.0)
    st = rig.status()
    assert st["enabled"] and st["motor_zero_set"] and st["x_cmd_mm"] == 0.0
    assert sim.m_steps == 0 and sim.step_offset == 0  # the physical centre
    assert info["offset_mm"] == pytest.approx(rig.config.home_offset_mm)
    assert info["moves"] == 2  # 80 mm in moves inside the 70 mm travel limit
    g = sim.phys.k1 / (sim.phys.k1 + sim.phys.k2)
    assert info["cart_on_return_mm"] == pytest.approx(-g * rig.config.home_offset_mm, abs=1.5)
    assert abs(st["x_mm"]) < 0.05  # sensor zeroed at rest


def test_step_records_and_saves(rig):
    rig.home(relax_s=3.0)
    rec = rig.step(0.0, 10.0, speed_mm_s=800.0, accel_mm_s2=10000.0, record_s=4.0, damping="friction")
    assert rec.error is None and rec.result is not None
    g = rig.sim.phys.k1 / (rig.sim.phys.k1 + rig.sim.phys.k2)
    assert rec.result.G == pytest.approx(g, rel=0.02)
    assert rec.params["speed_mm_s"] == pytest.approx(800.0)
    loaded = load_run_csv(rec.path)
    assert loaded.kind == "step" and len(loaded.run) == len(rec.run)


def test_cli_plan_json(tmp_path, capsys):
    from omtp_cli import main

    code = main(["--port", "SIMULATOR", "--out", str(tmp_path), "--json",
                 "home relax=3; step 0 5 record=3 repeat=2 back=1; sweep 1 2 2 2 settle=6; status"])
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    rep = lines[-1]  # JSON Lines: one record per action, then the report (TW-A8)
    assert code == 0 and rep["type"] == "report" and rep["error"] is None
    assert [r["type"] for r in lines[:-1]] == ["action"] * 4
    acts = {a["action"].split()[0]: a for a in rep["actions"]}
    assert len(acts["step"]["records"]) == 2
    assert all(r["path"] for r in acts["step"]["records"])
    assert len(acts["sweep"]["records"][0]["table"]) == 2 and acts["sweep"]["records"][0]["table_path"]
    assert acts["status"]["status"]["x_cmd_mm"] == 0.0  # back at A


def test_cli_refuses_and_reports(tmp_path, capsys):
    from omtp_cli import main

    code = main(["--port", "SIMULATOR", "--out", str(tmp_path), "--json", "goto 5"])
    rep = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert code == 5 and "driver is disabled" in rep["error"]  # 5: rig refused (TW-A3)
    assert not list(tmp_path.iterdir())
