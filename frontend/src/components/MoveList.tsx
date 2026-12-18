import { useEffect, useMemo, useRef } from "react";
import type { MoveAnalysis } from "@/types";

interface MoveListProps {
  moves: MoveAnalysis[];
  onMoveClick: (ply: number) => void;
  selectedPly: number | null;
  maxHeight?: number;
  compact?: boolean;
}

const classificationColor = (c: string): string => {
  switch (c) {
    case "Brilliant": return "#58cf89";
    case "Great": return "#45b97c";
    case "Best": return "#d4af37";
    case "Excellent": return "#88b76c";
    case "Book": return "#b88a61";
    case "Inaccuracy": return "#e4a747";
    case "Mistake": return "#e77c45";
    case "Blunder": return "#e15d55";
    default: return "#747c87";
  }
};

export function MoveList({ moves, onMoveClick, selectedPly, maxHeight, compact = false }: MoveListProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const rows = useMemo(() => {
    const result: { number: number; white?: MoveAnalysis; black?: MoveAnalysis }[] = [];
    for (let i = 0; i < moves.length; i += 2) {
      result.push({ number: Math.floor(i / 2) + 1, white: moves[i], black: moves[i + 1] });
    }
    return result;
  }, [moves]);

  useEffect(() => {
    if (selectedPly == null || !scrollRef.current) return;
    const active = scrollRef.current.querySelector("[data-active='true']") as HTMLElement | null;
    active?.scrollIntoView({ block: "nearest" });
  }, [selectedPly, moves.length]);

  if (moves.length === 0) {
    return (
      <div className="dock-empty" style={{ padding: compact ? "12px 4px" : "22px 10px" }}>
        No moves yet. Make a move on the board to begin the score sheet.
      </div>
    );
  }

  return (
    <div ref={scrollRef} style={{ maxHeight, overflowY: "auto", paddingRight: 2 }} aria-label="Move history">
      {rows.map((row) => (
        <div className="move-row" key={row.number}>
          <span className="move-number">{row.number}.</span>
          {(["white", "black"] as const).map((side) => {
            const move = row[side];
            if (!move) return <span key={side} />;
            const active = selectedPly === move.ply || (selectedPly == null && move === moves[moves.length - 1]);
            return (
              <button
                type="button"
                key={side}
                className={`move-san ${active ? "active" : ""}`}
                data-active={selectedPly === move.ply}
                onClick={() => onMoveClick(move.ply)}
                title={move.comment || `${move.move_san} — click to inspect`}
              >
                {move.move_san}
                {!compact && move.classification && move.classification !== "Good" && (
                  <span className="review-tag" style={{ color: selectedPly === move.ply ? "inherit" : classificationColor(move.classification) }}>
                    {move.classification.slice(0, 3)}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      ))}
    </div>
  );
}

export { classificationColor };
export type { MoveListProps };
