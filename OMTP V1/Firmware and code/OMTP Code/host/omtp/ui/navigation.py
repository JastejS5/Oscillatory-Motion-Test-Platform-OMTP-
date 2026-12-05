"""Graph navigation modelled on mouse_y_sensor.py, for pyqtgraph plots.

    Wheel ............. zoom time (around the cursor)
    Ctrl + wheel ...... zoom vertical
    Shift + wheel ..... scroll time
    Alt + wheel ....... scroll vertical
    Drag .............. pan (Shift + drag: time only)
    Wheel or drag on the axis numbers: scale that axis (drag up/right = zoom in)
    Arrows ............ pan        + / - ........ zoom time
    PgUp / PgDn ....... zoom vertical
    Double-click or R . reset the view
    Right-click ....... pyqtgraph menu (export image/CSV, view all, ...)
"""

from __future__ import annotations

import math

import pyqtgraph as pg
import pyqtgraph.functions as fn
from pyqtgraph import Point
from PySide6 import QtCore, QtWidgets

from .widgets import FlowLayout

HELP_TEXT = (
    "Wheel: zoom time   Ctrl+wheel: zoom vertical   Shift+wheel: scroll time   Alt+wheel: scroll vertical   "
    "Drag: pan (Shift+drag: time only)   Wheel or drag on the axis numbers: scale that axis   "
    "Arrows: pan   +/-: zoom time   PgUp/PgDn: zoom vertical   Double-click or R: reset"
)

Mod = QtCore.Qt.KeyboardModifier
Key = QtCore.Qt.Key


class NavViewBox(pg.ViewBox):
    """ViewBox with the mouse_y_sensor.py bindings.

    sigUserView(viewbox, x_changed, y_changed) fires on every user zoom/pan;
    sigReset(viewbox) on double-click / R / Home. The owner decides what a
    reset means (follow live data, auto-range, ...).
    """

    sigUserView = QtCore.Signal(object, bool, bool)
    sigReset = QtCore.Signal(object)
    ZOOM = 1.25

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setMouseEnabled(x=True, y=True)
        self.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsFocusable, True)
        self._drag_center = None

    # -- helpers --------------------------------------------------------
    def _pan(self, fx: float = 0.0, fy: float = 0.0) -> None:
        vr = self.viewRect()
        self.translateBy(x=fx * vr.width() if fx else None, y=fy * vr.height() if fy else None)
        self.sigUserView.emit(self, bool(fx), bool(fy))

    def zoom_x(self, factor: float, center=None) -> None:
        self.scaleBy(x=factor, center=center)
        self.sigUserView.emit(self, True, False)

    def zoom_y(self, factor: float, center=None) -> None:
        self.scaleBy(y=factor, center=center)
        self.sigUserView.emit(self, False, True)

    # -- mouse ----------------------------------------------------------
    def wheelEvent(self, ev, axis=None):
        delta = ev.delta()
        if delta == 0:
            ev.ignore()
            return
        up = delta > 0
        z = 1 / self.ZOOM if up else self.ZOOM
        center = self.mapSceneToView(ev.scenePos())
        mods = ev.modifiers()
        if axis == 0:  # wheel over the time-axis numbers
            self.zoom_x(z, center)
        elif axis == 1:  # wheel over the vertical-axis numbers
            self.zoom_y(z, center)
        elif mods & Mod.ShiftModifier:
            self._pan(fx=-0.15 if up else 0.15)
        elif mods & Mod.AltModifier:
            self._pan(fy=0.15 if up else -0.15)
        elif mods & Mod.ControlModifier:
            self.zoom_y(z, center)
        else:
            self.zoom_x(z, center)
        ev.accept()

    def mouseDragEvent(self, ev, axis=None):
        if ev.button() != QtCore.Qt.MouseButton.LeftButton:
            return super().mouseDragEvent(ev, axis=axis)
        ev.accept()
        if ev.isStart():
            self._drag_center = self.mapSceneToView(ev.buttonDownScenePos())
            self.setFocus()
        dif = ev.pos() - ev.lastPos()
        if axis == 1:  # drag on the vertical numbers: up = zoom in
            f = math.exp(dif.y() / 120.0)
            self.scaleBy(y=f, center=self._drag_center)
            self.sigUserView.emit(self, False, True)
        elif axis == 0:  # drag on the time numbers: right = zoom in
            f = math.exp(-dif.x() / 120.0)
            self.scaleBy(x=f, center=self._drag_center)
            self.sigUserView.emit(self, True, False)
        else:  # pan (Shift: time only)
            time_only = bool(ev.modifiers() & Mod.ShiftModifier)
            d = dif * -1
            tr = fn.invertQTransform(self.childGroup.transform())
            d = tr.map(d) - tr.map(Point(0, 0))
            self.translateBy(x=d.x(), y=None if time_only else d.y())
            self.sigUserView.emit(self, True, not time_only)

    def mouseClickEvent(self, ev):
        if ev.button() == QtCore.Qt.MouseButton.LeftButton:
            self.setFocus()
            if ev.double():
                ev.accept()
                self.sigReset.emit(self)
                return
        super().mouseClickEvent(ev)

    # -- keyboard -------------------------------------------------------
    def keyPressEvent(self, ev):
        k = ev.key()
        if k == Key.Key_Left:
            self._pan(fx=-0.2)
        elif k == Key.Key_Right:
            self._pan(fx=0.2)
        elif k == Key.Key_Up:
            self._pan(fy=0.2)
        elif k == Key.Key_Down:
            self._pan(fy=-0.2)
        elif k in (Key.Key_Plus, Key.Key_Equal):
            self.zoom_x(1 / 1.5)
        elif k in (Key.Key_Minus, Key.Key_Underscore):
            self.zoom_x(1.5)
        elif k == Key.Key_PageUp:
            self.zoom_y(1 / 1.5)
        elif k == Key.Key_PageDown:
            self.zoom_y(1.5)
        elif k in (Key.Key_R, Key.Key_Home):
            self.sigReset.emit(self)
        else:
            ev.ignore()
            return
        ev.accept()


class YRangeBar(QtWidgets.QWidget):
    """Per-graph vertical range: min / max boxes (Enter applies), +, -, Auto."""

    sigManual = QtCore.Signal(object)  # viewbox the user fixed by hand

    def __init__(self, graphs: list[tuple[str, pg.ViewBox, str]], parent=None):
        super().__init__(parent)
        flow = FlowLayout(self, hspacing=18)
        flow.setContentsMargins(4, 0, 4, 0)
        self._rows = []
        for name, vb, unit in graphs:
            # one unit per graph, so a narrow window wraps whole groups
            group = QtWidgets.QWidget()
            lay = QtWidgets.QHBoxLayout(group)
            lay.setContentsMargins(0, 0, 0, 0)
            flow.addWidget(group)
            lay.addWidget(QtWidgets.QLabel(f"{name}:"))
            lo, hi = QtWidgets.QLineEdit(), QtWidgets.QLineEdit()
            for e, tip in ((lo, "min"), (hi, "max")):
                e.setFixedWidth(70)
                e.setPlaceholderText(tip)
                e.setToolTip(f"{name} {tip} [{unit}] - type a value and press Enter")
                e.returnPressed.connect(lambda vb=vb, lo=lo, hi=hi: self._apply(vb, lo, hi))
                lay.addWidget(e)
            lay.addWidget(QtWidgets.QLabel(unit))
            for txt, fac in (("+", 1 / 1.5), ("−", 1.5)):
                b = QtWidgets.QToolButton()
                b.setText(txt)
                b.setToolTip("zoom in" if txt == "+" else "zoom out")
                b.clicked.connect(lambda _=False, vb=vb, fac=fac: self._zoom(vb, fac))
                lay.addWidget(b)
            a = QtWidgets.QToolButton()
            a.setText("Auto")
            a.clicked.connect(lambda _=False, vb=vb: vb.enableAutoRange(axis=pg.ViewBox.YAxis))
            lay.addWidget(a)
            self._rows.append((vb, lo, hi))
            vb.sigYRangeChanged.connect(lambda _vb, rng, lo=lo, hi=hi: self._show(rng, lo, hi))

    @staticmethod
    def _show(rng, lo, hi):
        for e, v in ((lo, rng[0]), (hi, rng[1])):
            if not e.hasFocus():
                e.setText(f"{v:.4g}")

    def _apply(self, vb, lo, hi):
        try:
            a, b = float(lo.text()), float(hi.text())
        except ValueError:
            return
        if a == b:
            return
        vb.setYRange(min(a, b), max(a, b), padding=0)
        lo.clearFocus()
        hi.clearFocus()
        self.sigManual.emit(vb)

    def _zoom(self, vb, fac):
        vb.scaleBy(y=fac)
        self.sigManual.emit(vb)
