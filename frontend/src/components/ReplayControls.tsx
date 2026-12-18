interface ReplayControlsProps {
  onFirst: () => void;
  onPrevious: () => void;
  onNext: () => void;
  onLast: () => void;
  onToggleAutoplay: () => void;
  onSeek: (ply: number) => void;
  isPlaying: boolean;
  currentPly: number;
  totalPlies: number;
  speed?: number;
  onSpeedChange?: (speed: number) => void;
}

export function ReplayControls({
  onFirst, onPrevious, onNext, onLast, onToggleAutoplay, onSeek,
  isPlaying, currentPly, totalPlies, speed = 900, onSpeedChange,
}: ReplayControlsProps) {
  const disabled = totalPlies <= 0;
  return (
    <div>
      <div className="replay-controls" role="group" aria-label="Replay controls">
        <button className="tool-button" onClick={onFirst} disabled={disabled || currentPly <= 0} title="First position">⏮</button>
        <button className="tool-button" onClick={onPrevious} disabled={disabled || currentPly <= 0} title="Previous move">◀</button>
        <button className="tool-button" onClick={onToggleAutoplay} disabled={disabled} title={isPlaying ? "Pause replay" : "Play replay"} style={{ color: isPlaying ? "#d4af37" : undefined }}>
          {isPlaying ? "⏸" : "▶"}
        </button>
        <button className="tool-button" onClick={onNext} disabled={disabled || currentPly >= totalPlies} title="Next move">▶</button>
        <button className="tool-button" onClick={onLast} disabled={disabled || currentPly >= totalPlies} title="Last position">⏭</button>
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <input
          className="replay-progress"
          type="range"
          min={0}
          max={Math.max(totalPlies, 1)}
          value={currentPly}
          onChange={(e) => onSeek(Number(e.target.value))}
          disabled={disabled}
          aria-label="Replay position"
        />
        <span style={{ minWidth: 38, textAlign: "right", color: "var(--gm-text-muted)", fontSize: 9, fontVariantNumeric: "tabular-nums" }}>
          {currentPly}/{totalPlies}
        </span>
      </div>
      {onSpeedChange && (
        <div className="chips" style={{ marginTop: 8 }}>
          {[1400, 900, 450].map((value) => (
            <button type="button" key={value} className={`chip ${speed === value ? "active" : ""}`} onClick={() => onSpeedChange(value)}>
              {value === 1400 ? "Slow" : value === 900 ? "Normal" : "Fast"}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export type { ReplayControlsProps };
