"""Local HTTP + WebSocket bridge for the Grandmaster Chess Studio UI.

This package does not contain any chess logic.  It exposes the existing
``grandmaster_chess_studio`` Python services (engine, openings, database,
coaching, training, training personalities, ...) over a local JSON API so
that the React + TypeScript frontend can drive them.
"""

__all__ = ["__version__"]
__version__ = "1.0.0"
