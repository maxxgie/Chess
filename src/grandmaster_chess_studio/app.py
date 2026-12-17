"""Application entry point for Grandmaster Chess Studio."""
from __future__ import annotations

import logging
import sys

from .config import ConfigManager, setup_logging


def main(argv: list[str] | None = None) -> int:
    """Launch the desktop application. Returns a process exit code."""
    argv = list(sys.argv if argv is None else argv)
    config_manager = ConfigManager()
    setup_logging(config_manager.data_dir)
    log = logging.getLogger("grandmaster_chess_studio")
    log.info("Starting Grandmaster Chess Studio")

    try:
        from PySide6 import QtCore, QtGui, QtWidgets
    except Exception as exc:  # pragma: no cover - environment issue
        print(f"PySide6 is required to run the desktop UI: {exc}", file=sys.stderr)
        return 1

    try:
        QtCore.QCoreApplication.setAttribute(
            QtCore.Qt.ApplicationAttribute.AA_UseHighDpiPixmaps, True)
    except Exception:
        pass

    app = QtWidgets.QApplication(argv)
    app.setApplicationName("Grandmaster Chess Studio")
    app.setApplicationDisplayName("Grandmaster Chess Studio")
    app.setOrganizationName("Grandmaster Chess Studio")
    app.setStyle("Fusion")

    from .ui.main_window import MainWindow

    window = MainWindow(config_manager=config_manager)
    window.show()
    if window.config.show_coordinates is not None:
        pass
    return app.exec()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
