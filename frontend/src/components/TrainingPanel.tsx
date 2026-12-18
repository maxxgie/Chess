import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/api";

export interface Puzzle {
  id: string;
  fen: string;
  solution: string[];
  theme: string;
  rating: number;
  description: string;
}

interface TrainingPanelProps {
  active: boolean;
  currentPuzzle?: Puzzle | null;
  puzzleFeedback?: string | null;
  puzzleSolved?: boolean;
  onStartPuzzle?: (puzzle: Puzzle) => void;
  onStopPuzzle?: () => void;
  onPuzzleSolved?: (puzzle: Puzzle) => void;
}

export function TrainingPanel({
  active, currentPuzzle, puzzleFeedback, puzzleSolved, onStartPuzzle, onStopPuzzle, onPuzzleSolved,
}: TrainingPanelProps) {
  const [puzzles, setPuzzles] = useState<Puzzle[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [index, setIndex] = useState(0);
  const [solutionVisible, setSolutionVisible] = useState(false);
  const [stats, setStats] = useState<{ total?: number; correct?: number; accuracy?: number } | null>(null);

  const loadPuzzles = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await api.trainingPuzzles(20);
      const list = Array.isArray(response) ? response as Puzzle[] : (response as { puzzles?: Puzzle[] }).puzzles ?? [];
      setPuzzles(list);
      setIndex(0);
    } catch {
      setError("Training puzzles are unavailable while the local chess service is offline.");
      setPuzzles([]);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadStats = useCallback(async () => {
    try {
      const result = await api.statistics() as { training?: { total?: number; correct?: number; accuracy?: number } };
      setStats(result.training ?? null);
    } catch { /* stats are optional */ }
  }, []);

  useEffect(() => {
    if (active && puzzles.length === 0 && !loading) loadPuzzles();
    if (active) loadStats();
  }, [active, puzzles.length, loading, loadPuzzles, loadStats]);

  const puzzle = currentPuzzle ?? puzzles[index];
  const solutionSan = puzzle?.solution?.join(" → ") ?? "";
  const activeIndex = puzzle ? Math.max(0, puzzles.findIndex((item) => item.id === puzzle.id)) : index;

  const selectPuzzle = (nextIndex: number) => {
    setIndex(nextIndex);
    setSolutionVisible(false);
    if (puzzles[nextIndex]) onStartPuzzle?.(puzzles[nextIndex]);
  };

  const retryLoad = () => { setPuzzles([]); loadPuzzles(); };

  const solved = Boolean(currentPuzzle && puzzleSolved);
  const solvedRef = useRef<string | null>(null);
  const onSolvedRef = useRef(onPuzzleSolved);
  onSolvedRef.current = onPuzzleSolved;
  useEffect(() => {
    if (solved && currentPuzzle && solvedRef.current !== currentPuzzle.id) {
      solvedRef.current = currentPuzzle.id;
      onSolvedRef.current?.(currentPuzzle);
      loadStats();
    }
    if (!solved) solvedRef.current = null;
  }, [solved, currentPuzzle, loadStats]);

  return (
    <div className="dock-scroll">
      <div className="dock-section">
        <div className="dock-label"><span>Tactics library</span><span>{puzzles.length} positions</span></div>
        <div className="info-card">
          <p>Puzzles load onto the real board. Find the forcing continuation, then reveal the solution if you need a nudge.</p>
        </div>
        {loading && <div className="dock-empty">Loading puzzles…</div>}
        {error && (
          <div className="dock-empty" style={{ color: "#df7068" }}>
            {error}
            <button type="button" className="soft-button" style={{ marginTop: 8, width: "100%" }} onClick={retryLoad}>Retry</button>
          </div>
        )}
        {puzzle && (
          <>
            <div className="info-card" style={{ marginTop: 8 }}>
              <h4>{puzzle.theme}</h4>
              <p>{puzzle.description}</p>
              <div style={{ display: "flex", gap: 6, marginTop: 8, flexWrap: "wrap" }}>
                <span className="chip">{puzzle.rating} Elo</span>
                <span className="chip">Puzzle {activeIndex + 1} of {puzzles.length}</span>
                {solved && <span className="chip active">Solved</span>}
              </div>
            </div>
            {puzzleFeedback && (
              <div className="pv-line" style={{ marginTop: 7, color: solved ? "#6fd18f" : "var(--gm-primary)" }}>
                {puzzleFeedback}
              </div>
            )}
            <div className="button-row" style={{ marginTop: 8 }}>
              <button type="button" className="gold-button" onClick={() => selectPuzzle(activeIndex)}>
                {currentPuzzle ? "Restart puzzle" : "Load position"}
              </button>
              <button type="button" className="soft-button" onClick={() => selectPuzzle((activeIndex + 1) % puzzles.length)}>Next</button>
            </div>
            <button type="button" className="soft-button" style={{ width: "100%", marginTop: 6 }} onClick={() => setSolutionVisible((value) => !value)}>
              {solutionVisible ? "Hide solution" : "Reveal solution"}
            </button>
            {solutionVisible && (
              <div className="pv-line" style={{ marginTop: 7, color: "var(--gm-primary)" }}>
                {solutionSan}
              </div>
            )}
          </>
        )}
      </div>

      {stats && (stats.total ?? 0) > 0 && (
        <div className="dock-section">
          <div className="dock-label"><span>Training history</span></div>
          <div className="mini-grid">
            <div className="metric-tile"><strong>{stats.total}</strong><span>Puzzles attempted</span></div>
            <div className="metric-tile"><strong>{(stats.accuracy ?? 0).toFixed(0)}%</strong><span>Accuracy</span></div>
          </div>
        </div>
      )}

      <div className="dock-section">
        <div className="dock-label"><span>Drills</span></div>
        <div className="info-card"><h4>Calculation focus</h4><p>Before moving, identify checks, captures and threats for both sides.</p></div>
        <div className="info-card"><h4>Endgame focus</h4><p>Activate the king and improve your worst-placed piece before rushing pawns.</p></div>
      </div>

      {puzzle && (
        <button type="button" className="soft-button" style={{ width: "100%" }} onClick={onStopPuzzle}>
          Return to live game
        </button>
      )}
    </div>
  );
}

export type { TrainingPanelProps };
