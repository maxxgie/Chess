# Grandmaster Chess Studio

A professional, **offline-first** desktop chess platform: a grandmaster-strength
engine, an analysis workstation, a personal coach, an opening preparation tool,
a training platform and a chess database — built in Python with PySide6.

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Menu / toolbars: new game · analysis · PGN · analyze · hint · review …  │
├───────────────┬──────────────────────────────────────────┬───────────────┤
│ Moves         │  Player clock / captured pieces          │ Opening       │
│ & Variations  │  ┌──────────────────────┐ ▏Evaluation   │ Explorer      │
│               │  │   Interactive board  │ ▏bar          │ Statistics    │
│  (or Chess    │  └──────────────────────┘ ▏            │ Engine (tabs) │
│  Intelligence │  Replay controls  ⏮ ◀ ▶ ▶| ⏭  speed  ⇅ │               │
│  tabs)        │  Evaluation graph (click to seek)        │               │
├───────────────┴──────────────────────────────────────────┴───────────────┤
│ Game Review │ Coach (AI) │ Training  … bottom dock, resizable           │
├──────────────────────────────────────────────────────────────────────────┤
│ Status bar                                         Engine: Stockfish   │
└──────────────────────────────────────────────────────────────────────────┘
```

## Quick start

```powershell
pip install -r requirements.txt
python run.py
```

* Requires Python 3.11+ (tested on 3.13) and `python-chess`, `PySide6`, `numpy`.
* **Stockfish** is optional but recommended: drop
  `stockfish-windows-x86-64-*.exe` into `engines/` (the repository ships one
  under `engines/stockfish/`), set the `STOCKFISH_PATH` environment variable, or
  point to it from the Engine settings. When Stockfish is not found, the
  built-in PVS engine is used transparently.

Run the tests:

```powershell
$env:PYTHONPATH='src'; python -m pytest tests/ -q -p no:asyncio
```

## Architecture

The domain layer never imports Qt; the UI depends on protocols in
`core/interfaces.py`. Immutable `GameState` objects are shared safely with
background workers.

| Layer | Package | Responsibility |
|---|---|---|
| Models | `models.py` | Shared dataclasses: `GameState`, `AnalysisResult`, `EngineLine`, `MoveAnalysis`, `GameReview`, `OpeningInfo`, `GameRecord`, … |
| Rules | `core/rules.py`, `core/board_state.py` | FIDE rules (castling legality, en passant pins, under-promotion, checkmate, stalemate, threefold, fifty-move, insufficient material, resignation, draw offers, time forfeits). `perft` suite validates move generation. |
| Engine | `core/search.py`, `core/evaluator.py`, `core/see.py`, `core/transposition.py`, `core/zobrist.py`, `core/uci.py`, `core/engine_service.py` | Iterative deepening PVS, aspiration, null-move, LMR, killers/history, transposition table, quiescence with SEE + delta pruning, MultiPV; positional evaluator with explanations; asynchronous Stockfish UCI bridge. |
| Chess Intelligence | `core/tactics.py`, `core/coach.py`, `core/move_classifier.py`, `core/game_review.py`, `core/replay.py`, `core/endgame.py`, `core/opening_prep.py`, `core/knowledge.py`, `core/annotation.py`, `core/engine_compare.py` | Tactical motif recognition & threats, natural-language coaching, move classification (14 categories), full game review, variation tree + replay, endgame knowledge, repertoires & opening prep, glossary, auto-annotated PGN, engine comparison & tournaments. |
| Data | `data/database.py`, `data/pgn.py`, `data/research.py`, `data/statistics.py`, `data/puzzles.py` | SQLite (games, indexed positions, repertoires, analysis, training, profiles, bookmarks, settings), PGN/FEN/EPD round-trip with comments/NAGs, position similarity research, progress statistics, built-in puzzles. |
| Features | `features/game_manager.py`, `features/navigation.py`, `features/training.py`, `features/ai_coach.py`, `features/personal_coach.py`, `features/advanced_training.py` | Play loop with clocks/resign/draw, overlay state, training sessions, conversational coach, personal weakness analytics, evaluation/mistake-correction/drill trainers. |
| UI | `ui/main_window.py`, `ui/widgets/`, `ui/themes.py`, `ui/pieces.py`, `ui/audio.py`, `ui/workers.py` | Docked panels, interactive board (drag/click, arrows, highlights, overlays), evaluation bar/graph, styled move list, review/engine/opening/statistics panels, AI coach & training panels, Chess Intelligence tabs, SVG piece sets, generated audio, background workers. |

## Feature overview

### Playing
* New Game (vs engine, White by default), adjustable clocks/increments, undo,
  draw offers, draw claims, resignation, time forfeits.
* Engine profiles: Casual (1200), Club (1600), Expert (2000), Master (2400),
  Unlimited — Stockfish strength limited via `UCI_Elo` when available.
* Live coaching after each move, progressive hints (5 levels), legal-target
  dots, last-move / check highlights, arrows and highlights
  (right-drag = arrow, right-click = highlight, Shift = multi-highlight,
  Ctrl = clear), attack/defense overlay, heat map, piece influence.

### Analysis
* MultiPV engine panel (depth, nodes, NPS, time, PV lines, evaluation notes).
* Evaluation bar and clickable evaluation graph; move list with classification
  icons; opening explorer with plans, themes and master statistics.
* Unlimited variations from any position; promote any branch to the main line.
* Replay: step, jump, autoplay with variable speed, restart, resume.

### Review & training
* Game review: accuracy, ACPL, phase accuracy, per-move classification
  (Brilliant, Great, Best, Excellent, Good, Book, Inaccuracy, Mistake,
  Blunder, Missed Win, Missed Mate, Forced, Only Move), critical moments,
  timeline and annotated PGN export.
* Training modes: puzzles, tactic, opening trainer, endgame trainer, guess the
  best move, time challenge, personal drills and mistake correction.
* Personal Coach: analyses your games/training history, detects tactical,
  opening, endgame, time-management and decision weaknesses, generates a
  personalised study plan and exercises from your own games.

### Database
* SQLite with WAL; save, search, delete games; bulk PGN import.
* Position index for similarity search and move-sequence search.
* Repertoires (trees) for White/Black, practice positions, gap analysis vs
  engine, opening strength/weakness reports, head-to-head stats.
* Bookmarks, recent positions, training history, profiles, settings.

### Chess Intelligence (new)
The **Chess Intelligence** dock (left, tabbed with Moves) provides:
* **Repertoire** — create/save/load repertoires, import openings, practise lines.
* **Research** — structured game search, position similarity, head-to-head.
* **Personal Coach** — weakness report, plan, generated exercises (double-click
  to start a drill).
* **Endgame** — family, themes, plans, theory and techniques for the current position.
* **Engines** — compare engines on the current position and run a mini-tournament.

## Keyboard shortcuts

| Key | Action |
|---|---|
| Ctrl+N | New game |
| Ctrl+Shift+N | New analysis board |
| Ctrl+O / Ctrl+S | Open / save PGN |
| Ctrl+Z / Ctrl+Y | Undo / redo |
| Left / Right | Previous / next move |
| Home / End | First / last move |
| Space | Play / pause replay |
| F | Flip board |
| Ctrl+A | Analyze position |
| Ctrl+R | Review game |
| H | Hint |
| Ctrl+K | Focus AI coach |
| Ctrl+T | Training |
| Ctrl+P | Next puzzle |
| Ctrl+Shift+C / Ctrl+Shift+V | Copy / paste FEN |

### Advanced Grandmaster Training Mode ("Think Like a Grandmaster")

The **Grandmaster** tab in the bottom dock runs a professional training workflow:

1. **Think independently** — a critical position is loaded (from the Grandmaster &
tactical library or from mistakes in your own games). Nothing interrupts you:
analyse, try candidate moves and calculate.
2. **Commit** — play your move on the board. The position can also be reset to
think again.
3. **Grandmaster Thinking Report** — after you commit you get:
   * *What a strong player notices first* (imbalances, weak squares, motifs).
   * *Critical factors*: strategic, tactical, plan, dynamic, defensive, calculation.
   * *Position assessment*: what the position demands, who is better, position type.
   * *Candidate move comparison*: your move (evaluation, why it works, strengths,
     weaknesses) vs the Grandmaster candidate (evaluation, why stronger, resulting position).
   * *Calculation report*: the key variations, which moves work/fail and why.
   * *Mistake analysis*: the chess reason behind an error — not just "-3.5".
   * *Reveal*: your idea, the stronger idea, and the Grandmaster approach.
   * *Practical advice*: what a strong tournament player focuses on here.
4. Challenge positions include the built-in Grandmaster/tactical library and
   critical positions mined from your own games. A challenge asks
   "Find the strongest continuation" — never basic questions.

### Human-Like Grandmaster Personalities

The **Play Mode** toolbar has an **Opponent** selector. Personalities replace
artificial difficulty levels with recognizable playing styles that influence
opening choice, risk tolerance, exchanges, tactical decisions, endgame
preferences and thinking time (each still plays strong chess):

* **Aggressive Grandmaster** — dynamic attacker: initiative, attacking chances,
  calculated risks and sacrifices for activity.
* **Positional Grandmaster** — technical strategist: gradual improvement, avoids
  risks, converts small advantages and prefers favourable endgames.
* **Tactical Specialist** — calculation monster: forcing lines, combinations,
  punishes inaccuracies immediately.
* **Defensive Grandmaster** — elite defender: absorbs pressure, exchanges
  attacking pieces, finds counterplay and resources in worse positions.
* **Universal Grandmaster** — complete player: adapts style to the position and
  balances strategy and tactics (strongest overall opponent).

After a game the coach explains the result in terms of the opponent's style
(e.g. "You allowed the aggressive player to open files against your king"),
and **Adaptive Opponent** picks the personality that best challenges you based
on your strengths, weaknesses and previous games.

## Extensibility

* `core/interfaces.py` defines structural protocols (`IEngine`, `IEvaluator`,
  `IOpeningBook`, `ICoach`, `IGameDatabase`, `IReplayEngine`) — substitute
  implementations for plugins.
* `EngineProvider` in `core/engine_compare.py` lets any engine (UCI wrapper,
  internal search, callable) participate in comparisons and tournaments.
* Engines, openings (JSON extension at `data/openings.json`), themes and audio are
  data/config-driven; background workers keep the UI responsive.
* Designed for future additions: online play/cloud sync, variant rules
  (`python-chess` supports Chess960/variants), engine marketplace, scripting.

## Quality

* 170+ automated tests: perft reference suite (6 positions, up to 4,085,603
  nodes), FIDE rule edge cases, evaluator/search, SEE, Zobrist/TT, openings &
  transpositions, PGN/FEN round-trip, database integrity, replay/variations,
  game manager clocks/forfeits, training, tactics/coach/review, intelligence
  subsystems, the Grandmaster training mode, personalities and adaptive
  opponent, and headless UI interaction tests (Qt offscreen platform).
* Logging to `%LOCALAPPDATA%/GrandmasterChessStudio/logs/studio.log`; errors
  are handled defensively; the engine falls back from Stockfish to internal
  search automatically.
