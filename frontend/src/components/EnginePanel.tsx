import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/api";
import type { AnalysisResult, EngineLine } from "@/types";

interface EnginePanelProps {
  fen: string | null;
  sideToMove: string | null;
  visible?: boolean;
  allowBestMove?: boolean;
  showEvaluationBar?: boolean;
  onBestMove?: (move: string) => void;
  onAnalysis?: (analysis: AnalysisResult | null) => void;
}

export function formatScore(cp: number | null, mate: number | null): string {
  if (mate != null) return `M${mate > 0 ? "" : "-"}${Math.abs(mate)}`;
  if (cp == null) return "0.00";
  return `${cp >= 0 ? "+" : ""}${(cp / 100).toFixed(2)}`;
}

export function EnginePanel({
  fen, sideToMove, visible = true, allowBestMove = true, showEvaluationBar = true,
  onBestMove, onAnalysis,
}: EnginePanelProps) {
  const [analysis, setAnalysis] = useState<AnalysisResult | null>(null);
  const [isAnalysing, setIsAnalysing] = useState(false);
  const [multipvIndex, setMultipvIndex] = useState(0);
  const [depth, setDepth] = useState(12);
  const [error, setError] = useState<string | null>(null);
  const [engineName, setEngineName] = useState<string>("Engine");
  const requestIdRef = useRef(0);
  const onAnalysisRef = useRef(onAnalysis);
  onAnalysisRef.current = onAnalysis;

  useEffect(() => {
    api.engineInfo().then((info) => {
      const data = info as { name?: string };
      if (data.name) setEngineName(data.name);
    }).catch(() => { });
  }, []);

  const requestAnalysis = useCallback(async () => {
    if (!fen) return;
    const requestId = ++requestIdRef.current;
    setIsAnalysing(true);
    setError(null);
    try {
      const result = await api.analyse(fen, { depth, time_ms: 900, multipv: 3 }) as AnalysisResult;
      if (requestId !== requestIdRef.current) return;
      setAnalysis(result);
      setMultipvIndex(0);
      onAnalysisRef.current?.(result);
    } catch {
      if (requestId !== requestIdRef.current) return;
      setError("Engine analysis is unavailable. Start the local chess service and retry.");
      onAnalysisRef.current?.(null);
    } finally {
      if (requestId === requestIdRef.current) setIsAnalysing(false);
    }
  }, [fen, depth]);

  useEffect(() => {
    if (!visible || !fen) return;
    const timer = window.setTimeout(requestAnalysis, 180);
    return () => window.clearTimeout(timer);
  }, [visible, fen, requestAnalysis]);

  const refresh = useCallback(() => { void requestAnalysis(); }, [requestAnalysis]);

  const lines = analysis?.lines ?? [];
  const selectedLine = lines[Math.min(multipvIndex, Math.max(0, lines.length - 1))];
  const evaluation = analysis?.evaluation;
  const whiteCp = selectedLine?.mate != null
    ? (selectedLine.mate > 0 ? 1000 : -1000)
    : selectedLine?.score_cp ?? evaluation?.white_cp ?? 0;
  const whitePercent = Math.max(5, Math.min(95, ((Math.max(-800, Math.min(800, whiteCp)) + 800) / 1600) * 100));
  const bestMove = selectedLine?.bestMove ?? null;

  return (
    <div className="dock-scroll">
      <div className="eval-hero">
        {showEvaluationBar && (
          <div className="eval-score" style={{ color: whiteCp >= 0 ? "#f0ede2" : "#c9ced5" }}>
            {formatScore(selectedLine?.score_cp ?? null, selectedLine?.mate ?? null)}
          </div>
        )}
        {showEvaluationBar && (
          <div className="eval-bar-horizontal" title={`White advantage ${whitePercent.toFixed(0)}%`}>
            <div className="eval-bar-white" style={{ width: `${whitePercent}%` }} />
          </div>
        )}
        <div className="eval-meta" style={{ marginLeft: showEvaluationBar ? 0 : "auto" }}>
          <div>{isAnalysing ? "Calculating" : error ? "Offline" : `${engineName} · d${selectedLine?.depth ?? depth}`}</div>
          <div>{(selectedLine?.nodes ?? analysis?.nodes ?? 0).toLocaleString()} nodes</div>
        </div>
      </div>

      {error && <div className="dock-note" style={{ color: "#df7068", marginBottom: 10 }}>{error}</div>}

      <div className="dock-section">
        <div className="dock-label">
          <span>Engine lines</span>
          <span style={{ display: "flex", gap: 4 }}>
            <button type="button" className="chip" onClick={() => setDepth((d) => (d === 12 ? 16 : 12))} style={{ padding: "3px 7px" }}>
              Depth {depth}
            </button>
            <button type="button" className="chip" onClick={refresh} disabled={isAnalysing || !fen} style={{ padding: "3px 7px" }}>
              {isAnalysing ? "…" : "↻"}
            </button>
          </span>
        </div>
        {selectedLine ? (
          <>
            <div className="pv-line">
              {(selectedLine.pv ?? []).map((move, i) => `${i % 2 === 0 ? `${Math.floor(i / 2) + 1}.` : ""}${move}`).join(" ")}
            </div>
            <div style={{ marginTop: 5 }}>
              {lines.map((line: EngineLine, index) => (
                <button
                  type="button"
                  key={`${line.multipv}-${index}`}
                  className={`line-row ${index === multipvIndex ? "active" : ""}`}
                  onClick={() => setMultipvIndex(index)}
                >
                  <span className="line-score">{formatScore(line.score_cp, line.mate)}</span>
                  <span className="line-moves">{(line.pv ?? []).join(" ") || line.bestMove || "—"}</span>
                </button>
              ))}
            </div>
            <div className="button-row" style={{ marginTop: 9 }}>
              <button
                type="button"
                className="gold-button"
                disabled={!bestMove || !onBestMove || !allowBestMove}
                onClick={() => bestMove && onBestMove?.(bestMove)}
                title={allowBestMove ? "Play the selected engine move" : "Enable engine suggestions in Settings"}
              >
                Play best move
              </button>
              <button
                type="button"
                className="soft-button"
                onClick={() => setMultipvIndex((i) => (i + 1) % Math.max(1, lines.length))}
              >
                Next line
              </button>
            </div>
          </>
        ) : (
          <div className="dock-empty">{isAnalysing ? "Calculating the position…" : "No engine line yet."}</div>
        )}
      </div>

      {evaluation && (
        <div className="dock-section">
          <div className="dock-label"><span>Position assessment</span><span>{evaluation.phase}</span></div>
          <div className="mini-grid">
            <div className="metric-tile"><strong>{evaluation.material >= 0 ? "+" : ""}{evaluation.material}</strong><span>Material</span></div>
            <div className="metric-tile"><strong>{evaluation.king_safety >= 0 ? "+" : ""}{evaluation.king_safety}</strong><span>King safety</span></div>
            <div className="metric-tile"><strong>{evaluation.center_control >= 0 ? "+" : ""}{evaluation.center_control}</strong><span>Center</span></div>
            <div className="metric-tile"><strong>{evaluation.mobility >= 0 ? "+" : ""}{evaluation.mobility}</strong><span>Mobility</span></div>
          </div>
          {evaluation.explanations?.slice(0, 3).map((explanation, index) => (
            <div className="info-card" key={index}><p>{explanation}</p></div>
          ))}
        </div>
      )}

      <div className="dock-note" style={{ color: "var(--gm-text-muted)", fontSize: 9 }}>
        Searching {sideToMove === "black" ? "Black" : "White"} to move · {analysis?.source ?? engineName} · {(analysis?.nps ?? 0).toLocaleString()} nps
      </div>
    </div>
  );
}

export type { EnginePanelProps };
