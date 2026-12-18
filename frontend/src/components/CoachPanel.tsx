import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/api";
import type { AnalysisResult, MoveAnalysis } from "@/types";
import { classificationColor } from "@/components/MoveList";

interface CoachPanelProps {
  fen: string | null;
  analysis: AnalysisResult | null;
  moves: MoveAnalysis[];
  selectedPly?: number | null;
  enabled: boolean;
  showCandidates: boolean;
}

const QUICK_QUESTIONS = [
  "Explain the position",
  "Why is that the best move?",
  "Explain the opening",
  "What should I study?",
  "Detect my weaknesses",
];

export function CoachPanel({ fen, analysis, moves, selectedPly, enabled, showCandidates }: CoachPanelProps) {
  const [hint, setHint] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [level, setLevel] = useState(1);
  const [question, setQuestion] = useState("");
  const [askLoading, setAskLoading] = useState(false);
  // Guards against a slow answer for an old position overwriting a new one.
  const requestRef = useRef(0);

  const getHint = useCallback(async (nextLevel: number) => {
    if (!fen) return;
    const requestId = ++requestRef.current;
    setLevel(nextLevel);
    setLoading(true);
    try {
      const response = await api.coachHint(fen, nextLevel) as { hint?: string };
      if (requestId !== requestRef.current) return;
      setHint(response.hint || "No coaching hint is available for this position.");
    } catch {
      if (requestId !== requestRef.current) return;
      setHint("The coach is unavailable. Make sure the local chess service is running.");
    } finally {
      if (requestId === requestRef.current) setLoading(false);
    }
  }, [fen]);

  const ask = useCallback(async (text: string) => {
    const clean = text.trim();
    if (!clean) return;
    const requestId = ++requestRef.current;
    setQuestion(clean);
    setAskLoading(true);
    try {
      const response = await api.coachAsk(clean, fen, 9) as { hint?: string };
      if (requestId !== requestRef.current) return;
      setHint(response.hint || "No coach answer was returned.");
    } catch {
      if (requestId !== requestRef.current) return;
      setHint("The coach could not answer while the local chess service is offline.");
    } finally {
      if (requestId === requestRef.current) setAskLoading(false);
    }
  }, [fen]);

  // A new position clears the previous answer — the coach stays silent until
  // the player explicitly asks again.
  useEffect(() => {
    requestRef.current += 1;
    setHint(null);
    setLoading(false);
    setAskLoading(false);
  }, [fen, enabled]);

  const reviewedMove = selectedPly != null
    ? moves.find((move) => move.ply === selectedPly) ?? moves[moves.length - 1]
    : moves[moves.length - 1];
  const bestLine = analysis?.lines?.[0];
  const threats = analysis?.threats;

  if (!enabled) {
    return (
      <div className="dock-empty">
        Coaching is turned off in Settings. Turn it on to explain positions, review mistakes and suggest candidate moves.
      </div>
    );
  }

  return (
    <div className="dock-scroll">
      <div className="dock-section">
        <div className="dock-label"><span>Ask the coach</span><span>5 detail levels</span></div>
        <div className="chips" style={{ marginBottom: 8 }}>
          {[1, 2, 3, 4, 5].map((value) => (
            <button
              type="button"
              key={value}
              className={`chip ${level === value ? "active" : ""}`}
              disabled={loading}
              onClick={() => getHint(value)}
            >
              Level {value}
            </button>
          ))}
        </div>
        <form
          className="coach-form"
          onSubmit={(event) => { event.preventDefault(); ask(question); }}
        >
          <input
            className="field"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="Ask about this position…"
            aria-label="Ask the coach"
          />
          <button type="submit" className="gold-button" disabled={!question.trim() || askLoading}>Ask</button>
        </form>
        <div className="chips" style={{ margin: "7px 0" }}>
          {QUICK_QUESTIONS.map((item) => (
            <button type="button" key={item} className="chip" onClick={() => ask(item)}>{item}</button>
          ))}
        </div>
        <div className="coach-answer">
          {!fen
            ? "Open a live game or replay position to receive coaching."
            : loading || askLoading
              ? "Studying the position…"
              : hint || "Choose a detail level or ask a question. The coach stays silent during play unless you request help."}
        </div>
      </div>

      {showCandidates && (
        <div className="dock-section">
          <div className="dock-label"><span>Candidate moves</span></div>
          {analysis?.lines?.length ? analysis.lines.slice(0, 3).map((line) => (
            <div className="info-card" key={line.multipv}>
              <h4>
                {line.bestMove ?? "Best move available"}
                {line.mate != null ? ` — mate in ${Math.abs(line.mate)}` : ""}
              </h4>
              <p>{(line.pv ?? []).join(" ") || "No principal variation was returned."}</p>
            </div>
          )) : <div className="dock-empty">Open Analysis to calculate candidate moves.</div>}
        </div>
      )}

      {reviewedMove && (
        <div className="dock-section">
          <div className="dock-label"><span>Last reviewed move</span><span>Move {Math.ceil(reviewedMove.ply / 2)}</span></div>
          <div className="info-card">
            <h4>
              {reviewedMove.move_san} <span style={{ color: classificationColor(reviewedMove.classification), fontSize: 9, marginLeft: 4 }}>{reviewedMove.classification}</span>
            </h4>
            <p>{reviewedMove.comment || "No review note was returned for this move."}</p>
            {reviewedMove.best_move_san && reviewedMove.best_move_san !== reviewedMove.move_san && (
              <p style={{ marginTop: 5, color: "var(--gm-primary)" }}>Stronger was {reviewedMove.best_move_san}</p>
            )}
          </div>
        </div>
      )}

      {(threats?.threats?.length || analysis?.motifs?.length) && (
        <div className="dock-section">
          <div className="dock-label"><span>Position cues</span></div>
          {analysis?.motifs?.slice(0, 3).map((motif, index) => (
            <div className="info-card" key={`${motif.name}-${index}`}>
              <h4>{motif.name}</h4><p>{motif.description}</p>
            </div>
          ))}
          {threats?.threats?.slice(0, 3).map((threat, index) => (
            <div className="info-card" key={`threat-${index}`}><p>{threat}</p></div>
          ))}
        </div>
      )}

      {bestLine && (
        <div className="dock-note" style={{ color: "var(--gm-text-muted)", fontSize: 9 }}>
          Grandmaster line to consider: {(bestLine.pv ?? []).join(" ")}
        </div>
      )}
    </div>
  );
}

export type { CoachPanelProps };
