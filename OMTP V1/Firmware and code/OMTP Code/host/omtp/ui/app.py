"""Application entry point: `python run_omtp.py` or `python -m omtp`."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from PySide6 import QtWidgets

    from .main_window import MainWindow

    app = QtWidgets.QApplication(sys.argv if argv is None else argv)
    app.setApplicationName("OMTP")
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
