import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/api";
import type { OpeningSummary } from "@/types";

interface OpeningExplorerProps {
  moves: string[];
  onPlayMove?: (uci: string) => void;
  onLoadLine?: (uci: string[]) => void;
  onStartTraining?: (opening: OpeningSummary, side: "white" | "black") => void;
  onReplayExample?: (opening: OpeningSummary) => void;
  practiceOpening?: string | null;
  onStopPractice?: () => void;
}

interface Suggestion { san?: string; uci?: string; games?: number; }

export function OpeningExplorer({
  moves, onPlayMove, onLoadLine, onStartTraining, onReplayExample, practiceOpening, onStopPractice,
}: OpeningExplorerProps) {
  const [openings, setOpenings] = useState<OpeningSummary[]>([]);
  const [selected, setSelected] = useState<OpeningSummary | null>(null);
  const [data, setData] = useState<OpeningSummary | null>(null);
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [query, setQuery] = useState("");
  const [family, setFamily] = useState("All");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [side, setSide] = useState<"white" | "black">("white");
  const [repertoire, setRepertoire] = useState<Array<{ id: number; name: string; side: string; description?: string; moves: Array<{ move_san?: string; move_uci?: string }> }>>([]);
  const [saving, setSaving] = useState(false);
  const moveString = moves.join(" ");

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [list, reps] = await Promise.all([api.openingsList(), api.repertoires()]);
      setOpenings(Array.isArray(list) ? list as OpeningSummary[] : []);
      setRepertoire(Array.isArray(reps) ? reps as typeof repertoire : []);
    } catch {
      setError("Opening data is unavailable while the local chess service is offline.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadAll(); }, [loadAll]);

  const loadPosition = useCallback(async () => {
    if (!moveString) {
      setData(null);
      setSuggestions([]);
      return;
    }
    try {
      const [lookup, suggest] = await Promise.all([
        api.openingsLookup(moveString),
        api.openingsSuggest(moveString, 5),
      ]);
      setData((lookup as OpeningSummary)?.name ? lookup as OpeningSummary : null);
      setSuggestions(Array.isArray(suggest) ? suggest as Suggestion[] : []);
    } catch {
      setSuggestions([]);
    }
  }, [moveString]);

  useEffect(() => { loadPosition(); }, [loadPosition]);

  const families = useMemo(() => {
    const set = new Set<string>();
    for (const opening of openings) {
      const fam = opening.family || opening.name;
      if (fam) set.add(fam);
    }
    return ["All", ...Array.from(set).sort()];
  }, [openings]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return openings.filter((opening) => {
      const matchesQuery = !q || `${opening.eco} ${opening.name} ${opening.family ?? ""} ${opening.variation ?? ""}`.toLowerCase().includes(q);
      const matchesFamily = family === "All" || (opening.family || opening.name) === family;
      return matchesQuery && matchesFamily;
    }).slice(0, 60);
  }, [openings, query, family]);

  const chooseOpening = useCallback(async (opening: OpeningSummary) => {
    setSelected(opening);
    try {
      const lookup = await api.openingsLookup("", opening.name) as OpeningSummary;
      setData(lookup?.name ? lookup : opening);
    } catch {
      setData(opening);
    }
  }, []);

  // The position on the board takes priority once the player has made moves;
  // otherwise the browsed/selected opening is shown.
  const active = moveString && data?.name ? data : (selected ?? (data?.name ? data : null));
  const studyLine = active?.move_uci?.length ? active.move_uci : (selected?.move_uci ?? []);
  const stats = active?.stats;
  const total = Math.max(1, stats?.games ?? 0);

  const saveRepertoire = useCallback(async () => {
    if (!active || !studyLine.length) return;
    setSaving(true);
    try {
      const response = await api.saveRepertoire({
        name: active.name,
        side,
        description: (active.plans ?? [])[0] ?? "",
        moves: studyLine,
      }) as { id?: number };
      const reps = await api.repertoires();
      setRepertoire(Array.isArray(reps) ? reps as typeof repertoire : []);
      if (response?.id) setError(null);
    } catch {
      setError("Could not save the opening repertoire.");
    } finally {
      setSaving(false);
    }
  }, [active, studyLine, side]);

  const removeRepertoire = useCallback(async (id: number) => {
    try {
      await api.deleteRepertoire(id);
      setRepertoire((list) => list.filter((item) => item.id !== id));
    } catch {
      setError("Could not remove the repertoire.");
    }
  }, []);

  const playRepertoireLine = useCallback(async (repId: number) => {
    const rep = repertoire.find((item) => item.id === repId);
    if (!rep || !onLoadLine) return;
    try {
      const line = rep.moves
        .map((m) => m.move_uci ?? m.move_san ?? "")
        .filter(Boolean);
      if (line.length) onLoadLine(line);
    } catch {
      setError("Could not load the repertoire line.");
    }
  }, [repertoire, onLoadLine]);

  return (
    <div className="dock-scroll">
      {loading && openings.length === 0 && <div className="dock-empty">Loading opening book…</div>}
      {error && <div className="dock-empty" style={{ color: "#df7068" }}>{error}</div>}

      <div className="dock-section">
        <div className="dock-label"><span>Browse openings</span><span>{openings.length} lines</span></div>
        <input
          className="field"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search by name, ECO or family…"
          aria-label="Search openings"
          style={{ marginBottom: 7 }}
        />
        <div className="chips" style={{ marginBottom: 8 }}>
          <button type="button" className={`chip ${family === "All" ? "active" : ""}`} onClick={() => setFamily("All")}>All families</button>
          {families.slice(1, 9).map((fam) => (
            <button type="button" key={fam} className={`chip ${family === fam ? "active" : ""}`} onClick={() => setFamily(fam)}>{fam}</button>
          ))}
        </div>
        <div className="result-list" style={{ maxHeight: 186, overflowY: "auto" }}>
          {filtered.map((opening, index) => (
            <button
              type="button"
              key={`${opening.eco}-${opening.name}-${index}`}
              className={`game-row ${active?.name === opening.name ? "selected-row" : ""}`}
              onClick={() => chooseOpening(opening)}
            >
              <strong>{opening.eco} · {opening.name}</strong>
              <span>{(opening.moves ?? []).join(" ") || opening.family || "Opening line"}</span>
            </button>
          ))}
          {!loading && filtered.length === 0 && <div className="dock-empty">No openings match this search.</div>}
        </div>
      </div>

      {!moveString && !active && (
        <div className="info-card">
          <p>Select an opening above or play moves on the board to see plans, statistics and popular continuations.</p>
        </div>
      )}

      {active?.name && (
        <>
          <div className="dock-section">
            <div className="dock-label"><span>Study</span><span>{active.eco}</span></div>
            <div className="info-card">
              <h4>{active.name}</h4>
              <p>{[active.family, active.variation].filter(Boolean).join(" · ") || "Opening line"}</p>
              {studyLine.length > 0 && <p style={{ marginTop: 6, color: "var(--gm-text-secondary)" }}>{studyLine.join(" ")}</p>}
              <div className="button-row" style={{ marginTop: 8 }}>
                <button type="button" className="gold-button" disabled={!studyLine.length || !onLoadLine} onClick={() => onLoadLine?.(studyLine)}>
                  Load on board
                </button>
                <button type="button" className="soft-button" disabled={!studyLine.length || !onPlayMove || Boolean(moves.length)} onClick={() => studyLine[0] && onPlayMove?.(studyLine[0])}>
                  Play first move
                </button>
              </div>
            </div>
          </div>

          {stats && (
            <div className="dock-section">
              <div className="dock-label"><span>Statistics</span><span>{stats.games?.toLocaleString() ?? 0} games</span></div>
              <div style={{ display: "flex", height: 7, overflow: "hidden", borderRadius: 99, background: "#252a31" }} aria-label="White, draw and Black outcomes">
                <div style={{ width: `${((stats.white_win ?? 0) / total) * 100}%`, background: "#e7e2d5" }} />
                <div style={{ width: `${((stats.draw ?? 0) / total) * 100}%`, background: "#777f89" }} />
                <div style={{ width: `${((stats.black_win ?? 0) / total) * 100}%`, background: "#2a2d32" }} />
              </div>
              <div className="mini-grid" style={{ marginTop: 7 }}>
                <div className="metric-tile"><strong>{(stats.white_win ?? 0).toFixed(1)}%</strong><span>White wins</span></div>
                <div className="metric-tile"><strong>{(stats.black_win ?? 0).toFixed(1)}%</strong><span>Black wins</span></div>
              </div>
            </div>
          )}
        </>
      )}

      {suggestions.length > 0 && (
        <div className="dock-section">
          <div className="dock-label"><span>Common continuations</span></div>
          {suggestions.map((item, i) => (
            <button
              type="button"
              className="game-row"
              key={`${item.san ?? item.uci}-${i}`}
              onClick={() => item.uci && onPlayMove?.(item.uci)}
              disabled={!item.uci || !onPlayMove}
            >
              <strong>{item.san ?? item.uci ?? `Move ${i + 1}`}</strong>
              {item.games != null && <span>{item.games.toLocaleString()} games</span>}
            </button>
          ))}
        </div>
      )}

      {active && (active.plans?.length || active.ideas?.length || active.tactical_themes?.length || active.common_mistakes?.length) ? (
        <div className="dock-section">
          <div className="dock-label"><span>Plans & ideas</span></div>
          {(active.plans ?? []).slice(0, 4).map((plan, i) => <div className="info-card" key={`plan-${i}`}><p>{plan}</p></div>)}
          {(active.ideas ?? []).slice(0, 3).map((idea, i) => <div className="info-card" key={`idea-${i}`}><p>{idea}</p></div>)}
          {(active.common_mistakes ?? []).slice(0, 2).map((mistake, i) => <div className="info-card" key={`mistake-${i}`}><h4>Watch out</h4><p>{mistake}</p></div>)}
          {active.tactical_themes?.length ? (
            <div className="chips" style={{ marginTop: 6 }}>{active.tactical_themes.map((theme) => <span className="chip" key={theme}>{theme}</span>)}</div>
          ) : null}
        </div>
      ) : null}

      {active && studyLine.length > 0 && (
        <div className="dock-section">
          <div className="dock-label"><span>Opening training</span></div>
          <div className="info-card">
            <p>Play this opening from the board, practise either colour, or replay it as a study line.</p>
            <div className="chips" style={{ marginTop: 7 }}>
              <button type="button" className={`chip ${side === "white" ? "active" : ""}`} onClick={() => setSide("white")}>Practise White</button>
              <button type="button" className={`chip ${side === "black" ? "active" : ""}`} onClick={() => setSide("black")}>Practise Black</button>
            </div>
            <div className="button-row" style={{ marginTop: 8 }}>
              <button type="button" className="gold-button" disabled={!onStartTraining} onClick={() => onStartTraining?.(active, side)}>
                {practiceOpening === active.name ? "Training active" : "Start training"}
              </button>
              <button type="button" className="soft-button" disabled={!onReplayExample} onClick={() => onReplayExample?.(active)}>
                Replay line
              </button>
            </div>
          </div>
          <button type="button" className="soft-button" style={{ width: "100%", marginTop: 7 }} disabled={saving} onClick={saveRepertoire}>
            {saving ? "Saving…" : `Save for ${side === "white" ? "White" : "Black"}`}
          </button>
          {practiceOpening && onStopPractice && (
            <button type="button" className="soft-button" style={{ width: "100%", marginTop: 7 }} onClick={onStopPractice}>
              Stop opening training
            </button>
          )}
        </div>
      )}

      {repertoire.length > 0 && (
        <div className="dock-section">
          <div className="dock-label"><span>Saved repertoires</span><span>{repertoire.length}</span></div>
          {repertoire.map((rep) => (
            <div className="info-card" key={rep.id} style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <div style={{ flex: 1 }}>
                <h4>{rep.name}</h4>
                <p>{rep.side} · {rep.moves.length} moves</p>
              </div>
              <button type="button" className="chip" onClick={() => playRepertoireLine(rep.id)} title="Load this line on the board">Study</button>
              <button type="button" className="chip" onClick={() => removeRepertoire(rep.id)}>Remove</button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export type { OpeningExplorerProps };
