"""Twin tab (OMTP-TWIN-REQ §9) offscreen: parameters, replay, Bode readout, sensors, animation, export."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")


def test_twin_tab(tmp_path, monkeypatch):
    from PySide6 import QtCore, QtWidgets

    from omtp.simulator import RigPhysics
    from omtp.twin import params as P
    from omtp.twin.blocks import parse_level
    from omtp.twin.params import ParamSet
    from omtp.twin.predict import predict
    from omtp.ui import twin_panel

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    QtCore.QSettings.setPath(QtCore.QSettings.Format.IniFormat, QtCore.QSettings.Scope.UserScope, str(tmp_path))
    monkeypatch.setattr(P, "PARAMS_DIR", tmp_path / "params")
    monkeypatch.setattr(twin_panel, "DATA_RUNS", tmp_path)
    monkeypatch.setattr(twin_panel, "EXPORT_DIR", tmp_path / "exports")

    class Ctx:
        _settings = QtCore.QSettings(QtCore.QSettings.Format.IniFormat, QtCore.QSettings.Scope.UserScope, "OMTP", "t")

        def log(self, *a):
            pass

    ps = ParamSet.from_emulator(RigPhysics(m=0.5, k1=320, k2=300, c=0.6, fc=0.08), "ui_test")
    ps.save()
    res = predict("sweep 4 7 4 1 lin=1 settle=8", ps, parse_level("M2"), out_dir=tmp_path)
    run = res["outputs"]["runs"][0]

    panel = twin_panel.TwinPanel(Ctx())
    panel.refresh_sets()
    assert panel.ps is not None and panel.ps.name == "ui_test"
    assert "fn" in panel.derived.text()
    panel.load_run(run)
    app.processEvents()
    assert panel.sim is not None and len(panel.points) == 4
    assert "RMS" in panel.t_readout.text()
    # friction switch and slider change the real motion
    x_with = panel.sim["x"].copy()
    panel.block_boxes["friction"].setChecked(False)
    assert abs(panel.sim["x"] - x_with).max() > 0.05
    panel.block_boxes["friction"].setChecked(True)
    panel.fc_slider.setValue(200)
    assert "0.200" in panel.fc_label.text()
    # TW-U4: pointwise readout
    out = panel.select_frequency(5.0)
    assert out["model"]["status"] == "ok" and "measured" in out
    assert "valid only" in panel.f_readout.text()
    # TW-U5 / U6 / U7
    panel.block_boxes["accel"].setChecked(True)
    assert "accelerometer" in panel.s_readout.text()
    panel.ftype.setCurrentText("lowpass1")
    assert len(panel._sensor_series()) == 4
    panel._anim_toggle()
    for _ in range(3):
        panel._anim_tick()
    assert panel._anim_i > 0
    panel._anim_toggle()
    # TW-U8: every view exports
    for f in (panel._export_time_fig, panel._export_time_data, panel._export_freq_fig, panel._export_freq_data,
              panel._export_splane_fig, panel._export_sensor_fig, panel._export_sensor_data):
        f()
    exported = list((tmp_path / "exports").rglob("*.*"))
    assert len([p for p in exported if p.suffix == ".png"]) >= 4 and any(p.suffix == ".csv" for p in exported)
    panel.shutdown()
