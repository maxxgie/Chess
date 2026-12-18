"""Application entry point for Grandmaster Chess Studio.

Launches the FastAPI backend on localhost and hosts the React + TypeScript
frontend in a native PySide6 QtWebEngine window.
"""
from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path

from .config import ConfigManager, setup_logging


def main(argv: list[str] | None = None) -> int:
    """Launch the desktop application. Returns a process exit code."""
    argv = list(sys.argv if argv is None else argv)
    config_manager = ConfigManager()
    setup_logging(config_manager.data_dir)
    log = logging.getLogger("grandmaster_chess_studio")
    log.info("Starting Grandmaster Chess Studio")

    # Start the FastAPI backend in a background thread
    from uvicorn import Config, Server
    from .server.api import app

    server_config = Config(app, host="127.0.0.1", port=8765, log_level="warning")
    server = Server(server_config)

    def _run_server() -> None:
        server.run()

    server_thread = threading.Thread(target=_run_server, daemon=True)
    server_thread.start()

    # Wait briefly for the server to start
    import time

    time.sleep(1.5)

    try:
        from PySide6 import QtCore, QtGui, QtWidgets, QtWebEngineWidgets, QtWebEngineCore
    except Exception as exc:
        print(f"PySide6 is required to run the desktop UI: {exc}", file=sys.stderr)
        return 1

    try:
        QtCore.QCoreApplication.setAttribute(
            QtCore.Qt.ApplicationAttribute.AA_UseHighDpiPixmaps, True)
    except Exception:
        pass

    app_qt = QtWidgets.QApplication(argv)
    app_qt.setApplicationName("Grandmaster Chess Studio")
    app_qt.setApplicationDisplayName("Grandmaster Chess Studio")
    app_qt.setOrganizationName("Grandmaster Chess Studio")

    # WebEngine settings for a native desktop feel
    profile = QtWebEngineCore.QWebEngineProfile.defaultProfile()
    profile.setHttpCacheType(QtWebEngineCore.QWebEngineProfile.MemoryHttpCache)
    profile.setPersistentCookiesPolicy(
        QtWebEngineCore.QWebEngineProfile.ForcePersistentCookies
    )

    view = QtWebEngineWidgets.QWebEngineView()
    view.setWindowTitle("Grandmaster Chess Studio")
    view.resize(1400, 900)

    # Load the React frontend served by the FastAPI backend
    view.load(QtCore.QUrl("http://127.0.0.1:8765/"))

    # Disable context menu for a more native desktop feel
    view.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.NoContextMenu)

    view.show()
    return app_qt.exec()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
