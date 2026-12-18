import type { AppSettings, AppTheme, Theme } from "@/types";

export interface BoardThemeOption {
  id: string;
  label: string;
  light: string;
  dark: string;
}

interface SettingsProps {
  themeConfig: AppTheme;
  onThemeChange: (theme: string) => void;
  settings: AppSettings;
  onSettingsChange: (patch: Partial<AppSettings>) => void;
  boardThemes: BoardThemeOption[];
}

function Toggle({ label, description, checked, onChange }: {
  label: string; description: string; checked: boolean; onChange: (value: boolean) => void;
}) {
  return (
    <button
      type="button"
      className="soft-button"
      style={{ width: "100%", display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, textAlign: "left", marginBottom: 6 }}
      onClick={() => onChange(!checked)}
      aria-pressed={checked}
    >
      <span>
        <strong style={{ display: "block", fontSize: 10, color: "var(--gm-text)" }}>{label}</strong>
        <span style={{ display: "block", marginTop: 2, fontSize: 9, color: "var(--gm-text-muted)", fontWeight: 500 }}>{description}</span>
      </span>
      <span style={{ color: checked ? "var(--gm-primary)" : "var(--gm-text-muted)", flexShrink: 0 }}>{checked ? "On" : "Off"}</span>
    </button>
  );
}

export function Settings({
  themeConfig, onThemeChange, settings, onSettingsChange, boardThemes,
}: SettingsProps) {
  const patch = (value: Partial<AppSettings>) => onSettingsChange(value);

  return (
    <div className="dock-scroll">
      <div className="setting-block">
        <label className="setting-label" htmlFor="app-theme">Interface theme</label>
        <select id="app-theme" className="field" value={themeConfig.name} onChange={(e) => onThemeChange(e.target.value)}>
          <option value="classic">Studio Charcoal</option>
          <option value="tournament">Tournament Night</option>
          <option value="midnight">Midnight Blue</option>
          <option value="walnut">Warm Walnut</option>
        </select>
      </div>

      <div className="setting-block">
        <span className="setting-label">Board finish</span>
        <div className="swatch-row">
          {boardThemes.map((option) => (
            <button
              type="button"
              key={option.id}
              className={`swatch ${settings.boardFinish === option.id ? "active" : ""}`}
              onClick={() => patch({ boardFinish: option.id })}
              title={option.label}
              aria-label={option.label}
            >
              <span style={{ background: option.light }} />
              <span style={{ background: option.dark }} />
              <span style={{ background: option.light }} />
            </button>
          ))}
        </div>
        <p className="dock-note" style={{ margin: "7px 1px 0", color: "var(--gm-text-muted)", fontSize: 9 }}>
          {boardThemes.find((option) => option.id === settings.boardFinish)?.label ?? "Board finish"}
        </p>
      </div>

      <div className="setting-block">
        <span className="setting-label">Board guidance</span>
        <Toggle label="Legal move indicators" description="Dots and capture rings on legal destinations" checked={settings.legalMoveIndicators} onChange={(value) => patch({ legalMoveIndicators: value })} />
        <Toggle label="Movement guidance arrows" description="Subtle paths showing how the selected piece moves" checked={settings.movementArrows} onChange={(value) => patch({ movementArrows: value })} />
        <Toggle label="Coordinates" description="Show files and ranks around the board" checked={settings.coordinates} onChange={(value) => patch({ coordinates: value })} />
        <Toggle label="Piece animation" description="Animate completed moves from square to square" checked={settings.animations} onChange={(value) => patch({ animations: value })} />
        <Toggle label="Move sounds" description="Soft feedback on moves, captures, checks and results" checked={settings.sounds} onChange={(value) => patch({ sounds: value })} />
      </div>

      <div className="setting-block">
        <span className="setting-label">Assistance</span>
        <Toggle label="Move hints" description="Highlight the suggested move when explicitly requested" checked={settings.moveHints} onChange={(value) => patch({ moveHints: value })} />
        <Toggle label="Candidate moves" description="Show MultiPV candidate lines in the coach" checked={settings.candidateMoves} onChange={(value) => patch({ candidateMoves: value })} />
        <Toggle label="Engine suggestions" description="Allow playing the engine's best move" checked={settings.engineSuggestions} onChange={(value) => patch({ engineSuggestions: value })} />
        <Toggle label="Coach" description="Enable coaching tools; play remains silent unless asked" checked={settings.coaching} onChange={(value) => patch({ coaching: value })} />
        <Toggle label="Evaluation bar" description="Show the engine evaluation in Analysis" checked={settings.evaluationBar} onChange={(value) => patch({ evaluationBar: value })} />
      </div>

      <div className="setting-block">
        <span className="setting-label">Clock style</span>
        <select className="field" value={settings.clockStyle} onChange={(e) => patch({ clockStyle: e.target.value })}>
          <option value="classic">Tournament</option>
          <option value="digital">Digital</option>
        </select>
      </div>

      <div className="info-card">
        <h4>Keyboard</h4>
        <p>F flips the board · ← / → step through history · Home / End jump to the game ends · Esc closes the workspace.</p>
      </div>
    </div>
  );
}

export type AppThemeName = Theme;
export type { SettingsProps };
