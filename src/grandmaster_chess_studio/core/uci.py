"""Asynchronous UCI engine bridge (Stockfish-compatible).

Runs the external engine in a background reader thread, parses ``info`` and
``bestmove`` lines into the application's ``EngineLine`` model, and never
blocks the Qt UI thread. Supports MultiPV, depth/time/node limits, hash,
threads, UCI_Elo and UCI_LimitStrength for strength-limited play.
"""

from __future__ import annotations

import logging
import os
import queue
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import chess

from ..models import EngineLine
from .board_state import GameState

log = logging.getLogger(__name__)


@dataclass
class UCIInfo:
    depth: int = 0
    seldepth: int = 0
    multipv: int = 1
    score_cp: int | None = None  # side-to-move relative as reported
    mate: int | None = None
    pv: list[str] = field(default_factory=list)
    nodes: int = 0
    nps: int = 0
    time_ms: int = 0
    hashfull: int = 0
    string: str = ""

    def to_engine_line(self, turn: bool) -> EngineLine:
        # UCI reports scores from side-to-move perspective; convert to white.
        sign = 1 if turn == chess.WHITE else -1
        cp = (
            None
            if (self.score_cp is None and self.mate is None)
            else (self.score_cp * sign if self.score_cp is not None else None)
        )
        mate = None if self.mate is None else self.mate * sign
        return EngineLine(
            multipv=self.multipv,
            depth=self.depth,
            score_cp=cp,
            mate=mate,
            pv=list(self.pv),
            nodes=self.nodes,
            nps=self.nps,
            time_ms=self.time_ms,
            sel_depth=self.seldepth,
        )


def parse_info_line(line: str) -> UCIInfo:
    """Parse a UCI ``info`` line into a structured object."""
    tokens = line.split()
    info = UCIInfo()
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok == "depth" and i + 1 < n:
            info.depth = _int(tokens[i + 1])
            i += 2
        elif tok == "seldepth" and i + 1 < n:
            info.seldepth = _int(tokens[i + 1])
            i += 2
        elif tok == "multipv" and i + 1 < n:
            info.multipv = _int(tokens[i + 1], 1)
            i += 2
        elif tok == "score" and i + 2 < n:
            kind = tokens[i + 1]
            if kind == "cp":
                info.score_cp = _int(tokens[i + 2], 0)
            elif kind == "mate":
                info.mate = _int(tokens[i + 2], 0)
            i += 3
            if i < n and tokens[i] in ("lowerbound", "upperbound"):
                i += 1
        elif tok == "nodes" and i + 1 < n:
            info.nodes = _int(tokens[i + 1])
            i += 2
        elif tok == "nps" and i + 1 < n:
            info.nps = _int(tokens[i + 1])
            i += 2
        elif tok == "time" and i + 1 < n:
            info.time_ms = _int(tokens[i + 1])
            i += 2
        elif tok == "hashfull" and i + 1 < n:
            info.hashfull = _int(tokens[i + 1])
            i += 2
        elif tok == "pv":
            info.pv = tokens[i + 1 :]
            info.string = " ".join(tokens[i + 1 :])
            break
        elif tok == "string":
            info.string = " ".join(tokens[i + 1 :])
            break
        else:
            i += 1
    return info


def _int(text: str, default: int = 0) -> int:
    try:
        return int(text)
    except (TypeError, ValueError):
        return default


def locate_stockfish(explicit: str | None = None) -> str | None:
    """Find a Stockfish binary from explicit path, env var, PATH or repo."""
    candidates: list[str | Path] = []
    if explicit:
        candidates.append(explicit)
    env = os.environ.get("STOCKFISH_PATH")
    if env:
        candidates.append(env)
    found = shutil.which("stockfish")
    if found:
        candidates.append(found)
    root = Path(__file__).resolve().parents[3]
    engines_dir = root / "engines"
    if engines_dir.exists():
        candidates.extend(sorted(engines_dir.rglob("stockfish*.exe")))
        candidates.extend(sorted(engines_dir.rglob("stockfish")))
    for c in candidates:
        p = Path(c)
        if p.exists() and p.is_file():
            return str(p)
    return None


class UCIEngine:
    """Thread-safe UCI engine wrapper with callback streaming."""

    name = "Stockfish (UCI)"

    def __init__(
        self,
        path: str,
        on_info: Callable[[UCIInfo], None] | None = None,
        options: dict[str, str | int] | None = None,
    ) -> None:
        self.path = path
        self.on_info = on_info
        self._proc: subprocess.Popen[str] | None = None
        self._reader: threading.Thread | None = None
        self._lines: "queue.Queue[str]" = queue.Queue()
        self._callbacks: dict[str, Callable[[str], None]] = {}
        self._lock = threading.RLock()
        self._info_callback: Callable[[UCIInfo], None] | None = None
        self._bestmove_event = threading.Event()
        self._last_bestmove: str | None = None
        self._last_infos: list[UCIInfo] = []
        self._start_time = 0.0
        self._options = dict(options or {})
        self.available = False
        self._uciok_event = threading.Event()
        self._recent: list[str] = []
        self._recent_lock = threading.Lock()

    # ------------------------------------------------------------- lifecycle
    def start(self) -> bool:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return True
            try:
                creationflags = 0
                if os.name == "nt":
                    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                self._proc = subprocess.Popen(
                    [self.path],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    bufsize=0,
                    creationflags=creationflags,
                )
            except OSError as exc:
                log.error("Failed to launch UCI engine %s: %s", self.path, exc)
                return False
            self._reader = threading.Thread(
                target=self._read_loop, name="uci-reader", daemon=True
            )
            self._reader.start()
            self.send("uci")
            if not self._wait_for("uciok", timeout=10.0):
                log.warning("UCI engine did not answer uciok")
            self._apply_options()
            if not self._wait_isready(timeout=10.0):
                log.warning("UCI engine not ready after isready")
            self.available = True
            return True

    def stop_process(self) -> None:
        with self._lock:
            if self._proc is None:
                return
            try:
                self.send("quit")
            except Exception:  # pragma: no cover
                pass
            try:
                self._proc.wait(timeout=2.0)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
            self.available = False

    def close(self) -> None:
        self.stop_process()

    # -------------------------------------------------------------- transport
    def send(self, command: str) -> None:
        with self._lock:
            if self._proc is None or self._proc.stdin is None:
                raise RuntimeError("UCI engine is not running")
            log.debug("UCI >> %s", command)
            self._proc.stdin.write((command + "\n").encode("utf-8"))
            self._proc.stdin.flush()

    def _read_loop(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        buffer = ""
        stream = proc.stdout
        while True:
            try:
                chunk = stream.read(4096)
            except Exception:
                break
            if not chunk:
                break
            if isinstance(chunk, bytes):
                buffer += chunk.decode("utf-8", errors="replace")
            else:
                buffer += chunk
            while "\n" in buffer:
                raw_line, buffer = buffer.split("\n", 1)
                line = raw_line.strip()
                if not line:
                    continue
                log.debug("UCI << %s", line)
                self._handle_line(line)
        if buffer.strip():
            self._handle_line(buffer.strip())
        # Process ended
        self._lines.put("__EOF__")
        self._bestmove_event.set()

    def _handle_line(self, line: str) -> None:
        with self._recent_lock:
            self._recent.append(line)
            if len(self._recent) > 4000:
                del self._recent[:2000]
        if line.strip() == "uciok":
            self._uciok_event.set()
        if line.startswith("info "):
            info = parse_info_line(line)
            if info.pv or info.string:
                cb = self._info_callback
                if cb is not None:
                    try:
                        cb(info)
                    except Exception:  # pragma: no cover
                        log.exception("UCI info callback failed")
        elif line.startswith("bestmove"):
            self._last_bestmove = line.split()[1] if len(line.split()) > 1 else None
            self._bestmove_event.set()

    def _wait_for(self, token: str, timeout: float) -> bool:
        if token == "uciok":
            return self._uciok_event.wait(timeout)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if any(l.strip().startswith(token) for l in self._recent[-200:]):
                return True
            time.sleep(0.02)
        return False

    def _wait_isready(self, timeout: float) -> bool:
        before = sum(1 for l in self._recent if l.strip() == "readyok")
        self.send("isready")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if sum(1 for l in self._recent if l.strip() == "readyok") > before:
                return True
            time.sleep(0.02)
        return False

    def _apply_options(self) -> None:
        for key, value in self._options.items():
            try:
                self.send(f"setoption name {key} value {value}")
            except Exception:  # pragma: no cover
                pass

    def configure(
        self,
        hash_mb: int | None = None,
        threads: int | None = None,
        multipv: int | None = None,
        elo: int | None = None,
        limit_strength: bool | None = None,
        skill_level: int | None = None,
    ) -> None:
        if hash_mb is not None:
            self.send(f"setoption name Hash value {int(hash_mb)}")
        if threads is not None:
            self.send(f"setoption name Threads value {int(threads)}")
        if multipv is not None:
            self.send(f"setoption name MultiPV value {int(multipv)}")
        if elo is not None and elo > 0:
            self.send("setoption name UCI_LimitStrength value true")
            self.send(f"setoption name UCI_Elo value {int(elo)}")
        elif limit_strength is False:
            self.send("setoption name UCI_LimitStrength value false")
        if skill_level is not None:
            self.send(f"setoption name Skill Level value {int(skill_level)}")

    def new_game(self) -> None:
        if self.available:
            self.send("ucinewgame")

    # --------------------------------------------------------------- analysis
    def analyse(
        self,
        state: GameState,
        depth: int | None = None,
        time_ms: int | None = None,
        nodes: int | None = None,
        multipv: int = 3,
    ) -> list[EngineLine]:
        """Synchronous analysis used by background workers and tests."""
        lines, _ = self.analyse_sync(state, depth, time_ms, nodes, multipv)
        return lines

    def analyse_sync(
        self,
        state: GameState,
        depth: int | None = None,
        time_ms: int | None = None,
        nodes: int | None = None,
        multipv: int = 3,
        callback: Callable[[UCIInfo], None] | None = None,
    ) -> tuple[list[EngineLine], str | None]:
        with self._lock:
            self.configure(multipv=multipv)
            self._info_callback = callback
            self._last_infos = []
            self._bestmove_event.clear()
            self._last_bestmove = None
            self._recent = []
            self.send("position fen " + state.fen)
            go_parts = ["go"]
            if depth:
                go_parts += ["depth", str(int(depth))]
            if time_ms:
                go_parts += ["movetime", str(int(time_ms))]
            if nodes:
                go_parts += ["nodes", str(int(nodes))]
            if len(go_parts) == 1:
                go_parts += ["movetime", "1500"]
            started = time.perf_counter()
            self.send(" ".join(go_parts))
            wait_timeout = (time_ms / 1000.0 + 15.0) if time_ms else 60.0
            finished = self._bestmove_event.wait(timeout=wait_timeout)
            if not finished:
                try:
                    self.send("stop")
                except Exception:
                    pass
                self._bestmove_event.wait(timeout=5.0)
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            with self._recent_lock:
                recorded = list(self._recent)
            infos = []
            for raw in recorded:
                if raw.startswith("info "):
                    parsed = parse_info_line(raw)
                    if parsed.pv:
                        infos.append(parsed)
            latest_by_pv: dict[int, UCIInfo] = {}
            for info in infos:
                idx = info.multipv
                prev = latest_by_pv.get(idx)
                if prev is None or (info.depth, len(info.pv)) >= (prev.depth, len(prev.pv)):
                    latest_by_pv[idx] = info
            engine_lines: list[EngineLine] = []
            turn = state.turn_color
            for idx in sorted(latest_by_pv):
                el = latest_by_pv[idx].to_engine_line(turn)
                if not el.time_ms:
                    el.time_ms = elapsed_ms
                if el.pv:
                    engine_lines.append(el)
            self._info_callback = None
            return engine_lines, self._last_bestmove

    def analyse_async(
        self,
        state: GameState,
        depth: int | None = None,
        time_ms: int | None = None,
        nodes: int | None = None,
        multipv: int = 3,
        on_info: Callable[[UCIInfo], None] | None = None,
        on_done: Callable[[list[EngineLine], str | None], None] | None = None,
    ) -> None:
        """Run analysis on a worker thread; UI receives callbacks on that thread."""

        def worker() -> None:
            try:
                lines, best = self.analyse_sync(
                    state, depth, time_ms, nodes, multipv, on_info
                )
            except Exception as exc:  # pragma: no cover
                log.exception("UCI analysis failed")
                lines, best = [], None
            if on_done:
                on_done(lines, best)

        threading.Thread(target=worker, name="uci-worker", daemon=True).start()

    def stop(self) -> None:
        if self.available and self._proc and self._proc.poll() is None:
            try:
                self.send("stop")
            except Exception:
                pass

    def ponderhit(self) -> None:
        if self.available:
            self.send("ponderhit")
