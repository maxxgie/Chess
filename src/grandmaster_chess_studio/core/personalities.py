"""Human-like Grandmaster personalities.

Instead of lowering engine strength to make the opponent easier, each
personality has a distinct *style* that influences which move it chooses
among the engine's top candidates:

* **Aggressive Grandmaster** — dynamic attacker: initiative, attacking
  chances, accepts calculated risks, sacrifices material for activity.
* **Positional Grandmaster** — technical strategist: improves pieces gradually,
  avoids risks, prefers favourable endgames and small advantages.
* **Tactical Specialist** — calculation monster: forcing lines, combinations,
  punishes inaccuracies immediately.
* **Defensive Grandmaster** — elite defender: absorbing pressure, exchanging
  attacking pieces, counterplay, hard to beat.
* **Universal Grandmaster** — complete player: adapts to the position and
  balances strategy and tactics.

A personality scores each candidate move (from the engine's MultiPV lines)
using style weights: tactical/forcing bonus, king-attack bonus, exchange
preference, endgame preference, risk tolerance, piece activity and initiative.
The best-scoring move is chosen — so differences are noticeable in play.

The module also provides post-game personality analysis (explaining why a
result happened in terms of style) and an adaptive opponent that adjusts the
active personality based on the player's strengths/weaknesses and history.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any

import chess

from ..models import AnalysisResult, EngineLine
from .board_state import GameState
from .evaluator import MATERIAL, PositionEvaluator, game_phase
from .tactics import detect_motifs, detect_threats

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# Personality definitions
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class PersonalityProfile:
    """Style parameters that shape move selection and behaviour."""

    key: str
    name: str
    style_tag: (
        str  # "aggressive" | "positional" | "tactical" | "defensive" | "universal"
    )
    description: str
    # Move-selection weights (higher = preferred)
    tactical: float = 1.0  # forcing/check/capture/combination bonus
    attack: float = 1.0  # king-attack preference
    exchange: float = 0.0  # >0 likes exchanges (simplifies), <0 avoids them
    endgame: float = 0.0  # >0 prefers entering endgames
    activity: float = 1.0  # mobility / piece activity bonus
    risk: float = 1.0  # 0 = safe (picks only top move), >1 = picks slightly lesser moves for style
    initiative: float = 1.0  # bonus for gaining tempo/forcing
    opening_bias: tuple[str, ...] = ()  # preferred opening name fragments
    # Behaviour tuning
    think_time_factor: float = 1.0  # relative time usage
    sacrifice_for_activity: bool = False
    counterplay: float = 1.0  # willingness to create counterplay when worse
    # Difficulty: base Elo hint (Stockfish UCI_Elo) when used with UCI
    elo_hint: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": self.name,
            "style": self.style_tag,
            "description": self.description,
        }


AGGRESSIVE = PersonalityProfile(
    key="aggressive",
    name="Aggressive Grandmaster",
    style_tag="aggressive",
    description=(
        "Dynamic attacker: seeks the initiative, creates complications and "
        "is happy to sacrifice material for attacking chances."
    ),
    tactical=1.8,
    attack=2.2,
    exchange=-1.2,
    endgame=-0.8,
    activity=1.6,
    risk=1.6,
    initiative=2.0,
    opening_bias=(
        "Sicilian",
        "King's Indian",
        "King's Gambit",
        "Dutch",
        "Italian",
        "Vienna",
    ),
    think_time_factor=0.9,
    sacrifice_for_activity=True,
    counterplay=1.8,
    elo_hint=0,
)

POSITIONAL = PersonalityProfile(
    key="positional",
    name="Positional Grandmaster",
    style_tag="positional",
    description=(
        "Technical strategist: improves pieces gradually, controls weaknesses, "
        "avoids unnecessary risks and converts small advantages."
    ),
    tactical=0.7,
    attack=0.8,
    exchange=0.8,
    endgame=1.6,
    activity=1.2,
    risk=0.5,
    initiative=0.8,
    opening_bias=(
        "Catalan",
        "Queen's Gambit",
        "Ruy Lopez",
        "English",
        "London System",
        "Slav",
    ),
    think_time_factor=1.1,
    sacrifice_for_activity=False,
    counterplay=0.9,
)

TACTICAL = PersonalityProfile(
    key="tactical",
    name="Tactical Specialist",
    style_tag="tactical",
    description=(
        "Calculation monster: creates complex positions, finds hidden "
        "combinations and punishes inaccuracies immediately."
    ),
    tactical=2.4,
    attack=1.6,
    exchange=-0.4,
    endgame=0.0,
    activity=1.3,
    risk=1.2,
    initiative=2.2,
    opening_bias=("Sicilian", "Two Knights", "Najdorf", "Dragon", "Scotch", "Alekhine"),
    think_time_factor=1.2,
    sacrifice_for_activity=True,
    counterplay=1.4,
)

DEFENSIVE = PersonalityProfile(
    key="defensive",
    name="Defensive Grandmaster",
    style_tag="defensive",
    description=(
        "Elite defender: absorbs pressure, exchanges attacking pieces, finds "
        "resources in worse positions and creates counterplay."
    ),
    tactical=0.9,
    attack=0.5,
    exchange=1.5,
    endgame=1.0,
    activity=0.8,
    risk=0.4,
    initiative=0.5,
    opening_bias=(
        "Caro-Kann",
        "French",
        "Petrov",
        "Queen's Gambit Declined",
        "Slav",
        "Berlin",
    ),
    think_time_factor=1.3,
    sacrifice_for_activity=False,
    counterplay=1.5,
)

UNIVERSAL = PersonalityProfile(
    key="universal",
    name="Universal Grandmaster",
    style_tag="universal",
    description=(
        "Complete player: adapts style to the position, changes plans and "
        "balances strategy and tactics — the strongest overall opponent."
    ),
    tactical=1.2,
    attack=1.1,
    exchange=0.2,
    endgame=0.8,
    activity=1.2,
    risk=0.7,
    initiative=1.2,
    opening_bias=(
        "Italian",
        "Ruy Lopez",
        "Queen's Gambit",
        "Catalan",
        "English",
        "Sicilian",
    ),
    think_time_factor=1.0,
    sacrifice_for_activity=False,
    counterplay=1.1,
)

PERSONALITIES: dict[str, PersonalityProfile] = {
    p.key: p for p in (AGGRESSIVE, POSITIONAL, TACTICAL, DEFENSIVE, UNIVERSAL)
}


def get_personality(key: str) -> PersonalityProfile:
    return PERSONALITIES.get(key, UNIVERSAL)


def list_personalities() -> list[PersonalityProfile]:
    return list(PERSONALITIES.values())
