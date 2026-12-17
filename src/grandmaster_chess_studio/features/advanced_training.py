"""Advanced training modes: evaluation guess, mistake correction, personalised drills.

These complement the existing puzzle/opening/endgame trainers with:
* Position Evaluation Training — user estimates White's advantage from a
  position; scored against the engine's evaluation.
* Mistake Correction — replays positions from the player's own games where
  they erred and asks them to find the better move.
* Personalized Exercise Sets — built from the PersonalCoach profile.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import chess

from ..core.board_state import GameState
from ..core.engine_service import EngineService
from ..core.openpiece import noop as _noop  # type: ignore  # placeholder removed below
from ..models import AnalysisResult
