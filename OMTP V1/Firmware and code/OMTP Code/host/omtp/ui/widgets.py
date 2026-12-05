"""Small reusable widgets."""

from __future__ import annotations

import math

from PySide6 import QtCore, QtGui, QtWidgets


class FlowLayout(QtWidgets.QLayout):
    """Lays items out left to right and wraps onto further lines when the
    width runs out, so a long row of controls never forces the window wider
    (e.g. 16:10 laptop screens with display scaling)."""

    def __init__(self, parent=None, hspacing: int = 8, vspacing: int = 4):
        super().__init__(parent)
        self._items: list[QtWidgets.QLayoutItem] = []
        self._h = hspacing
        self._v = vspacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return QtCore.Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QtCore.QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, apply=True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QtCore.QSize()
        for it in self._items:
            size = size.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return size + QtCore.QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect, apply: bool) -> int:
        m = self.contentsMargins()
        r = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = r.x(), r.y(), 0
        for it in self._items:
            if it.widget() is not None and not it.widget().isVisibleTo(self.parentWidget()):
                continue
            hint = it.sizeHint()
            if x > r.x() and x + hint.width() > r.right() + 1:
                x, y, line_h = r.x(), y + line_h + self._v, 0
            if apply:
                it.setGeometry(QtCore.QRect(QtCore.QPoint(x, y), hint))
            x += hint.width() + self._h
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y() + m.bottom()


def labelled(label: str, widget: QtWidgets.QWidget) -> QtWidgets.QWidget:
    """A label and its control as one unit (so a FlowLayout never splits them)."""
    w = QtWidgets.QWidget()
    lay = QtWidgets.QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(QtWidgets.QLabel(label))
    lay.addWidget(widget)
    return w


class StatusChip(QtWidgets.QLabel):
    """Coloured status pill, e.g. 'Driver: ENABLED' (UI-5)."""

    STYLES = {
        "ok": ("#2e7d32", "#ffffff"),
        "warn": ("#f9a825", "#000000"),
        "bad": ("#c62828", "#ffffff"),
        "off": ("#9e9e9e", "#ffffff"),
        "info": ("#1565c0", "#ffffff"),
    }

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.title = title
        self.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.setMinimumWidth(110)
        self.set("-", "off")

    def set(self, text: str, level: str = "info", tooltip: str = "") -> None:
        bg, fg = self.STYLES.get(level, self.STYLES["info"])
        self.setText(f"{self.title}: <b>{text}</b>")
        self.setStyleSheet(f"QLabel {{ background:{bg}; color:{fg}; border-radius:9px; padding:3px 9px; }}")
        self.setToolTip(tooltip)


class LimitedSpin(QtWidgets.QWidget):
    """A spin box whose range is the firmware limit, with the limit shown beside it (UI-4)."""

    valueChanged = QtCore.Signal(float)

    def __init__(self, decimals: int = 3, suffix: str = "", step: float = 0.1, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.spin = QtWidgets.QDoubleSpinBox()
        self.spin.setDecimals(decimals)
        self.spin.setSingleStep(step)
        self.spin.setKeyboardTracking(False)
        self.spin.setAccelerated(True)
        if suffix:
            self.spin.setSuffix(f" {suffix}")
        self.spin.setMinimumWidth(110)
        self.limit = QtWidgets.QLabel("")
        self.limit.setStyleSheet("color:#666;")
        lay.addWidget(self.spin)
        lay.addWidget(self.limit, 1)
        self.spin.valueChanged.connect(self.valueChanged.emit)

    def value(self) -> float:
        return self.spin.value()

    def setValue(self, v: float) -> None:
        self.spin.setValue(v)

    def setRange(self, lo: float, hi: float, text: str | None = None) -> None:
        self.spin.setRange(lo, hi)
        if text is not None:
            self.limit.setText(text)

    def setLimitText(self, text: str, warn: bool = False) -> None:
        self.limit.setText(text)
        self.limit.setStyleSheet("color:#b26a00;" if warn else "color:#666;")


def fmt_value(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if math.isnan(v):
            return "n/a"
        a = abs(v)
        if a == 0:
            return "0"
        if a >= 1000 or a < 1e-3:
            return f"{v:.4g}"
        if a >= 100:
            return f"{v:.2f}"
        if a >= 1:
            return f"{v:.4f}"
        return f"{v:.5f}"
    return str(v)


class ResultsTable(QtWidgets.QTableWidget):
    """Two-column (quantity, value) table."""

    def __init__(self, parent=None):
        super().__init__(0, 2, parent)
        self.setHorizontalHeaderLabels(["Quantity", "Value"])
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.setAlternatingRowColors(True)
        self.setMinimumHeight(160)

    def set_rows(self, rows: dict | list, highlight: set[str] | None = None) -> None:
        items = list(rows.items()) if isinstance(rows, dict) else list(rows)
        self.setRowCount(len(items))
        bold = QtGui.QFont()
        bold.setBold(True)
        for r, (k, v) in enumerate(items):
            a = QtWidgets.QTableWidgetItem(str(k))
            b = QtWidgets.QTableWidgetItem(fmt_value(v))
            b.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            if highlight and k in highlight:
                a.setFont(bold)
                b.setFont(bold)
            self.setItem(r, 0, a)
            self.setItem(r, 1, b)

    def as_text(self) -> str:
        lines = []
        for r in range(self.rowCount()):
            lines.append(f"{self.item(r, 0).text()}\t{self.item(r, 1).text()}")
        return "\n".join(lines)


def hline() -> QtWidgets.QFrame:
    f = QtWidgets.QFrame()
    f.setFrameShape(QtWidgets.QFrame.Shape.HLine)
    f.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)
    return f


def note_label(text: str) -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(text)
    lab.setWordWrap(True)
    lab.setStyleSheet("color:#555;")
    return lab
