import type { ReactNode } from "react";
import type { PlayerInfo as PlayerInfoType } from "@/types";
import { ChessPiece } from "@/components/ChessPiece";

interface PlayerInfoProps {
  side: "white" | "black";
  player: PlayerInfoType;
  active: boolean;
  check?: boolean;
  captured?: { symbol: string; ply?: number }[];
  materialDiff?: number;
  clock?: ReactNode;
}

export function PlayerInfo({ side, player, active, check, captured = [], materialDiff = 0, clock }: PlayerInfoProps) {
  const isWhite = side === "white";
  const initial = player.name.trim().charAt(0).toUpperCase() || (isWhite ? "W" : "B");

  return (
    <div className="player-row" data-side={side}>
      <div className="player-identity">
        <div className={`player-avatar ${isWhite ? "" : "black-piece"}`} aria-hidden="true">{initial}</div>
        <div className="player-copy">
          <div className="player-name">{player.name}</div>
          <div className="player-meta">
            {isWhite ? "White" : "Black"} · {player.rating} · {" "}
            {check ? <span className="turn-flag" style={{ display: "inline-flex", color: "var(--gm-chess-check)" }}>Check</span> : active ? <span className="turn-flag" style={{ display: "inline-flex" }}>To move</span> : "Waiting"}
          </div>
        </div>
      </div>

      <div className="player-captures" aria-label={`${isWhite ? "White" : "Black"} captured pieces`}>
        {captured.map((piece, index) => (
          <ChessPiece
            key={`${piece.symbol}-${piece.ply ?? index}`}
            symbol={piece.symbol}
            className="captured-mini"
            alt={piece.symbol}
          />
        ))}
        {materialDiff > 0 && <span className="material-diff">+{materialDiff}</span>}
      </div>

      {clock}
    </div>
  );
}

export type { PlayerInfoProps };
