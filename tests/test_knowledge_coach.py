"""Knowledge base and enhanced AI coach integration tests."""

from __future__ import annotations

from grandmaster_chess_studio.core.board_state import GameState
from grandmaster_chess_studio.core.knowledge import KNOWLEDGE_BASE, KnowledgeBase
from grandmaster_chess_studio.data.database import GameDatabase
from grandmaster_chess_studio.features.ai_coach import AICoach


def test_knowledge_base_lookup_and_search():
    kb = KnowledgeBase()
    assert len(kb) >= 30
    pin = kb.get("pin")
    assert pin is not None and pin.category == "Tactics"
    assert "more valuable piece" in pin.summary
    hits = kb.search("mate")
    assert any(h.term == "Smothered mate" for h in hits)
    assert "Tactics" in kb.categories()
    explanation = kb.explain("lucena")
    assert "Lucena" in explanation and "rook" in explanation.lower()
    assert "No entry" in kb.explain("nonexistent-term-xyz")
    # Case-insensitive and fuzzy fallback
    assert kb.explain("PIN").startswith("Pin")


def test_knowledge_entries_have_unique_terms():
    terms = [e.term.lower() for e in KNOWLEDGE_BASE]
    assert len(terms) == len(set(terms))


def test_ai_coach_uses_endgame_intelligence():
    coach = AICoach(engine=None)
    state = GameState(fen="4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")
    answer = coach.ask("Teach me an endgame", state=state)
    assert "King and Pawn" in answer.text or "pawn" in answer.text.lower()
    # Specific technique queries
    opp = coach.ask("Explain the opposition", state=state)
    assert "pposition" in opp.text or "king" in opp.text.lower()


def test_ai_coach_personal_plan_and_weakness_from_db():
    db = GameDatabase(":memory:")
    db.record_training("puzzle", "p001", False, 1000, 600)
    db.record_training("puzzle", "p002", False, 1500, 600)
    db.save_game(
        white="Player",
        black="X",
        result="0-1",
        source="user",
        opening="Sicilian Defence",
        moves="e2e4 c7c5",
    )
    db.save_game(
        white="Player",
        black="Y",
        result="0-1",
        source="user",
        opening="Sicilian Defence",
        moves="e2e4 c7c5",
    )
    coach = AICoach(engine=None, database=db)
    weak = coach.ask("Detect my weaknesses")
    assert "Tactics" in weak.text or "Tactical" in weak.text or "Opening" in weak.text
    plan = coach.ask("What should I study?")
    assert "plan" in plan.text.lower() or "Tactics" in plan.text
    exercise = coach.ask("Give me exercises")
    assert exercise.text
    db.close()


def test_ai_coach_why_and_position_still_work():
    from grandmaster_chess_studio.core.engine_service import EngineService
    from grandmaster_chess_studio.config import EngineConfig

    engine = EngineService(EngineConfig(use_stockfish=False))
    coach = AICoach(engine=engine)
    state = GameState()
    position = coach.ask("Explain the position", state=state)
    assert position.text
    why = coach.ask("Why is that the best move?", state=state)
    assert why.text
    engine.close()
