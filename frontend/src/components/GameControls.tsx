interface GameControlsProps {
  onNewGame: () => void;
  onResign: () => void;
  onOfferDraw: () => void;
  onAcceptDraw: () => void;
  onDeclineDraw: () => void;
  onUndo: () => void;
  onRedo: () => void;
  onFlipBoard: () => void;
  onSettings: () => void;
  onFullscreen: () => void;
  onPauseClock?: () => void;
  onResumeClock?: () => void;
  canUndo: boolean;
  canRedo: boolean;
  gameOver: boolean;
  drawOfferPending: boolean;
  drawOfferFromOpponent: boolean;
  clockRunning: boolean;
  liveView: boolean;
  onReturnLive?: () => void;
  activeTab?: string | null;
  onToggleTab?: (tab: string) => void;
}

export function GameControls({
  onNewGame, onResign, onOfferDraw, onAcceptDraw, onDeclineDraw, onUndo, onRedo,
  onFlipBoard, onSettings, onFullscreen, onPauseClock, onResumeClock,
  canUndo, canRedo, gameOver, drawOfferPending, drawOfferFromOpponent, clockRunning,
  liveView, onReturnLive, activeTab, onToggleTab,
}: GameControlsProps) {
  const request = (message: string, action: () => void) => {
    if (window.confirm(message)) action();
  };

  return (
    <div className="palette" role="toolbar" aria-label="Game controls">
      <button type="button" className="palette-button primary" onClick={onNewGame} title="Start a new game">
        <span aria-hidden="true">＋</span><span>New</span>
      </button>
      <span className="palette-separator" />
      {!liveView && onReturnLive && (
        <button type="button" className="palette-button primary" onClick={onReturnLive} title="Return to the live game">
          <span>Live game</span>
        </button>
      )}
      <button type="button" className="palette-button" onClick={onUndo} disabled={!canUndo || !liveView} title="Undo last move">
        <span aria-hidden="true">↶</span><span>Undo</span>
      </button>
      <button type="button" className="palette-button" onClick={onRedo} disabled={!canRedo || !liveView} title="Redo move">
        <span aria-hidden="true">↷</span><span>Redo</span>
      </button>
      <button type="button" className="palette-button" onClick={onFlipBoard} title="Flip board (F)">
        <span aria-hidden="true">⇅</span><span>Flip</span>
      </button>
      {drawOfferFromOpponent ? (
        <>
          <button type="button" className="palette-button primary" onClick={onAcceptDraw} disabled={gameOver || !liveView} title="Accept draw">
            <span>Accept ½</span>
          </button>
          <button type="button" className="palette-button" onClick={onDeclineDraw} disabled={gameOver || !liveView} title="Decline draw">
            <span>Decline</span>
          </button>
        </>
      ) : (
        <button
          type="button"
          className="palette-button"
          onClick={() => request("Offer a draw?", onOfferDraw)}
          disabled={gameOver || drawOfferPending || !liveView}
          title="Offer draw"
        >
          <span aria-hidden="true">½</span><span>Draw</span>
        </button>
      )}
      <button
        type="button"
        className="palette-button danger"
        onClick={() => request("Resign this game?", onResign)}
        disabled={gameOver || !liveView}
        title="Resign"
      >
        <span aria-hidden="true">⚑</span><span>Resign</span>
      </button>
      {liveView && (onPauseClock || onResumeClock) && (
        <button
          type="button"
          className="palette-button"
          onClick={clockRunning ? onPauseClock : onResumeClock}
          disabled={gameOver}
          title={clockRunning ? "Pause clock" : "Resume clock"}
        >
          <span>{clockRunning ? "⏸" : "▶"}</span>
        </button>
      )}
      <span className="palette-separator" />
      <button
        type="button"
        className={`palette-button ${activeTab === "moves" ? "active-tab" : ""}`}
        onClick={() => onToggleTab?.("moves")}
        title="Move history"
      >
        <span>Moves</span>
      </button>
      <button
        type="button"
        className={`palette-button ${activeTab === "settings" ? "active-tab" : ""}`}
        onClick={onSettings}
        title="Settings"
      >
        <span aria-hidden="true">⚙</span>
      </button>
      <button type="button" className="palette-button" onClick={onFullscreen} title="Toggle fullscreen">
        <span aria-hidden="true">⛶</span>
      </button>
    </div>
  );
}

export type { GameControlsProps };
