import { useCallback, useEffect, useState } from "react";
import { api } from "@/api";

interface DatabaseGame {
  id: number;
  white: string;
  black: string;
  result: string;
  date?: string;
  event?: string;
  eco?: string;
  opening?: string;
  moves?: string;
  time_control?: string;
}

interface DatabasePanelProps {
  onLoadGame?: (game: DatabaseGame) => void;
  onReviewGame?: (game: DatabaseGame) => void;
  refreshKey?: number;
}

export function DatabasePanel({ onLoadGame, onReviewGame, refreshKey = 0 }: DatabasePanelProps) {
  const [query, setQuery] = useState("");
  const [games, setGames] = useState<DatabaseGame[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stats, setStats] = useState<{ games_played?: number; wins?: number; losses?: number; draws?: number; favorite_openings?: [string, number][] } | null>(null);

  const search = useCallback(async (searchTerm: string) => {
    setLoading(true);
    setError(null);
    try {
      const response = await api.databaseGames(searchTerm.trim(), 40, 0);
      const list = Array.isArray(response) ? response as DatabaseGame[] : (response as { games?: DatabaseGame[] }).games ?? [];
      setGames(list);
    } catch {
      setGames([]);
      setError("The game database is unavailable while the local chess service is offline.");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadStats = useCallback(async () => {
    try {
      const result = await api.statistics() as { database?: typeof stats };
      setStats(result.database ?? null);
    } catch { /* optional */ }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => search(query), 220);
    return () => window.clearTimeout(timer);
  }, [query, search, refreshKey]);

  useEffect(() => { loadStats(); }, [loadStats]);

  const removeGame = useCallback(async (id: number) => {
    if (!window.confirm("Remove this game from the database?")) return;
    try {
      await api.deleteGame(id);
      setGames((list) => list.filter((game) => game.id !== id));
      loadStats();
    } catch {
      setError("Could not remove the game.");
    }
  }, [loadStats]);

  return (
    <div className="dock-scroll">
      <div className="dock-section">
        <label className="setting-label" htmlFor="database-search">Search your games</label>
        <input
          id="database-search"
          className="field"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Player, opening, event…"
        />
      </div>

      {stats && (
        <div className="dock-section">
          <div className="dock-label"><span>Player statistics</span></div>
          <div className="mini-grid">
            <div className="metric-tile"><strong>{stats.games_played ?? 0}</strong><span>Games played</span></div>
            <div className="metric-tile"><strong>{stats.wins ?? 0} / {stats.draws ?? 0} / {stats.losses ?? 0}</strong><span>W / D / L</span></div>
          </div>
          {stats.favorite_openings && stats.favorite_openings.length > 0 && (
            <div className="info-card" style={{ marginTop: 7 }}>
              <h4>Most played openings</h4>
              <p>{stats.favorite_openings.slice(0, 4).map(([name, count]) => `${name} (${count})`).join(" · ")}</p>
            </div>
          )}
        </div>
      )}

      <div className="dock-section">
        <div className="dock-label"><span>Game library</span><span>{loading ? "Searching…" : `${games.length} games`}</span></div>
        {error && <div className="dock-empty" style={{ color: "#df7068" }}>{error}</div>}
        {!loading && !error && games.length === 0 && <div className="dock-empty">No games match this search yet.</div>}
        <div className="result-list">
          {games.map((game) => (
            <div className="game-library-item" key={game.id}>
              <button
                type="button"
                className="game-row"
                disabled={!onLoadGame}
                onClick={() => onLoadGame?.(game)}
                title="Load game into replay"
              >
                <strong>{game.white || "Unknown"} — {game.black || "Unknown"}</strong>
                <span>
                  {game.result || "*"}{game.opening ? ` · ${game.opening}` : ""}{game.date ? ` · ${game.date}` : ""}
                </span>
              </button>
              <div className="game-library-actions">
                <button type="button" className="chip" onClick={() => onReviewGame?.(game)} disabled={!onReviewGame}>Review</button>
                <button type="button" className="chip" onClick={() => removeGame(game.id)}>Remove</button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export type { DatabasePanelProps, DatabaseGame };
