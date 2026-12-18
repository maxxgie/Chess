import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ChessColors } from "@/types";
import { ChessPiece } from "@/components/ChessPiece";
import { uiLog } from "@/useGameLog";

const FILES = "abcdefgh";
const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

export interface BoardSettings {
  showCoordinates: boolean;
  showLegalMoves: boolean;
  moveHints: boolean;
  movementArrows: boolean;
  showBestMove: boolean;
  animations: boolean;
  light?: string;
  dark?: string;
  classes?: "classic" | "tournament";
}

interface BoardProps {
  fen: string;
  orientation: "white" | "black";
  selectedSquare: string | null;
  legalUci: string[];
  lastMove: string[] | null;
  lastMoveUci?: string | null;
  bestMove?: string | null;
  promotion?: { from: string; to: string; color: "white" | "black" } | null;
  onPromotionPick?: (piece: string) => void;
  onPromotionCancel?: () => void;
  onSquareSelect: (square: string) => void;
  onSquareDrop: (from: string, to: string) => void;
  onPieceDragStart?: (symbol: string) => void;
  onPieceDragEnd?: () => void;
  interactionDisabled?: boolean;
  settings?: BoardSettings;
}

function parseFen(fen: string): Record<string, string> {
  const map: Record<string, string> = {};
  const placement = fen.split(" ")[0] ?? "";
  let file = 0;
  let rank = 7;
  for (const ch of placement) {
    if (ch === "/") { file = 0; rank -= 1; }
    else if (ch >= "1" && ch <= "8") file += Number(ch);
    else if (FILES[file] && rank >= 0) { map[`${FILES[file]}${rank + 1}`] = ch; file += 1; }
  }
  return map;
}

function squareName(f: number, r: number): string {
  return `${FILES[f]}${r + 1}`;
}

function coordsOf(square: string): [number, number] {
  return [FILES.indexOf(square[0]), Number(square[1]) - 1];
}

function guidancePath(from: [number, number], to: [number, number]): string {
  const [f0, r0] = from;
  const [f1, r1] = to;
  const df = f1 - f0;
  const dr = r1 - r0;
  const points: [number, number][] = [[f0, r0]];
  if (Math.abs(df) === 2 && Math.abs(dr) === 1) points.push([f0 + Math.sign(df), r0]);
  else if (Math.abs(df) === 1 && Math.abs(dr) === 2) points.push([f0, r0 + Math.sign(dr)]);
  points.push([f1, r1]);
  return points.map(([f, r], index) => `${index === 0 ? "M" : "L"}${(f + 0.5) * 100} ${(7 - r + 0.5) * 100}`).join(" ");
}

export function Board({
  fen, orientation, selectedSquare, legalUci, lastMove, lastMoveUci, bestMove, promotion,
  onPromotionPick, onPromotionCancel, onSquareSelect, onSquareDrop, onPieceDragStart,
  onPieceDragEnd, interactionDisabled = false,
  settings = {
    showCoordinates: true, showLegalMoves: true, moveHints: true, movementArrows: true,
    showBestMove: false, animations: true,
  },
}: BoardProps) {
  const frameRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<{ square: string; symbol: string; pointerId: number; startX: number; startY: number; active: boolean } | null>(null);
  const suppressClickRef = useRef(false);
  const [drag, setDrag] = useState<{
    symbol: string; x: number; y: number; offsetX: number; offsetY: number;
    squareSize: number; origin: string;
  } | null>(null);
  const [moving, setMoving] = useState<{ from: string; to: string; symbol: string } | null>(null);

  const pieces = useMemo(() => parseFen(fen), [fen]);
  const colors: ChessColors = {
    light: settings.light ?? (settings.classes === "tournament" ? "#e8edd0" : "#ebd5b3"),
    dark: settings.dark ?? (settings.classes === "tournament" ? "#678f54" : "#b68b64"),
    lightSel: "#829769", darkSel: "#6a5acd", lastMove: "rgba(246,246,105,.72)",
    check: "#e74c3c", legal: "#6b8e23", capture: "#c0392b", bestMove: "#2ecc71",
  };

  const legalTargets = useMemo(() => {
    const map = new Map<string, string[]>();
    if (!selectedSquare) return map;
    for (const uci of legalUci) {
      if (uci.startsWith(selectedSquare)) {
        const to = uci.slice(2, 4);
        const existing = map.get(to) ?? [];
        existing.push(uci);
        map.set(to, existing);
      }
    }
    return map;
  }, [selectedSquare, legalUci]);

  const selectedPiece = selectedSquare ? pieces[selectedSquare] : undefined;

  const kingSquare = useMemo(() => {
    const turn = fen.split(" ")[1] === "b" ? "black" : "white";
    const king = turn === "white" ? "K" : "k";
    return Object.entries(pieces).find(([, symbol]) => symbol === king)?.[0] ?? null;
  }, [fen, pieces]);

  const boardToPixel = useCallback((square: string, rect: DOMRect) => {
    const [file, rank] = coordsOf(square);
    const col = orientation === "white" ? file : 7 - file;
    const row = orientation === "white" ? 7 - rank : rank;
    return { x: (col + 0.5) * (rect.width / 8), y: (row + 0.5) * (rect.height / 8) };
  }, [orientation]);

  const pixelToSquare = useCallback((clientX: number, clientY: number): string | null => {
    const rect = frameRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) return null;
    const col = Math.floor(((clientX - rect.left) / rect.width) * 8);
    const row = Math.floor(((clientY - rect.top) / rect.height) * 8);
    if (col < 0 || col > 7 || row < 0 || row > 7) return null;
    const file = orientation === "white" ? col : 7 - col;
    const rank = orientation === "white" ? 7 - row : row;
    return squareName(file, rank);
  }, [orientation]);

  // Native browser drag-and-drop uses the real rendered piece as the drag
  // preview, so the dragged piece is exact-size at every zoom/DPI and its
  // hotspot is the cursor (100% of the square can remain visible).
  const handleNativeDragStart = useCallback((e: React.DragEvent, square: string, symbol: string) => {
    if (interactionDisabled || promotion) { e.preventDefault(); return; }
    const image = (e.currentTarget as HTMLElement).querySelector(".board-piece") as HTMLElement | null;
    const rect = frameRef.current?.getBoundingClientRect();
    if (image && rect) {
      const pieceRect = image.getBoundingClientRect();
      const pieceOffsetX = e.clientX - pieceRect.left;
      const pieceOffsetY = e.clientY - pieceRect.top;
      e.dataTransfer.setDragImage(image, pieceOffsetX, pieceOffsetY);
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", square);
    }
    uiLog.drag_start(square, symbol);
    setDrag({ symbol, x: e.clientX, y: e.clientY, offsetX: 0, offsetY: 0, squareSize: rect ? rect.width / 8 : 64, origin: square });
    onPieceDragStart?.(symbol);
    if (selectedSquare !== square) onSquareSelect(square);
  }, [interactionDisabled, promotion, selectedSquare, onSquareSelect, onPieceDragStart]);

  const handleDragEnd = useCallback(() => {
    uiLog.drag_end(drag?.origin ?? "", drag?.symbol ?? "");
    setDrag(null);
    onPieceDragEnd?.();
  }, [onPieceDragEnd, drag]);

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
  }, []);

  const handleDrop = useCallback((e: React.DragEvent, target: string) => {
    e.preventDefault();
    const from = e.dataTransfer.getData("text/plain");
    setDrag(null);
    onPieceDragEnd?.();
    if (from && from !== target) {
      suppressClickRef.current = true;
      uiLog.square_drop(from, target, "");
      onSquareDrop(from, target);
      window.setTimeout(() => { suppressClickRef.current = false; }, 60);
    }
  }, [onSquareDrop, onPieceDragEnd]);

  const handlePointerDown = useCallback((e: React.PointerEvent, square: string, symbol?: string) => {
    if (interactionDisabled || promotion || e.button !== 0) return;
    if (!symbol) return;
    // Mouse drags use the native HTML drag-and-drop path (real rendered piece
    // as the preview). An explicit pointer drag gives the same exact-size
    // preview on touch devices.
    if (e.pointerType === "mouse") return;
    const rect = frameRef.current?.getBoundingClientRect();
    if (!rect) return;
    const pieceRect = (e.currentTarget as HTMLElement).querySelector(".board-piece")?.getBoundingClientRect();
    const offsetX = pieceRect ? e.clientX - pieceRect.left : (e.clientX - rect.left) % (rect.width / 8);
    const offsetY = pieceRect ? e.clientY - pieceRect.top : (e.clientY - rect.top) % (rect.width / 8);
    dragRef.current = { square, symbol, pointerId: e.pointerId, startX: e.clientX, startY: e.clientY, active: false };
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
    if (selectedSquare !== square) onSquareSelect(square);
    setDrag({ symbol, x: e.clientX, y: e.clientY, offsetX, offsetY, squareSize: rect.width / 8, origin: square });
  }, [interactionDisabled, promotion, selectedSquare, onSquareSelect]);

  const handlePointerMove = useCallback((e: React.PointerEvent) => {
    const current = dragRef.current;
    if (!current || current.pointerId !== e.pointerId) return;
    const distance = Math.hypot(e.clientX - current.startX, e.clientY - current.startY);
    if (!current.active && distance > 5) current.active = true;
    if (current.active && drag) setDrag((prev) => prev ? { ...prev, x: e.clientX, y: e.clientY } : prev);
  }, [drag]);

  const handlePointerUp = useCallback((e: React.PointerEvent) => {
    const current = dragRef.current;
    if (!current || current.pointerId !== e.pointerId) return;
    dragRef.current = null;
    if (current.active && drag) {
      const target = pixelToSquare(e.clientX, e.clientY);
      setDrag(null);
      if (target && target !== current.square) {
        suppressClickRef.current = true;
        uiLog.square_drop(current.square, target, "");
        onSquareDrop(current.square, target);
        window.setTimeout(() => { suppressClickRef.current = false; }, 60);
      }
      return;
    }
    setDrag(null);
  }, [drag, onSquareDrop, pixelToSquare]);

  const handleClick = useCallback((square: string) => {
    if (interactionDisabled || promotion || suppressClickRef.current) return;
    uiLog.square_click(square, selectedSquare === square);
    onSquareSelect(square);
  }, [interactionDisabled, promotion, onSquareSelect, selectedSquare]);

  // Commit animation: FLIP from the previous square to the new square. The
  // moving piece remains the same size and quickly settles in its new square.
  useEffect(() => {
    if (!settings.animations || !lastMoveUci || lastMoveUci.length < 4) {
      setMoving(null);
      return;
    }
    const rect = frameRef.current?.getBoundingClientRect();
    if (!rect) return;
    const from = lastMoveUci.slice(0, 2);
    const to = lastMoveUci.slice(2, 4);
    const toEl = frameRef.current?.querySelector(`[data-square="${to}"] .board-piece`) as HTMLElement | null;
    if (!toEl) return;
    const toRect = toEl.getBoundingClientRect();
    const fromPx = boardToPixel(from, rect);
    const originX = rect.left + fromPx.x;
    const originY = rect.top + fromPx.y;
    const dx = originX - (toRect.left + toRect.width / 2);
    const dy = originY - (toRect.top + toRect.height / 2);
    if (Math.abs(dx) < 1 && Math.abs(dy) < 1) return;
    setMoving({ from, to, symbol: pieces[to] ?? "" });
    const start = performance.now();
    const duration = 180;
    let raf = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      toEl.style.translate = `${dx * (1 - eased)}px ${dy * (1 - eased)}px`;
      toEl.style.zIndex = "12";
      if (t < 1) raf = requestAnimationFrame(tick);
      else {
        toEl.style.translate = "";
        toEl.style.zIndex = "";
        setMoving(null);
      }
    };
    raf = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(raf); if (toEl.isConnected) { toEl.style.translate = ""; toEl.style.zIndex = ""; } };
  }, [fen, lastMoveUci, settings.animations, boardToPixel, pieces]);

  // Keep `moving` referenced; the FLIP animation itself is applied directly to
  // the destination element to avoid creating an extra piece layer.
  void moving;

  const ranks = orientation === "white" ? [7, 6, 5, 4, 3, 2, 1, 0] : [0, 1, 2, 3, 4, 5, 6, 7];
  const filesOrder = orientation === "white" ? [0, 1, 2, 3, 4, 5, 6, 7] : [7, 6, 5, 4, 3, 2, 1, 0];
  const selectedCoords = selectedSquare ? coordsOf(selectedSquare) : null;
  const isKnight = selectedPiece?.toLowerCase() === "n";

  const arrows = useMemo(() => {
    if (!selectedCoords || !settings.movementArrows || !selectedPiece || !selectedSquare) return [];
    if (!selectedSquare) return [];
    const list: { to: string; path: string; targetCoords: [number, number]; capture: boolean }[] = [];
    for (const target of legalTargets.keys()) {
      const to = coordsOf(target);
      list.push({ to: target, path: guidancePath(selectedCoords, to), targetCoords: to, capture: Boolean(pieces[target]) });
    }
    return list;
  }, [selectedCoords, settings.movementArrows, selectedPiece, selectedSquare, legalTargets, pieces]);

  const promotionPieces = promotion
    ? (promotion.color === "white" ? ["Q", "R", "B", "N"] : ["q", "r", "b", "n"])
    : [];

  const cells = [];
  for (let row = 0; row < 8; row += 1) {
    for (let col = 0; col < 8; col += 1) {
      const rank = ranks[row];
      const file = filesOrder[col];
      const square = squareName(file, rank);
      const symbol = pieces[square];
      const light = (file + rank) % 2 === 1;
      const isSelected = selectedSquare === square;
      const isLast = lastMove?.includes(square) ?? false;
      const isLegal = settings.showLegalMoves && legalTargets.has(square);
      const isCapture = isLegal && Boolean(symbol);
      const isCheck = square === kingSquare && fen.split(" ")[1] === (orientation === "white" ? "w" : "b");
      const isBest = settings.showBestMove && Boolean(bestMove) && bestMove!.length >= 4 && (bestMove!.slice(0, 2) === square || bestMove!.slice(2, 4) === square);
      const isDraggedOrigin = drag?.origin === square;

      cells.push(
        <div
          key={square}
          data-square={square}
          className={[
            "square", light ? "light" : "dark", isSelected ? "selected" : "",
            isLast ? "last-move" : "", isLegal ? "legal" : "", isCapture ? "capture" : "",
            isCheck ? "check" : "", isBest ? "best-move" : "",
          ].filter(Boolean).join(" ")}
          style={{ backgroundColor: light ? colors.light : colors.dark }}
          onClick={() => handleClick(square)}
          onPointerDown={(e) => handlePointerDown(e, square, symbol)}
          onDragStart={(e) => symbol && handleNativeDragStart(e, square, symbol)}
          onDragEnd={handleDragEnd}
          onDragOver={handleDragOver}
          onDrop={(e) => handleDrop(e, square)}
          role="button"
          aria-label={`${square}${symbol ? ` ${symbol}` : ""}`}
          aria-pressed={isSelected}
          draggable={Boolean(symbol) && !interactionDisabled && !promotion}
        >
          {settings.showCoordinates && row === 7 && (
            <span className="coord-file" style={{ color: light ? colors.dark : colors.light }}>{FILES[file]}</span>
          )}
          {settings.showCoordinates && col === 0 && (
            <span className="coord-rank" style={{ color: light ? colors.dark : colors.light }}>{rank + 1}</span>
          )}
          {symbol && (
            <ChessPiece
              symbol={symbol}
              className="board-piece"
              alt={symbol}
              style={{ opacity: isDraggedOrigin ? 0.35 : 1 }}
            />
          )}
        </div>
      );
    }
  }

  const showGuidance = selectedSquare && settings.moveHints && settings.movementArrows && arrows.length > 0;

  return (
    <div className="board-frame" ref={frameRef}>
      <div
        className="board-grid"
        role="grid"
        aria-label="Chess board"
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={handlePointerUp}
      >{cells}</div>

      {showGuidance && (
        <svg className="guidance-layer" viewBox="0 0 800 800" aria-hidden="true">
          {arrows.map((arrow) => (
            <g key={arrow.to}>
              <path d={arrow.path} className="guidance-path" stroke={isKnight ? "#d8b24a" : "#f3e8c1"} />
              <circle
                cx={(arrow.targetCoords[0] + 0.5) * 100}
                cy={(7 - arrow.targetCoords[1] + 0.5) * 100}
                r={arrow.capture ? 30 : 14}
                className={arrow.capture ? "guidance-capture" : "guidance-dot"}
              />
            </g>
          ))}
        </svg>
      )}

      {promotion && (
        <div className="position-curtain" onClick={() => onPromotionCancel?.()}>
          <div className="promotion-card" onClick={(e) => e.stopPropagation()}>
            <span>Promote to</span>
            <div className="promotion-options">
              {promotionPieces.map((piece) => (
                <button type="button" key={piece} className="promotion-option" onClick={() => onPromotionPick?.(piece)} aria-label={`Promote to ${piece.toLowerCase()}`}>
                  <ChessPiece symbol={piece} className="promotion-piece" alt={piece} />
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {drag && (
        <ChessPiece
          symbol={drag.symbol}
          className="piece-in-flight"
          alt=""
          style={{
            left: drag.x - drag.offsetX,
            top: drag.y - drag.offsetY,
            width: drag.squareSize * 0.82,
            height: drag.squareSize * 0.82,
          }}
        />
      )}
    </div>
  );
}

export function startingFen(): string {
  return START_FEN;
}

export type { BoardProps };
