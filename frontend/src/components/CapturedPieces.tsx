import type { MoveAnalysis } from "@/types";
import { ChessPiece } from "@/components/ChessPiece";

const VALUES: Record<string, number> = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };

export function getCapturedPieces(moves: MoveAnalysis[]) {
  const whiteCaptured: { symbol: string; ply: number }[] = [];
  const blackCaptured: { symbol: string; ply: number }[] = [];
  let whiteValue = 0;
  let blackValue = 0;

  for (const move of moves) {
    if (!move.captured) continue;
    if (move.side === "white") {
      whiteCaptured.push({ symbol: move.captured, ply: move.ply });
      whiteValue += VALUES[move.captured.toLowerCase()] ?? 0;
    } else {
      blackCaptured.push({ symbol: move.captured, ply: move.ply });
      blackValue += VALUES[move.captured.toLowerCase()] ?? 0;
    }
  }
  return { whiteCaptured, blackCaptured, whiteValue, blackValue };
}

export function CapturedPieces({ moves }: { moves: MoveAnalysis[] }) {
  const captured = getCapturedPieces(moves);
  return (
    <div className="mini-grid">
      {(["white", "black"] as const).map((side) => {
        const list = side === "white" ? captured.whiteCaptured : captured.blackCaptured;
        return (
          <div className="info-card" key={side}>
            <h4>{side === "white" ? "White captured" : "Black captured"}</h4>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 4, marginTop: 7 }}>
              {list.length ? list.map((p, i) => (
                <ChessPiece key={`${p.symbol}-${p.ply}-${i}`} symbol={p.symbol} alt={p.symbol} style={{ width: 23, height: 23 }} />
              )) : <span className="dock-note">No captures</span>}
            </div>
          </div>
        );
      })}
    </div>
  );
}
