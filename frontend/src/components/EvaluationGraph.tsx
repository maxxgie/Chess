import { useMemo } from "react";

interface EvaluationPoint {
  ply: number;
  cp: number | null;
  mate: number | null;
}

interface EvaluationGraphProps {
  evaluations: EvaluationPoint[];
  onSeek?: (ply: number) => void;
  currentPly?: number;
}

const CLAMP = 800;

export function EvaluationGraph({ evaluations, onSeek, currentPly }: EvaluationGraphProps) {
  const points = useMemo(() => {
    const source = evaluations.length ? evaluations : [{ ply: 0, cp: 0, mate: null }];
    return source.map((entry, index) => {
      const raw = entry.mate != null ? (entry.mate > 0 ? CLAMP : -CLAMP) : entry.cp ?? 0;
      const cp = Math.max(-CLAMP, Math.min(CLAMP, raw));
      const x = source.length > 1 ? (index / (source.length - 1)) * 100 : 50;
      const y = 50 - (cp / CLAMP) * 46;
      return { x, y, ply: entry.ply, cp, mate: entry.mate };
    });
  }, [evaluations]);

  const linePath = points.map((p, i) => `${i === 0 ? "M" : "L"}${p.x} ${p.y}`).join(" ");
  const areaPath = `${linePath} L100 100 L0 100 Z`;
  const activePoint = currentPly != null
    ? points.find((p) => p.ply === currentPly) ?? points[Math.min(points.length - 1, Math.max(0, currentPly - 1))]
    : points[points.length - 1];

  return (
    <div>
      <svg
        className="eval-graph"
        viewBox="0 0 100 100"
        preserveAspectRatio="none"
        role="img"
        aria-label="Evaluation graph"
        onClick={(e) => {
          if (!onSeek) return;
          const rect = e.currentTarget.getBoundingClientRect();
          const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
          const index = Math.round(ratio * (points.length - 1));
          onSeek(points[index].ply);
        }}
      >
        <defs>
          <linearGradient id="evalArea" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#d4af37" stopOpacity=".32" />
            <stop offset="100%" stopColor="#d4af37" stopOpacity="0" />
          </linearGradient>
        </defs>
        <line x1="0" y1="50" x2="100" y2="50" stroke="rgba(255,255,255,.12)" strokeWidth=".6" />
        <path d={areaPath} fill="url(#evalArea)" />
        <path d={linePath} fill="none" stroke="#d4af37" strokeWidth="1.5" vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
        {activePoint && (
          <line x1={activePoint.x} y1="0" x2={activePoint.x} y2="100" stroke="rgba(255,255,255,.28)" strokeWidth=".7" strokeDasharray="2 2" vectorEffect="non-scaling-stroke" />
        )}
      </svg>
      <div style={{ display: "flex", justifyContent: "space-between", marginTop: 4, color: "var(--gm-text-muted)", fontSize: 9 }}>
        <span>Start</span><span>Current {activePoint ? formatEval(activePoint.cp, activePoint.mate) : "0.00"}</span><span>Latest</span>
      </div>
    </div>
  );
}

function formatEval(cp: number, mate: number | null): string {
  if (mate != null) return `#${mate > 0 ? "" : "-"}${Math.abs(mate)}`;
  return `${cp >= 0 ? "+" : ""}${(cp / 100).toFixed(2)}`;
}

export type { EvaluationGraphProps, EvaluationPoint };
