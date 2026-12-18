"""HTTP + WebSocket API for the Grandmaster Chess Studio React frontend.

Exposes the existing Python chess services (engine, database, coaching,
training, openings and review) over a local JSON API.  Runs on localhost only.
"""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import chess
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..config import AppConfig, ConfigManager
from ..core.board_state import GameState
from ..core.engine_service import EngineService
from ..core.game_review import compute_game_review
from ..core.openings import OpeningBook
from ..core.replay import ReplayEngine, VariationTree
from ..data.database import GameDatabase
from ..data.puzzles import PuzzleRepository
from ..data.statistics import StatisticsEngine
from ..features.ai_coach import AICoach
from ..features.game_manager import GameManager
from ..features.training import TrainingManager
from ..models import AnalysisResult, GameResult
from .broadcaster import Broadcaster

log = logging.getLogger("grandmaster_chess_studio.server")
services: dict[str, Any] = {}
# Strong references to background tasks so they are not garbage collected
# while the engine is still searching (asyncio only keeps weak references).
_background_tasks: set[asyncio.Task[Any]] = set()

# Engine analysis tracking for deduplication and cancellation
_analysis_lock = asyncio.Lock()
_ongoing_analyses: dict[str, asyncio.Task[Any]] = {}
_engine_health: dict[str, Any] = {
    "stockfish_restarts": 0,
    "last_restart": None,
    "consecutive_failures": 0,
    "last_analysis_time": None,
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    config_manager = ConfigManager()
    config: AppConfig = config_manager.config
    engine = EngineService(config.engine)
    opening_book = OpeningBook()
    database = GameDatabase(config_manager.db_path())
    statistics = StatisticsEngine(database)
    puzzle_repo = PuzzleRepository()
    coach = AICoach(engine, opening_book, database, statistics)
    game_manager = GameManager()
    replay = ReplayEngine(VariationTree(), engine, opening_book)
    training = TrainingManager(engine, puzzle_repo, opening_book, database)
    broadcaster = Broadcaster()
    services.update(
        {
            "config_manager": config_manager,
            "config": config,
            "engine": engine,
            "opening_book": opening_book,
            "database": database,
            "statistics": statistics,
            "puzzle_repo": puzzle_repo,
            "coach": coach,
            "game_manager": game_manager,
            "replay": replay,
            "training": training,
            "broadcaster": broadcaster,
        }
    )
    game_manager.add_listener(_on_game_event)
    _apply_game_defaults(config)
    log.info("Chess services initialized for API server")
    try:
        yield
    finally:
        engine.close()
        database.close()
        log.info("Chess services shut down")


# ---------------------------------------------------------------------------
# Engine analysis tracking and deduplication
# ---------------------------------------------------------------------------

def _make_analysis_key(fen: str, depth: int | None, time_ms: int | None, nodes: int | None, multipv: int) -> str:
    """Create a unique key for an analysis request."""
    return f"{fen}|d={depth or 'auto'}|t={time_ms or 'auto'}|n={nodes or 'auto'}|mpv={multipv}"


async def _run_analysis_with_tracking(
    key: str,
    engine: EngineService,
    state: GameState,
    depth: int | None,
    time_ms: int | None,
    nodes: int | None,
    multipv: int,
) -> AnalysisResult:
    """Run analysis with deduplication and cancellation tracking."""
    async with _analysis_lock:
        # Cancel any existing analysis for the same key
        existing = _ongoing_analyses.get(key)
        if existing and not existing.done():
            existing.cancel()
            try:
                await asyncio.wait_for(existing, timeout=2.0)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass
            log.info("Cancelled duplicate analysis for key: %s", key)

        # Create new analysis task
        async def _worker() -> AnalysisResult:
            return await asyncio.to_thread(
                engine.analyse, state, depth, time_ms, nodes, multipv
            )

        task = asyncio.create_task(_worker())
        _ongoing_analyses[key] = task
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)

    try:
        result = await asyncio.wait_for(task, timeout=(time_ms / 1000.0 + 30.0) if time_ms else 120.0)
        _engine_health["consecutive_failures"] = 0
        _engine_health["last_analysis_time"] = datetime.now(timezone.utc).isoformat()
        return result
    except asyncio.CancelledError:
        log.info("Analysis cancelled for key: %s", key)
        raise
    except asyncio.TimeoutError:
        log.warning("Analysis timed out for key: %s", key)
        _engine_health["consecutive_failures"] += 1
        # Trigger engine restart if too many failures
        if _engine_health["consecutive_failures"] >= 3:
            await _restart_stockfish()
        raise
    except Exception as exc:
        log.exception("Analysis failed for key: %s", key)
        _engine_health["consecutive_failures"] += 1
        if _engine_health["consecutive_failures"] >= 3:
            await _restart_stockfish()
        raise
    finally:
        async with _analysis_lock:
            _ongoing_analyses.pop(key, None)


async def _restart_stockfish() -> None:
    """Restart Stockfish engine after consecutive failures."""
    engine: EngineService = services["engine"]
    log.warning("Restarting Stockfish engine due to consecutive failures")
    with engine._locked:
        if engine.stockfish is not None:
            engine.stockfish.close()
            engine.stockfish = None
        # Force reinitialization on next use
        engine._ensure_stockfish()
    _engine_health["stockfish_restarts"] += 1
    _engine_health["last_restart"] = datetime.now(timezone.utc).isoformat()
    _engine_health["consecutive_failures"] = 0


async def _get_engine_health() -> dict[str, Any]:
    """Get engine health status."""
    engine: EngineService = services["engine"]
    return {
        **_engine_health,
        "active_engine": engine.active_engine_name(),
        "has_stockfish": engine.has_stockfish(),
        "stockfish_path": engine.stockfish_path(),
        "ongoing_analyses": len(_ongoing_analyses),
    }


app = FastAPI(title="Grandmaster Chess Studio API", version="1.1.0", lifespan=lifespan)

_FRONTEND_DIST = Path(__file__).resolve().parents[3] / "frontend" / "dist"
_FRONTEND_AVAILABLE = _FRONTEND_DIST.is_dir()
if _FRONTEND_AVAILABLE:
    app.mount(
        "/assets", StaticFiles(directory=str(_FRONTEND_DIST / "assets")), name="assets"
    )


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------


def _state_to_dict(state: GameState, gm: GameManager | None = None) -> dict[str, Any]:
    session = gm.session if gm is not None else None
    moves: list[dict[str, Any]] = []
    if session is not None:
        replay = chess.Board()
        for index, (uci, san) in enumerate(zip(session.pgn_moves, session.san_moves)):
            captured = None
            try:
                move = replay.parse_uci(uci)
                captured_piece = replay.piece_at(move.to_square)
                if captured_piece is not None:
                    captured = captured_piece.symbol()
                elif (
                    replay.piece_at(move.from_square)
                    and replay.piece_at(move.from_square).piece_type == chess.PAWN
                    and replay.ep_square is not None
                    and move.to_square == replay.ep_square
                ):
                    captured = "p" if replay.turn else "P"
                replay.push(move)
            except ValueError:
                pass
            moves.append(
                {
                    "ply": index + 1,
                    "uci": uci,
                    "san": san,
                    "captured": captured,
                    "fen": replay.fen(),
                }
            )
    clock = session.clock if session is not None else None
    active_color = None
    if clock is not None and clock.active_color is not None:
        active_color = "white" if clock.active_color else "black"
    return {
        "fen": state.fen,
        "turn": state.turn,
        "fullmove_number": state.fullmove_number,
        "halfmove_clock": state.halfmove_clock,
        "ply": state.ply,
        "is_check": state.is_check,
        "is_checkmate": state.is_checkmate,
        "is_stalemate": state.is_stalemate,
        "is_game_over": state.is_game_over or bool(session and session.is_over()),
        "result": session.result.value if session is not None else state.result(),
        "legal_uci": sorted(list(state.legal_uci())),
        "material_balance": state.material_balance(),
        "piece_map": dict(state.piece_map()),
        "white": session.white if session is not None else "Player",
        "black": session.black if session is not None else "Grandmaster Engine",
        "human_player": session.human_player if session is not None else "Player",
        "engine_side": session.engine_side if session is not None else None,
        "moves": moves,
        "clock": {
            "white_ms": clock.white_ms if clock else 0,
            "black_ms": clock.black_ms if clock else 0,
            "increment_ms": clock.increment_ms if clock else 0,
            "delay_ms": clock.delay_ms if clock else 0,
            "running": bool(clock and clock.running),
            "active_color": active_color,
            "enabled": clock is not None,
        },
        "draw_offer": session.draw_offer if session is not None else None,
        "stopped_reason": session.stopped_reason if session is not None else "",
        "can_redo": bool(session and session.redo_stack),
        "engine_thinking": bool(session and session.engine_side == session.state.turn and not session.is_over()),
    }


def _analysis_to_dict(result: AnalysisResult) -> dict[str, Any]:
    return {
        "fen": result.fen,
        "side_to_move": result.side_to_move,
        "lines": [line.to_dict() for line in result.lines],
        "evaluation": (
            {
                "white_cp": result.evaluation.white_cp,
                "material": result.evaluation.material,
                "pawn_structure": result.evaluation.pawn_structure,
                "king_safety": result.evaluation.king_safety,
                "mobility": result.evaluation.mobility,
                "piece_activity": result.evaluation.piece_activity,
                "center_control": result.evaluation.center_control,
                "tactical": result.evaluation.tactical,
                "endgame": result.evaluation.endgame,
                "phase": result.evaluation.phase,
                "explanations": list(result.evaluation.explanations),
                "total": result.evaluation.total,
            }
            if result.evaluation is not None
            else None
        ),
        "motifs": [
            {
                "name": m.name,
                "description": m.description,
                "squares": list(m.squares),
                "moves": list(m.moves),
                "side": m.side,
                "severity": m.severity,
            }
            for m in result.motifs
        ],
        "threats": (
            {
                "threats": list(result.threats.threats),
                "hanging_pieces": list(result.threats.hanging_pieces),
                "weak_squares": list(result.threats.weak_squares),
                "mating_attack": result.threats.mating_attack,
                "forced_sequence": list(result.threats.forced_sequence),
                "king_weakness": result.threats.king_weakness,
            }
            if result.threats is not None
            else None
        ),
        "source": result.source,
        "depth": result.depth,
        "nodes": result.nodes,
        "nps": result.nps,
        "elapsed_ms": result.elapsed_ms,
        "opening": result.opening,
    }


def _game_to_dict(g: Any) -> dict[str, Any]:
    return {
        "id": g.id,
        "white": g.white,
        "black": g.black,
        "result": g.result,
        "date": g.date,
        "event": g.event,
        "site": g.site,
        "round": g.round,
        "eco": g.eco,
        "opening": g.opening,
        "moves": g.moves,
        "pgn": g.pgn,
        "source": g.source,
        "accuracy_white": g.accuracy_white,
        "accuracy_black": g.accuracy_black,
        "time_control": g.time_control,
        "annotated": g.annotated,
        "tags": g.tags,
    }


def _opening_to_dict(info: Any, node: Any | None = None) -> dict[str, Any]:
    data = info.to_dict() if hasattr(info, "to_dict") else dict(info)
    if node is not None:
        data["moves"] = list(node.moves_san)
        data["move_uci"] = []
        board = chess.Board()
        for san in node.moves_san:
            try:
                move = board.parse_san(san)
            except ValueError:
                break
            data["move_uci"].append(move.uci())
            board.push(move)
    return data


def _book_entries() -> list[tuple[Any, Any]]:
    book: OpeningBook = services["opening_book"]
    return sorted(zip(book._nodes, [n.to_info() for n in book._nodes]), key=lambda pair: pair[1].eco)


def _find_book_node(info: Any) -> Any | None:
    data = info.to_dict() if hasattr(info, "to_dict") else (info if isinstance(info, dict) else {})
    eco = data.get("eco")
    name = data.get("name")
    for node, item in _book_entries():
        if item.eco == eco and item.name == name:
            return node
    return None


def _apply_game_defaults(config: AppConfig) -> None:
    gm: GameManager = services["game_manager"]
    if gm.session.state.ply == 0 and not gm.session.pgn_moves:
        gm.new_game(
            white=config.player_name or "Player",
            black="Grandmaster Engine",
            clock_minutes=config.clock_minutes,
            increment_seconds=config.clock_increment,
            enable_clock=config.clock_minutes > 0,
            engine_side="black",
            engine_elo=config.difficulty_elo,
            engine_depth=min(config.engine.depth, 8),
            engine_time_ms=min(config.engine.time_ms, 900),
            human_player=config.player_name or "Player",
        )


def _new_session(payload: dict[str, Any]) -> dict[str, Any]:
    gm: GameManager = services["game_manager"]
    config: AppConfig = services["config"]
    white = str(payload.get("white", config.player_name or "Player"))
    black = str(payload.get("black", "Grandmaster Engine"))
    enable_clock = bool(payload.get("enable_clock", True))
    clock_minutes = float(payload.get("clock_minutes", config.clock_minutes))
    if esp := payload.get("estimated_clock_seconds"):
        clock_minutes = float(esp) / 60.0
    engine_side = payload.get("engine_side")
    if engine_side is None and "engine_side" not in payload:
        engine_side = (
            "white"
            if payload.get("play_as") == "black"
            else ("black" if payload.get("vs_engine", True) else None)
        )
    if engine_side not in ("white", "black", None):
        engine_side = None
    gm.new_game(
        white=white,
        black=black,
        clock_minutes=clock_minutes,
        increment_seconds=float(payload.get("increment_seconds", 0)),
        delay_seconds=float(payload.get("delay_seconds", 0)),
        start_fen=payload.get("start_fen"),
        enable_clock=enable_clock,
        engine_side=engine_side,
        engine_elo=int(payload.get("engine_elo", config.difficulty_elo)),
        engine_depth=int(payload.get("engine_depth", min(config.engine.depth, 8))),
        engine_time_ms=int(
            payload.get("engine_time_ms", min(config.engine.time_ms, 900))
        ),
        human_player=white
        if engine_side == "black"
        else (black if engine_side == "white" else "Human"),
    )
    session = gm.session
    # A start position can already be terminal (e.g. a stalemate study FEN).
    if session.result == GameResult.ONGOING and session.state.is_game_over:
        session.result = session.state.result()
        _, reason = session.state.status()
        session.stopped_reason = reason
        if session.clock is not None:
            session.clock.stop()
    return _state_to_dict(gm.session.state, gm)


def _record_move(move: str, source: str) -> dict[str, Any]:
    gm: GameManager = services["game_manager"]
    try:
        gm.make_move(move, source=source)
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})  # type: ignore[return-value]
    except RuntimeError as exc:
        return JSONResponse(status_code=409, content={"error": str(exc)})  # type: ignore[return-value]
    return _state_to_dict(gm.session.state, gm)


async def _engine_reply() -> dict[str, Any] | None:
    gm: GameManager = services["game_manager"]
    engine: EngineService = services["engine"]
    if not gm.engine_turn():
        return None
    state = gm.session.state
    if state.is_game_over:
        return None
    time_ms = gm.session.engine_time_ms
    depth = gm.session.engine_depth
    try:
        move = await asyncio.wait_for(
            asyncio.to_thread(engine.best_move, state, time_ms, depth),
            timeout=(time_ms / 1000.0 + 30.0) if time_ms else 60.0,
        )
    except asyncio.TimeoutError:
        log.warning("Engine reply timed out (time_ms=%s)", time_ms)
        _engine_health["consecutive_failures"] += 1
        if _engine_health["consecutive_failures"] >= 3:
            await _restart_stockfish()
        return None
    except Exception:
        log.exception("Engine reply failed")
        _engine_health["consecutive_failures"] += 1
        if _engine_health["consecutive_failures"] >= 3:
            await _restart_stockfish()
        return None
    if not move:
        return None
    if not state.is_legal(move):
        legal = sorted(state.legal_uci())
        if not legal:
            return None
        move = legal[0]
    try:
        gm.engine_move(move)
    except Exception:
        log.exception("Engine move could not be applied: %s", move)
        return None
    _engine_health["consecutive_failures"] = 0
    _engine_health["last_analysis_time"] = datetime.now(timezone.utc).isoformat()
    return _state_to_dict(gm.session.state, gm)


def _save_finished_game() -> None:
    gm: GameManager = services["game_manager"]
    session = gm.session
    if session.game_saved or not session.is_over() or not session.pgn_moves:
        return
    database: GameDatabase = services["database"]
    opening_book: OpeningBook = services["opening_book"]
    opening = opening_book.lookup(session.pgn_moves)
    opening_name = f"{opening['eco']} {opening['name']}" if opening else ""
    today = datetime.now(timezone.utc).strftime("%Y.%m.%d")
    tc = None
    if session.clock is not None:
        tc = f"{int(round(session.clock.white_ms / 1000))}+{int(session.clock.increment_ms / 1000)}"
    database.save_game(
        white=session.white,
        black=session.black,
        result=session.result.value,
        date=today,
        eco=(opening or {}).get("eco", ""),
        opening=opening_name,
        moves=" ".join(session.pgn_moves),
        source="user",
        time_control=tc or "",
    )
    session.game_saved = True


def _on_game_event(event: str, _payload: Any) -> None:
    if event == "game_over":
        try:
            _save_finished_game()
        except Exception:
            log.exception("Failed to save finished game")


# ---------------------------------------------------------------------------
# HTTP endpoints
# ---------------------------------------------------------------------------


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "engine": services.get("engine").active_engine_name()
        if services.get("engine")
        else "offline",
    }


@app.get("/api/state")
async def get_state() -> dict[str, Any]:
    gm: GameManager = services["game_manager"]
    return _state_to_dict(gm.session.state, gm)


@app.get("/api/position")
async def inspect_position(fen: str) -> dict[str, Any]:
    try:
        state = GameState.from_fen(fen)
    except Exception as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    return _state_to_dict(state)


@app.post("/api/game/new")
async def new_game(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    state = _new_session(payload or {})
    gm: GameManager = services["game_manager"]
    if gm.engine_turn():
        reply = await _engine_reply()
        if reply:
            state = reply
    await _broadcast_state()
    return state


@app.post("/api/game/move")
async def make_move(payload: dict[str, Any]) -> dict[str, Any]:
    move = payload.get("move")
    if move is None:
        return JSONResponse(status_code=400, content={"error": "move is required"})
    result = _record_move(str(move), "human")
    if not isinstance(result, dict):
        return result
    await _broadcast_state()
    if services["game_manager"].engine_turn():
        # Let the WebSocket loop continue before running the search.  When no
        # client is connected the HTTP response already includes the engine reply.
        if services["broadcaster"].count:
            task = asyncio.create_task(_background_engine_reply())
            _background_tasks.add(task)
            task.add_done_callback(_background_tasks.discard)
        else:
            reply = await _engine_reply()
            if reply:
                result = reply
                await _broadcast_state()
    return result


async def _background_engine_reply() -> None:
    reply = await _engine_reply()
    if reply:
        await _broadcast_state()
    _broadcast_clock()


@app.post("/api/game/undo")
async def undo(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    gm: GameManager = services["game_manager"]
    plies = int((payload or {}).get("plies", 1))
    gm.undo(plies=plies)
    # In an engine game, undo the engine's reply as well so the human is to move.
    while gm.session.pgn_moves and gm.session.engine_side == gm.session.state.turn:
        gm.undo(1)
    await _broadcast_state()
    return _state_to_dict(gm.session.state, gm)


@app.post("/api/game/redo")
async def redo(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    gm: GameManager = services["game_manager"]
    gm.redo(plies=int((payload or {}).get("plies", 1)))
    if gm.engine_turn():
        await _engine_reply()
    await _broadcast_state()
    return _state_to_dict(gm.session.state, gm)


@app.post("/api/game/resign")
async def resign(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    gm: GameManager = services["game_manager"]
    color = (payload or {}).get("color")
    if color is None:
        return JSONResponse(status_code=400, content={"error": "color is required"})
    gm.resign(color=bool(color))
    await _broadcast_state()
    return _state_to_dict(gm.session.state, gm)


@app.post("/api/game/offer-draw")
async def offer_draw(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    gm: GameManager = services["game_manager"]
    by_color = (payload or {}).get("by_color", True)
    gm.offer_draw(by_color=bool(by_color))
    await _broadcast_state()
    return {"ok": True}


@app.post("/api/game/accept-draw")
async def accept_draw() -> dict[str, Any]:
    gm: GameManager = services["game_manager"]
    gm.accept_draw()
    await _broadcast_state()
    return _state_to_dict(gm.session.state, gm)


@app.post("/api/game/claim-draw")
async def claim_draw() -> dict[str, Any]:
    gm: GameManager = services["game_manager"]
    if not gm.claim_draw():
        return JSONResponse(
            status_code=409, content={"error": "Draw is not claimable yet"}
        )
    await _broadcast_state()
    return _state_to_dict(gm.session.state, gm)


@app.post("/api/game/decline-draw")
async def decline_draw() -> dict[str, Any]:
    gm: GameManager = services["game_manager"]
    gm.decline_draw()
    await _broadcast_state()
    return {"ok": True}


@app.post("/api/game/clock")
async def tick_clock() -> dict[str, Any]:
    gm: GameManager = services["game_manager"]
    alive = await asyncio.to_thread(gm.check_time)
    if not alive:
        await _broadcast_state()
    return _state_to_dict(gm.session.state, gm)


@app.post("/api/game/pause-clock")
async def pause_clock() -> dict[str, Any]:
    gm: GameManager = services["game_manager"]
    gm.pause_clock()
    await _broadcast_state()
    return _state_to_dict(gm.session.state, gm)


@app.post("/api/game/resume-clock")
async def resume_clock() -> dict[str, Any]:
    gm: GameManager = services["game_manager"]
    gm.resume_clock()
    await _broadcast_state()
    return _state_to_dict(gm.session.state, gm)


@app.post("/api/replay/line")
async def replay_line(payload: dict[str, Any]) -> dict[str, Any]:
    """Build a validated move list (SAN, captures and FEN per ply) from UCI/SAN moves."""
    start_fen = str(payload.get("start_fen") or chess.STARTING_FEN)
    try:
        board = chess.Board(start_fen)
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    records: list[dict[str, Any]] = []
    for index, raw in enumerate(payload.get("moves") or []):
        move_text = str(raw)
        try:
            if len(move_text) in (4, 5) and move_text[0] in "abcdefgh":
                move = board.parse_uci(move_text.lower())
            else:
                move = board.parse_san(move_text)
        except ValueError:
            break
        captured = None
        captured_piece = board.piece_at(move.to_square)
        if captured_piece is not None:
            captured = captured_piece.symbol()
        elif (
            board.piece_at(move.from_square)
            and board.piece_at(move.from_square).piece_type == chess.PAWN
            and board.ep_square is not None
            and move.to_square == board.ep_square
        ):
            captured = "p" if board.turn else "P"
        san = board.san(move)
        board.push(move)
        records.append({
            "ply": index + 1,
            "uci": move.uci(),
            "san": san,
            "captured": captured,
            "fen": board.fen(),
        })
    return {
        "start_fen": start_fen,
        "moves": records,
        "final_fen": board.fen(),
    }


@app.get("/api/engine/info")
async def engine_info() -> dict[str, Any]:
    engine: EngineService = services["engine"]
    config: AppConfig = services["config"]
    return {
        "name": engine.active_engine_name(),
        "source": "stockfish" if engine._ensure_stockfish() else "internal",
        "depth": config.engine.depth,
        "time_ms": config.engine.time_ms,
        "multipv": config.engine.multipv,
    }


@app.get("/api/engine/health")
async def engine_health() -> dict[str, Any]:
    return await _get_engine_health()


@app.post("/api/engine/restart")
async def engine_restart() -> dict[str, Any]:
    await _restart_stockfish()
    return {"status": "restarted", "health": await _get_engine_health()}


@app.get("/api/engine/analyse")
async def engine_analyse(
    fen: str,
    depth: int | None = None,
    time_ms: int | None = None,
    nodes: int | None = None,
    multipv: int | None = None,
) -> dict[str, Any]:
    engine: EngineService = services["engine"]
    try:
        state = GameState.from_fen(fen)
    except Exception as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    multipv = multipv or 3
    key = _make_analysis_key(fen, depth, time_ms, nodes, multipv)
    result = await _run_analysis_with_tracking(key, engine, state, depth, time_ms, nodes, multipv)
    return _analysis_to_dict(result)


@app.post("/api/engine/analyse")
async def engine_analyse_post(payload: dict[str, Any]) -> dict[str, Any]:
    engine: EngineService = services["engine"]
    try:
        state = GameState.from_fen(payload["fen"])
    except Exception as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    depth = payload.get("depth")
    time_ms = payload.get("time_ms")
    nodes = payload.get("nodes")
    multipv = payload.get("multipv", 3)
    key = _make_analysis_key(state.fen, depth, time_ms, nodes, multipv)
    result = await _run_analysis_with_tracking(key, engine, state, depth, time_ms, nodes, multipv)
    return _analysis_to_dict(result)


@app.get("/api/engine/best-move")
async def engine_best_move(
    fen: str, time_ms: int | None = None, depth: int | None = None
) -> dict[str, Any]:
    engine: EngineService = services["engine"]
    try:
        state = GameState.from_fen(fen)
    except Exception as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    move = await asyncio.to_thread(engine.best_move, state, time_ms, depth)
    if not move:
        return JSONResponse(status_code=409, content={"error": "No legal move"})
    return {"best_move": move}


@app.get("/api/openings/list")
async def openings_list() -> list[dict[str, Any]]:
    return [_opening_to_dict(info, node) for node, info in _book_entries()]


@app.get("/api/openings/search")
async def openings_search(q: str = "", limit: int = 100) -> list[dict[str, Any]]:
    book: OpeningBook = services["opening_book"]
    infos = book.search(q, limit=limit)
    entries = {(item.eco, item.name): node for node, item in _book_entries()}
    return [_opening_to_dict(info, entries.get((info.eco, info.name))) for info in infos]


@app.get("/api/openings/lookup")
async def openings_lookup(moves: str = "", name: str = "") -> dict[str, Any]:
    book: OpeningBook = services["opening_book"]
    if name:
        info = book.find_by_name(name)
    else:
        info = book.lookup(moves.split() if moves else [])
    if not info:
        return {}
    return _opening_to_dict(info, _find_book_node(info))


@app.get("/api/openings/suggest")
async def openings_suggest(moves: str = "", top: int = 5) -> list[dict[str, Any]]:
    return services["opening_book"].suggest(moves.split() if moves else [], top=top)


@app.post("/api/coach/ask")
async def coach_ask(payload: dict[str, Any]) -> dict[str, Any]:
    coach_svc: AICoach = services["coach"]
    engine: EngineService = services["engine"]
    question = str(payload.get("question", "Explain the position"))
    fen = payload.get("fen")
    analysis: AnalysisResult | None = None
    state: GameState | None = None
    if fen:
        state = GameState.from_fen(str(fen))
        analysis = await asyncio.to_thread(
            engine.analyse, state, max(6, int(payload.get("depth", 9))), 700, None, 3
        )
    message = await asyncio.to_thread(coach_svc.ask, question, state, analysis)
    return {"hint": message.text, "topic": message.topic}


@app.get("/api/coach/hint")
async def coach_hint(fen: str, level: int = 1, question: str = "") -> dict[str, str]:
    coach_svc: AICoach = services["coach"]
    engine: EngineService = services["engine"]
    state = GameState.from_fen(fen)
    level = max(1, min(5, int(level)))
    if question.strip():
        message = await asyncio.to_thread(coach_svc.ask, question, state)
        return {"hint": message.text}
    analysis = await asyncio.to_thread(engine.analyse, state, 8, 700, None, 3)
    answer = coach_svc.coach.hints(state, analysis.best_line, level)
    if level >= 3:
        context = await asyncio.to_thread(
            coach_svc.ask, "Explain the position", state, analysis
        )
        answer = f"{answer}\n\n{context.text}"
    return {"hint": answer}


@app.post("/api/review")
async def review_game(payload: dict[str, Any]) -> dict[str, Any]:
    engine: EngineService = services["engine"]
    book: OpeningBook = services["opening_book"]
    start_fen = payload.get("start_fen") or chess.STARTING_FEN
    moves = [str(m) for m in payload.get("moves", [])]
    if not moves and payload.get("game_id"):
        game = services["database"].get_game(int(payload["game_id"]))
        if game:
            start_fen = (game.tags or {}).get("FEN", chess.STARTING_FEN)
            moves = [m for m in game.moves.split() if m]
    if not moves:
        return JSONResponse(status_code=400, content={"error": "No moves to review"})
    depth = max(2, min(10, int(payload.get("depth", 6))))
    review = await asyncio.to_thread(
        compute_game_review,
        GameState.from_fen(start_fen),
        moves,
        engine,
        book,
        depth,
        150,
    )
    return {
        **review.to_dict(),
        "moves": [
            {
                "ply": move.ply,
                "move_uci": move.move_uci,
                "move_san": move.move_san,
                "side": move.side,
                "classification": move.classification.value,
                "cp_loss": move.cp_loss,
                "eval_before_cp": move.eval_before_cp,
                "eval_after_cp": move.eval_after_cp,
                "best_move_uci": move.best_move_uci,
                "best_move_san": move.best_move_san,
                "comment": move.comment,
                "motifs": list(move.motifs),
                "phase": move.phase,
                "accuracy": move.accuracy,
            }
            for move in review.moves
        ],
    }


@app.get("/api/database/games")
async def database_games(
    query: str = "", limit: int = 50, offset: int = 0
) -> list[dict[str, Any]]:
    games = services["database"].search_games(query=query, limit=limit, offset=offset)
    return [_game_to_dict(g) for g in games]


@app.get("/api/database/game/{game_id}")
async def database_game(game_id: int) -> dict[str, Any] | None:
    g = services["database"].get_game(game_id)
    return _game_to_dict(g) if g is not None else None


@app.post("/api/database/games")
async def database_save(payload: dict[str, Any]) -> dict[str, Any]:
    database: GameDatabase = services["database"]
    moves = payload.get("moves")
    if isinstance(moves, list):
        moves_text = " ".join(str(m) for m in moves)
    else:
        moves_text = str(moves or "")
    game_id = database.save_game(
        white=str(payload.get("white", "Player")),
        black=str(payload.get("black", "Grandmaster Engine")),
        result=str(payload.get("result", "*")),
        date=str(payload.get("date", datetime.now(timezone.utc).strftime("%Y.%m.%d"))),
        event=str(payload.get("event", "")),
        site=str(payload.get("site", "")),
        round_=str(payload.get("round", "")),
        eco=str(payload.get("eco", "")),
        opening=str(payload.get("opening", "")),
        moves=moves_text,
        pgn=str(payload.get("pgn", "")),
        source=str(payload.get("source", "user")),
        time_control=str(payload.get("time_control", "")),
        tags=payload.get("tags") if isinstance(payload.get("tags"), dict) else None,
    )
    saved = database.get_game(game_id)
    return _game_to_dict(saved) if saved is not None else {"id": game_id}


@app.delete("/api/database/game/{game_id}")
async def database_delete(game_id: int) -> dict[str, Any]:
    deleted = services["database"].delete_game(game_id)
    if not deleted:
        return JSONResponse(status_code=404, content={"error": "Game not found"})
    return {"ok": True}


@app.get("/api/repertoire")
async def repertoire_list(side: str | None = None) -> list[dict[str, Any]]:
    return services["database"].list_repertoires(side=side)


@app.post("/api/repertoire")
async def repertoire_save(payload: dict[str, Any]) -> dict[str, Any]:
    database: GameDatabase = services["database"]
    name = str(payload.get("name", "My repertoire")).strip() or "My repertoire"
    side = str(payload.get("side", "white"))
    description = str(payload.get("description", ""))
    moves: list[str] = [str(m) for m in payload.get("moves", [])]
    rep_id = payload.get("id")
    if rep_id:
        database.delete_repertoire(int(rep_id))
    new_id = database.create_repertoire(name, side, description)
    if moves:
        database.add_repertoire_line(new_id, moves)
    return database.get_repertoire(new_id) or {
        "id": new_id,
        "name": name,
        "side": side,
        "moves": moves,
    }


@app.delete("/api/repertoire/{repertoire_id}")
async def repertoire_delete(repertoire_id: int) -> dict[str, Any]:
    return {"ok": services["database"].delete_repertoire(repertoire_id)}


@app.get("/api/training/puzzles")
async def training_puzzles(limit: int = 10) -> list[dict[str, Any]]:
    return [p.to_dict() for p in services["puzzle_repo"].all()[:limit]]


@app.post("/api/training/result")
async def training_result(payload: dict[str, Any]) -> dict[str, Any]:
    database: GameDatabase = services["database"]
    database.record_training(
        mode=str(payload.get("mode", "puzzle")),
        puzzle_id=str(payload.get("puzzle_id", "")),
        correct=bool(payload.get("correct", False)),
        time_ms=int(payload.get("time_ms", 0)),
        rating=int(payload.get("rating", 0)),
        details=payload.get("details")
        if isinstance(payload.get("details"), dict)
        else None,
    )
    return {"ok": True, "stats": database.training_stats()}


@app.get("/api/statistics")
async def statistics_summary() -> dict[str, Any]:
    database: GameDatabase = services["database"]
    return {
        "database": database.aggregate_stats(),
        "training": database.training_stats(),
        "profile": services["statistics"]
        .compute(services["config"].player_name or "Player")
        .to_dict(),
    }


@app.get("/api/settings")
async def get_settings() -> dict[str, Any]:
    config: AppConfig = services["config"]
    database: GameDatabase = services["database"]
    saved = database.get_setting("ui", {}) or {}
    return {**config.to_dict(), "ui": saved}


@app.post("/api/settings")
async def update_settings(payload: dict[str, Any]) -> dict[str, Any]:
    manager: ConfigManager = services["config_manager"]
    config: AppConfig = manager.config
    database: GameDatabase = services["database"]
    ui_keys = {
        "moveHints",
        "candidateMoves",
        "engineSuggestions",
        "coaching",
        "evaluationBar",
        "legalMoveIndicators",
        "movementArrows",
        "coordinates",
        "animations",
        "sounds",
        "pieceSet",
        "clockStyle",
        "workspaceLayout",
        "boardFinish",
        "appTheme",
    }
    for key, value in payload.items():
        if key in ui_keys:
            continue
        if key == "engine" and isinstance(value, dict):
            for field_name, field_value in value.items():
                if hasattr(config.engine, field_name):
                    setattr(config.engine, field_name, field_value)
        elif hasattr(config, key) and key != "data_dir":
            try:
                current = getattr(config, key)
                if isinstance(current, bool):
                    value = bool(value)
                elif isinstance(current, int) and not isinstance(value, bool):
                    value = int(value)
                elif isinstance(current, float):
                    value = float(value)
            except (TypeError, ValueError):
                continue
            setattr(config, key, value)
    ui = dict(database.get_setting("ui", {}) or {})
    ui.update({key: value for key, value in payload.items() if key in ui_keys})
    database.set_setting("ui", ui)
    manager.save(config)
    engine: EngineService = services["engine"]
    engine.config = config.engine
    return {**config.to_dict(), "ui": ui}


# ---------------------------------------------------------------------------
# WebSocket protocol
# ---------------------------------------------------------------------------


async def _broadcast_state() -> None:
    broadcaster: Broadcaster = services["broadcaster"]
    gm: GameManager = services["game_manager"]
    await broadcaster.broadcast(
        {"type": "state", "payload": _state_to_dict(gm.session.state, gm)}
    )


def _broadcast_clock() -> None:
    # The clock is rendered locally; no timer messages are needed here.
    return


async def _after_change() -> None:
    await _broadcast_state()
    gm: GameManager = services["game_manager"]
    if gm.engine_turn():
        reply = await _engine_reply()
        if reply:
            await _broadcast_state()


@app.websocket("/api/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    broadcaster: Broadcaster = services.setdefault("broadcaster", Broadcaster())
    await broadcaster.connect(websocket)
    try:
        await websocket.send_text(
            json.dumps(
                {
                    "type": "state",
                    "payload": _state_to_dict(
                        services["game_manager"].session.state, services["game_manager"]
                    ),
                }
            )
        )
        while True:
            data = await websocket.receive_text()
            try:
                message = json.loads(data)
            except json.JSONDecodeError:
                await websocket.send_text(json.dumps({"error": "invalid_json"}))
                continue
            await _handle_ws_message(message, broadcaster)
    except WebSocketDisconnect:
        broadcaster.disconnect(websocket)


async def _handle_ws_message(message: dict[str, Any], broadcaster: Broadcaster) -> None:
    gm: GameManager = services["game_manager"]
    engine: EngineService = services["engine"]
    action = message.get("action")
    if action == "get_state":
        await broadcaster.broadcast(
            {"type": "state", "payload": _state_to_dict(gm.session.state, gm)}
        )
    elif action == "new_game":
        _new_session(message)
        await broadcaster.broadcast(
            {"type": "state", "payload": _state_to_dict(gm.session.state, gm)}
        )
    elif action == "make_move":
        try:
            gm.make_move(message["move"], source="human")
        except Exception as exc:
            await broadcaster.broadcast({"type": "error", "error": str(exc)})
            return
        await _broadcast_state()
        if gm.engine_turn():
            reply = await _engine_reply()
            if reply:
                await _broadcast_state()
    elif action == "undo":
        gm.undo(plies=int(message.get("plies", 1)))
        while gm.session.pgn_moves and gm.session.engine_side == gm.session.state.turn:
            gm.undo(1)
        await _broadcast_state()
    elif action == "redo":
        gm.redo(plies=int(message.get("plies", 1)))
        await _broadcast_state()
    elif action == "resign":
        gm.resign(color=bool(message.get("color", True)))
        await _broadcast_state()
    elif action == "offer_draw":
        gm.offer_draw(by_color=bool(message.get("by_color", True)))
        await _broadcast_state()
    elif action == "accept_draw":
        gm.accept_draw()
        await _broadcast_state()
    elif action == "decline_draw":
        gm.decline_draw()
        await _broadcast_state()
    elif action == "claim_draw":
        gm.claim_draw()
        await _broadcast_state()
    elif action == "pause_clock":
        gm.pause_clock()
        await _broadcast_state()
    elif action == "resume_clock":
        gm.resume_clock()
        await _broadcast_state()
    elif action == "analyse":
        fen = message.get("fen")
        if not fen:
            await broadcaster.broadcast({"type": "error", "error": "Missing fen for analyse"})
        else:
            try:
                state = GameState.from_fen(fen)
            except Exception as exc:
                await broadcaster.broadcast({"type": "error", "error": str(exc)})
            else:
                depth = message.get("depth")
                time_ms = message.get("time_ms")
                nodes = message.get("nodes")
                multipv = message.get("multipv", 3)
                key = _make_analysis_key(fen, depth, time_ms, nodes, multipv)
                try:
                    result = await _run_analysis_with_tracking(key, engine, state, depth, time_ms, nodes, multipv)
                    await broadcaster.broadcast(
                        {"type": "analysis", "payload": _analysis_to_dict(result)}
                    )
                except asyncio.CancelledError:
                    log.info("Analysis cancelled via WebSocket for key: %s", key)
                except asyncio.TimeoutError:
                    await broadcaster.broadcast({"type": "error", "error": "Analysis timed out"})
                except Exception as exc:
                    log.exception("WebSocket analysis failed")
                    await broadcaster.broadcast({"type": "error", "error": str(exc)})
    elif action == "ping":
        await broadcaster.broadcast({"type": "pong"})
    else:
        await broadcaster.broadcast({"error": f"unknown_action:{action}"})


if _FRONTEND_AVAILABLE:

    @app.get("/{path:path}")
    async def spa_fallback(path: str):
        if path.startswith("api/"):
            from fastapi import HTTPException

            raise HTTPException(status_code=404)
        requested = (_FRONTEND_DIST / path).resolve()
        if _FRONTEND_DIST.resolve() in requested.parents and requested.is_file():
            return FileResponse(str(requested))
        return FileResponse(str(_FRONTEND_DIST / "index.html"))
