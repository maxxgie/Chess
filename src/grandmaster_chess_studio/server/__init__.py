"""Local HTTP + WebSocket bridge for the Grandmaster Chess Studio UI.

This package exposes the existing ``grandmaster_chess_studio`` Python services
(engine, openings, database, coaching, training, ...) over a local JSON API so
that the React + TypeScript frontend can drive them.

Run with:

    python -m grandmaster_chess_studio.server

or:

    uvicorn grandmaster_chess_studio.server.api:app --host 127.0.0.1 --port 8765
"""
from __future__ import annotations

import uvicorn

from .api import app

__all__ = ["app", "main"]
__version__ = "1.0.0"


def main(host: str = "127.0.0.1", port: int = 8765, reload: bool = False) -> None:
    """Start the API server on localhost."""
    uvicorn.run(app, host=host, port=port, reload=reload)


if __name__ == "__main__":
    main()
