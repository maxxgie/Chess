# Grandmaster Chess Studio — Architecture & Developer Guide

## Design principles

1. **Clean layers, no Qt in the domain.** `core/`, `data/`, `features/`,
   `models.py`, `config.py` never import PySide6. Only `ui/` and `app.py` do.
2. **Immutable game state.** `GameState` wraps a `python-chess.Board` and all
   mutations return new instances (`make_move`), so analysis threads, replay
   timelines and variation trees can share states without locks.
3. **Protocols over inheritance.** `core/interfaces.py` defines `IEngine`,
   `IEvaluator`, `IOpeningBook`, `ICoach`, `IGameDatabase`, `IReplayEngine`.
   Concrete services are injected into the UI.
4. **Scores contract.** All `EngineLine.score_cp` / `mate` are **white-relative**
   (positive = White ahead; positive mate = White delivers mate). UCI reports
   side-to-move relative scores; `UCIInfo.to_engine_line(turn)` converts them.
   The internal `SearchEngine` returns white-relative lines. `classify_move`
   converts to mover perspective internally.
5. **Non-blocking UI.** Engine analysis, engine replies, game review and PGN
   import run in `QThread` workers (`ui/workers.py`).

## Data flow

```
Board click ──► MainWindow.on_board_move
   ├─ analysis/replay ──► ReplayEngine.add_variation ──► _refresh_board()
   ├─ play             ──► GameManager.make_move ──► MoveReplyWorker (engine)
   └─ training         ──► TrainingManager / Repertoire / PersonalizedDrillTrainer

_analysis_worker ──► EngineService.analyse
   ├─ Stockfish UCI (core/uci.py)        ──► white-relative EngineLines
   └─ Internal SearchEngine (core/search.py) ──► white-relative EngineLines
   └─► AnalysisResult ──► EnginePanel / EvaluationBar / NavigationController arrows
```

## Chess engine

`core/search.py` implements an iterative-deepening **negamax PVS** search:

* PVS with null-window re-search, aspiration at the root
* null-move pruning (guarded by check / mate / material), reverse-futility off
* LMR for late quiet moves, futility pruning at frontier depth
* killer moves + history heuristic + MVV/LVA move ordering
* transposition table keyed by Zobrist hash (stored with PV move, depth, bound)
* quiescence search with captures/promotions, SEE pruning, delta pruning, check evasions
* repetition / fifty-move draw detection in the tree
* MultiPV: each root move searched with full windows, sorted by score
* mate scores `MATE_SCORE - ply`, converted to move distances for `EngineLine`

`core/evaluator.py` computes material, piece-square activity, pawn structure
(isolated/doubled/passed), king safety, mobility, center control, bishop pair,
outposts, rook activity, space, tempo and endgame scaling, and produces
human-readable `explanations`. `evaluate(..., fast=True)` is used inside the
search.

`core/see.py` recursive static exchange evaluation is used for capture pruning
and for quiescence.

`core/uci.py` is a thread-safe UCI bridge: binary chunk reader with line
splitting, protocol events (`uciok`, `readyok`, `bestmove`), info parsing into
`UCIInfo`, MultiPV selection, `analyse_sync`/`analyse_async`. Stockfish is
discovered via `locate_stockfish()` (explicit path, `STOCKFISH_PATH`, `PATH`,
`engines/` recursively).

## Intelligence subsystems

* **Tactics** (`core/tactics.py`): pins, skewers, forks, discovered attacks/checks,
  batteries, mate patterns (back-rank, smothered), hanging pieces, hanging/threat
  reports and weak squares.
* **Coach** (`core/coach.py`): move explanations (evaluation delta, motifs,
  threats, engine recommendation, PV walk, plan notes), progressive 5-level
  hints, opening and endgame explanations, study plans.
* **Classification** (`core/move_classifier.py`): 14 categories using CP loss
  and mate context; book/only-move/forced handling; accuracy curve.
* **Game review** (`core/game_review.py`): per-move classification, phase
  accuracy, accuracy averages, ACPL, critical moments, evaluation graph,
  opening recognition.
* **Replay** (`core/replay.py`): `VariationTree` (arbitrary branches, main-line
  promotion, lookup by UCI line), `ReplayEngine` (navigation, autoplay
  generator, current analysis with opening lookup, cached review).
* **Endgame** (`core/endgame.py`): family detection (K+P, rook, minor, queen,
  pawnless), themes (Lucena, Philidor, opposition, triangulation, passed pawn,
  wrong bishop, bishop+knight mate, fortress, pawn race), plans and theory.
* **Opening prep** (`core/opening_prep.py`): `Repertoire` tree, persistence via
  `repertoires`/`repertoire_moves` tables, practice positions, expected moves,
  gap analysis vs engine, opening strength/weakness from the database.
* **Knowledge base** (`core/knowledge.py`): 35+ searchable entries (tactics,
  strategy, endgames, openings, rules) with related terms.
* **Auto annotation** (`core/annotation.py`): annotated PGN from `GameReview`
  with NAGs and coach comments.
* **Engine comparison/tournament** (`core/engine_compare.py`): `EngineProvider`
  protocol, `InternalEngineProvider`, `StockfishProvider`, `compare_engines`,
  round-robin `run_tournament` with standings.
* **Personal coach** (`features/personal_coach.py`): weakness report (tactical,
  opening, endgame, time management, decision patterns) from training history
  and engine-reviewed games; personalized exercises; improvement plan.
* **Advanced training** (`features/advanced_training.py`):
  `EvaluationTrainer` (position evaluation guesses), `MistakeCorrectionTrainer`,
  `PersonalizedDrillTrainer`, `TrainingScheduler`.
* **Grandmaster training mode** (`core/grandmaster_mode.py`,
  `ui/widgets/grandmaster_panel.py`): `GrandmasterTrainer` drives the
  think-independently → commit → Grandmaster Thinking Report flow. Pure
  builder functions (`build_position_assessment`, `build_critical_factors`,
  `build_candidates`, `compare_candidate_moves`, `build_calculation_report`,
  `analyse_mistake`, `build_thinking_report`) produce the report sections
  (first notice, critical factors, candidate comparison, calculation,
  mistake analysis, reveal, practical advice). Positions come from
  `BUILTIN_GM_POSITIONS` or `positions_from_personal_games` (mistakes mined
  from the local DB).
* **Grandmaster personalities** (`core/personalities.py`):
  `PersonalityProfile` (aggressive/positional/tactical/defensive/universal)
  with style weights; `score_move_for_personality` / `choose_move_for_personality`
  pick among the engine's MultiPV candidates; `PersonalityEngine` wraps an
  `EngineService`; `analyse_game_vs_personality` produces post-game insight;
  `AdaptiveOpponent` learns the player's strengths/weaknesses and recommends
  a personality. `ui/workers.py::MoveReplyWorker` accepts a `personality` and
  selects moves accordingly.

## Database schema

`games`, `positions` (manual snapshots), `position_index` (every ply of indexed
games for similarity/move-sequence search), `analysis`, `variations`,
`annotations`, `openings`, `training_history`, `profiles`, `bookmarks`,
`recent_positions`, `settings`, `repertoires`, `repertoire_moves`.

`data/research.py` provides similarity (`position_distance` / `position_similarity`
over 64-square signatures), `find_similar_positions`, move-sequence and tactical
searches, structured `search_games_advanced`, `head_to_head` and
`material_signature`.

## UI composition

`MainWindow` (mixin `MainWindowUI` for layout, `MainWindow` for orchestration):

* Central `CenterBoardPanel`: player clocks + captured pieces, `ChessBoardWidget`
  + `EvaluationBar`, replay controls, `EvaluationGraph`.
* Left dock: `MoveListPanel` (review icons, variation/annotate buttons), tabbed
  with **Chess Intelligence** (`ui/widgets/intelligence.py`): Repertoire,
  Research, Personal Coach, Endgame, Engines.
* Right dock: `OpeningPanel`, `StatisticsPanel` (statistics + games browser +
  import/export).
* Bottom dock: `ReviewPanel`, `CoachPanel`, `TrainingPanel`.
* `ChessBoardWidget` paints cached background, last-move/check/selection
  highlights, legal-target dots, candidate markers, arrows (multiple colors),
  overlays (heat map / influence), animations via `QTimer`, promotion popup,
  drag & drop and right-click gestures.
* `PieceRenderer` draws SVG cburnett-style pieces (or Unicode glyphs) cached per
  size and device pixel ratio. `themes.py` provides 8 board themes and app
  stylesheet. `audio.py` synthesizes WAV effects played via `QSoundEffect`.

## Testing

```
tests/test_rules.py            FIDE rules, perft suite, legal move edge cases
tests/test_evaluator_search.py evaluator, SEE, Zobrist, TT, search correctness
tests/test_openings.py         opening book, transpositions, suggestions
tests/test_database_pgn.py     PGN/FEN/EPD round-trips, SQLite integrity
tests/test_replay_features.py  variations, replay, navigation, game manager, training
tests/test_coach_review.py     tactics, classification, coach, AI coach, review
tests/test_intelligence.py     endgame, opening prep, research, personal coach,
                               tournaments, advanced training, annotation
tests/test_knowledge_coach.py  knowledge base and enhanced AI coach
tests/test_ui.py               headless Qt UI + intelligence widgets
```

Run: `$env:PYTHONPATH='src'; python -m pytest tests/ -q -p no:asyncio`.

Performance note: the built-in engine is pure Python (~2k–4k nodes/s) and is a
correct fallback; Stockfish (UCI) provides grandmaster strength. The UI caps
internal-engine review depth to keep interactions responsive.
