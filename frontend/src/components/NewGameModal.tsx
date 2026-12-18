import { useState } from "react";

export interface NewGameOptions {
  mode: "engine" | "human";
  playAs: "white" | "black";
  preset: string;
  clock_minutes: number;
  increment_seconds: number;
  delay_seconds: number;
  enable_clock: boolean;
  engine_elo: number;
  engine_depth: number;
}

interface NewGameModalProps {
  open: boolean;
  defaultPlayAs?: "white" | "black";
  onClose: () => void;
  onStart: (options: NewGameOptions) => void;
}

const PRESETS = [
  { id: "bullet", label: "Bullet 1+0", minutes: 1, increment: 0 },
  { id: "blitz3", label: "Blitz 3+2", minutes: 3, increment: 2 },
  { id: "blitz5", label: "Blitz 5+0", minutes: 5, increment: 0 },
  { id: "rapid", label: "Rapid 10+5", minutes: 10, increment: 5 },
  { id: "classical", label: "Classical 30+0", minutes: 30, increment: 0 },
  { id: "custom", label: "Custom", minutes: 15, increment: 0 },
  { id: "untimed", label: "Untimed", minutes: 0, increment: 0 },
];

const LEVELS = [
  { elo: 1200, depth: 4, label: "Club · 1200" },
  { elo: 1600, depth: 6, label: "Expert · 1600" },
  { elo: 2000, depth: 8, label: "Master · 2000" },
  { elo: 2400, depth: 10, label: "Grandmaster · 2400" },
];

export function NewGameModal({ open, defaultPlayAs = "white", onClose, onStart }: NewGameModalProps) {
  const [mode, setMode] = useState<"engine" | "human">("engine");
  const [playAs, setPlayAs] = useState<"white" | "black">(defaultPlayAs);
  const [preset, setPreset] = useState("rapid");
  const [minutes, setMinutes] = useState(10);
  const [increment, setIncrement] = useState(5);
  const [delay, setDelay] = useState(0);
  const [level, setLevel] = useState(1);

  if (!open) return null;

  const choosePreset = (id: string) => {
    setPreset(id);
    const found = PRESETS.find((item) => item.id === id);
    if (found) {
      setMinutes(found.minutes);
      setIncrement(found.increment);
      if (id !== "custom") setDelay(0);
    }
  };

  const untimed = preset === "untimed" || minutes <= 0;
  const chosenLevel = LEVELS[Math.min(level, LEVELS.length - 1)];

  const start = () => {
    onStart({
      mode,
      playAs,
      preset,
      clock_minutes: untimed ? 0 : Math.max(0.25, minutes),
      increment_seconds: untimed ? 0 : Math.max(0, increment),
      delay_seconds: untimed ? 0 : Math.max(0, delay),
      enable_clock: !untimed,
      engine_elo: chosenLevel.elo,
      engine_depth: chosenLevel.depth,
    });
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="New game" onClick={onClose}>
      <div className="new-game-modal" onClick={(event) => event.stopPropagation()}>
        <div className="modal-header">
          <div>
            <div className="dock-title">New game</div>
            <div className="dock-kicker">Choose opponent and time control</div>
          </div>
          <button type="button" className="icon-button dock-close" onClick={onClose} aria-label="Close">×</button>
        </div>

        <div className="modal-body">
          <div className="setting-block">
            <span className="setting-label">Opponent</span>
            <div className="chips">
              <button type="button" className={`chip ${mode === "engine" ? "active" : ""}`} onClick={() => setMode("engine")}>Engine</button>
              <button type="button" className={`chip ${mode === "human" ? "active" : ""}`} onClick={() => setMode("human")}>Human vs Human</button>
            </div>
          </div>

          {mode === "engine" && (
            <>
              <div className="setting-block">
                <span className="setting-label">Play as</span>
                <div className="chips">
                  <button type="button" className={`chip ${playAs === "white" ? "active" : ""}`} onClick={() => setPlayAs("white")}>White</button>
                  <button type="button" className={`chip ${playAs === "black" ? "active" : ""}`} onClick={() => setPlayAs("black")}>Black</button>
                </div>
              </div>
              <div className="setting-block">
                <span className="setting-label">Opponent strength</span>
                <div className="chips">
                  {LEVELS.map((item, index) => (
                    <button type="button" key={item.elo} className={`chip ${level === index ? "active" : ""}`} onClick={() => setLevel(index)}>
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>
            </>
          )}

          <div className="setting-block">
            <span className="setting-label">Time control</span>
            <div className="chips" style={{ marginBottom: 8 }}>
              {PRESETS.map((item) => (
                <button type="button" key={item.id} className={`chip ${preset === item.id ? "active" : ""}`} onClick={() => choosePreset(item.id)}>
                  {item.label}
                </button>
              ))}
            </div>
            {preset === "custom" && !untimed && (
              <div className="time-fields">
                <label className="setting-label">
                  Minutes
                  <input className="field" type="number" min={0.25} step={0.5} value={minutes} onChange={(e) => setMinutes(Number(e.target.value))} />
                </label>
                <label className="setting-label">
                  Increment (s)
                  <input className="field" type="number" min={0} step={1} value={increment} onChange={(e) => setIncrement(Number(e.target.value))} />
                </label>
                <label className="setting-label">
                  Delay (s)
                  <input className="field" type="number" min={0} step={1} value={delay} onChange={(e) => setDelay(Number(e.target.value))} />
                </label>
              </div>
            )}
            {!untimed && preset !== "custom" && (
              <p className="dock-note" style={{ color: "var(--gm-text-muted)", fontSize: 10 }}>
                {minutes} minutes + {increment} seconds increment{delay ? ` · ${delay}s delay` : ""}
              </p>
            )}
            {untimed && <p className="dock-note" style={{ color: "var(--gm-text-muted)", fontSize: 10 }}>No clock. Clocks are hidden and the game has no time forfeit.</p>}
          </div>
        </div>

        <div className="modal-footer">
          <button type="button" className="soft-button" onClick={onClose}>Cancel</button>
          <button type="button" className="gold-button" onClick={start}>Start game</button>
        </div>
      </div>
    </div>
  );
}
