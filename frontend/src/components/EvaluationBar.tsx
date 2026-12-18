import type { EvaluationBreakdown } from "@/types";

interface EvaluationBarProps {
  evaluation: EvaluationBreakdown | null;
  sideToMove: string;
  mate: number | null;
}

export function EvaluationBar({
  evaluation,
  sideToMove,
  mate,
}: EvaluationBarProps) {
  const cp = evaluation?.white_cp ?? 0;

  // Clamp centipawns for display (-1000 to +1000 maps to 0-100%)
  const clamped = Math.max(-1000, Math.min(1000, cp));
  const whitePct = ((clamped + 1000) / 2000) * 100;

  let label = "";
  if (mate !== null) {
    label = mate > 0 ? `#${mate}` : `#-${Math.abs(mate)}`;
  } else {
    label = (cp / 100).toFixed(2);
  }

  const sidePrefix = sideToMove === "black" ? "-" : "";
  const displayLabel = mate !== null ? label : `${sidePrefix}${(cp / 100).toFixed(2)}`;

  return (
    <div
      style={{
        width: 24,
        height: 240,
        borderRadius: 6,
        background: "#334155",
        border: "1px solid #475569",
        position: "relative",
        overflow: "hidden",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
      }}
    >
      <div
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          right: 0,
          bottom: `${100 - whitePct}%`,
          background: cp >= 0 ? "#fbbf24" : "#60a5fa",
          transition: "height 0.15s ease",
        }}
      />
      <div
        style={{
          position: "absolute",
          bottom: 0,
          left: 0,
          right: 0,
          top: `${whitePct}%`,
          background: cp < 0 ? "#78350f" : "#1e3a8a",
          transition: "height 0.15s ease",
        }}
      />
      <div
        style={{
          position: "absolute",
          top: `calc(${whitePct}% - 6px)`,
          left: 0,
          right: 0,
          height: 12,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          pointerEvents: "none",
        }}
      >
        <div
          style={{
            width: 0,
            height: 0,
            borderLeft: "6px solid transparent",
            borderRight: "6px solid transparent",
            borderTop: cp >= 0 ? "6px solid #fbbf24" : "6px solid #60a5fa",
          }}
        />
      </div>
      <div
        style={{
          position: "absolute",
          bottom: 4,
          left: 0,
          right: 0,
          fontSize: 10,
          fontWeight: 600,
          color: "#94a3b8",
          textAlign: "center",
          textShadow: "0 1px 2px rgba(0,0,0,0.8)",
        }}
      >
        {displayLabel}
      </div>
    </div>
  );
}

export type { EvaluationBarProps };
