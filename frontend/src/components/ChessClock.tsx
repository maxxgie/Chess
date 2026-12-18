interface ClockPillProps {
  side: "white" | "black";
  milliseconds: number;
  incrementMs?: number;
  delayMs?: number;
  active: boolean;
  running: boolean;
  enabled: boolean;
  style?: "classic" | "digital";
}

export function ChessClock({ side, milliseconds, incrementMs = 0, delayMs = 0, active, running, enabled, style = "classic" }: ClockPillProps) {
  const seconds = Math.max(0, milliseconds / 1000);
  const low = enabled && seconds <= 30;
  const label = enabled ? formatClock(milliseconds) : "Untimed";

  return (
    <div
      className={[
        "clock-pill",
        style === "digital" ? "digital" : "",
        active ? "active" : "",
        low ? "low" : "",
      ].filter(Boolean).join(" ")}
      aria-label={`${side} clock ${label}`}
      title={!enabled ? "Untimed game" : active && running ? "Clock running" : "Clock paused"}
    >
      <span className="clock-time">{label}</span>
      {enabled && incrementMs > 0 && <span className="clock-increment">+{Math.round(incrementMs / 1000)}s</span>}
      {enabled && delayMs > 0 && <span className="clock-increment">{Math.round(delayMs / 1000)}d</span>}
    </div>
  );
}

export function formatClock(ms: number): string {
  const totalTenths = Math.max(0, Math.ceil(ms / 100));
  const tenths = totalTenths % 10;
  const totalSeconds = Math.floor(totalTenths / 10);
  const seconds = totalSeconds % 60;
  const minutes = Math.floor(totalSeconds / 60);
  if (minutes >= 10) return `${minutes}:${seconds.toString().padStart(2, "0")}`;
  if (totalSeconds < 20) return `${minutes}:${seconds.toString().padStart(2, "0")}.${tenths}`;
  return `${minutes}:${seconds.toString().padStart(2, "0")}`;
}

export type { ClockPillProps };
