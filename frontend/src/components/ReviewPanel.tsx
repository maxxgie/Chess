import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/api";
import type { GameReviewDTO, MoveAnalysis } from "@/types";
import { classificationColor } from "@/components/MoveList";

interface ReviewPanelProps {
  moves: string[];
  startFen?: string;
  onReviewReady?: (review: GameReviewDTO) => void;
  onSelectMove?: (ply: number) => void;
  selectedPly?: number | null;
}

export function ReviewPanel({ moves, startFen, onReviewReady, onSelectMove, selectedPly }: ReviewPanelProps) {
  const [review, setReview] = useState<GameReviewDTO | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const readyRef = useRef(onReviewReady);
  readyRef.current = onReviewReady;

  const reviewMoves = useCallback(async (line: string[], fen?: string, quiet = false) => {
    if (line.length === 0) return;
    if (!quiet) setLoading(true);
    setError(null);
    try {
      const result = await api.reviewGame(line, fen) as GameReviewDTO;
      setReview(result);
      readyRef.current?.(result);
    } catch {
      if (!quiet) setError("Game review could not run. Make sure the local chess service is available.");
    } finally {
      if (!quiet) setLoading(false);
    }
  }, []);

  const runReview = useCallback(() => reviewMoves(moves, startFen), [reviewMoves, moves, startFen]);

  // Re-running the review whenever the move list changes keeps the review
  // in sync with the live game (debounced so rapid moves don't queue searches).
  const moveKey = moves.join(" ");
  useEffect(() => {
    if (moves.length < 2) return;
    const timer = window.setTimeout(() => { void reviewMoves(moves, startFen, true); }, 450);
    return () => window.clearTimeout(timer);
  }, [moveKey, startFen, reviewMoves]);

  return (
    <div className="dock-scroll">
      <div className="dock-section">
        <div className="dock-label"><span>Game review</span><span>{moves.length} plies</span></div>
        <div className="info-card">
          <p>Classify every move, find blunders and missed opportunities, and calculate accuracy for both sides.</p>
        </div>
        <button
          type="button"
          className="gold-button"
          style={{ width: "100%", marginTop: 8 }}
          disabled={loading || moves.length === 0}
          onClick={runReview}
        >
          {loading ? "Reviewing game…" : "Review game"}
        </button>
        {error && <div className="dock-empty" style={{ color: "#df7068" }}>{error}</div>}
      </div>

      {review && (
        <>
          <div className="dock-section">
            <div className="dock-label"><span>Accuracy</span><span>{review.summary}</span></div>
            <div className="mini-grid">
              <div className="metric-tile"><strong>{review.accuracy_white.toFixed(1)}%</strong><span>White accuracy</span></div>
              <div className="metric-tile"><strong>{review.accuracy_black.toFixed(1)}%</strong><span>Black accuracy</span></div>
              <div className="metric-tile"><strong>{review.avg_cp_loss_white.toFixed(0)}</strong><span>White ACPL</span></div>
              <div className="metric-tile"><strong>{review.avg_cp_loss_black.toFixed(0)}</strong><span>Black ACPL</span></div>
            </div>
          </div>

          <div className="dock-section">
            <div className="dock-label"><span>Critical moments</span></div>
            {review.moves.filter((move) => ["Blunder", "Mistake", "Missed Win", "Missed Mate", "Brilliant"].includes(move.classification)).slice(0, 8).map((move) => (
              <button
                type="button"
                key={move.ply}
                className={`game-row ${selectedPly === move.ply ? "selected-row" : ""}`}
                onClick={() => onSelectMove?.(move.ply)}
              >
                <strong>
                  Move {Math.ceil(move.ply / 2)} · {move.move_san}
                  <span style={{ color: classificationColor(move.classification), marginLeft: 6, fontSize: 9 }}>{move.classification}</span>
                </strong>
                <span>{move.comment || `Evaluation ${move.eval_after_cp != null ? (move.eval_after_cp / 100).toFixed(2) : "—"}`}</span>
              </button>
            ))}
            {review.moves.filter((move) => ["Blunder", "Mistake", "Missed Win", "Missed Mate", "Brilliant"].includes(move.classification)).length === 0 && (
              <div className="dock-empty">No major errors were found in this game.</div>
            )}
          </div>
        </>
      )}

      {!review && moves.length === 0 && (
        <div className="dock-empty">Review a completed or current game to see blunders, missed opportunities and accuracy.</div>
      )}
    </div>
  );
}

export function reviewMovesToAnalysis(review: GameReviewDTO | null): MoveAnalysis[] {
  if (!review) return [];
  return review.moves.map((move) => ({
    ply: move.ply,
    move_uci: move.move_uci,
    move_san: move.move_san,
    side: move.side,
    classification: move.classification,
    cp_loss: move.cp_loss,
    eval_before_cp: move.eval_before_cp,
    eval_after_cp: move.eval_after_cp,
    best_move_uci: move.best_move_uci,
    best_move_san: move.best_move_san,
    comment: move.comment,
    motifs: move.motifs,
    phase: move.phase,
    accuracy: move.accuracy,
  }));
}

export type { ReviewPanelProps };
