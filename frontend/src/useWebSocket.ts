import { useCallback, useEffect, useRef, useState } from "react";
import type { GameStateDTO } from "@/types";

const WS_URL = (import.meta as any).env?.VITE_WS_URL ?? "ws://127.0.0.1:8765/api/ws";

interface UseWebSocketReturn {
  connected: boolean;
  lastMessage: Record<string, unknown> | null;
  send: (message: Record<string, unknown>) => void;
  error: string | null;
}

export function useWebSocket(
  onMessage?: (message: Record<string, unknown>) => void
): UseWebSocketReturn {
  const [connected, setConnected] = useState(false);
  const [lastMessage, setLastMessage] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const cbRef = useRef(onMessage);
  const sendQueue = useRef<Record<string, unknown>[]>([]);
  cbRef.current = onMessage;

  useEffect(() => {
    let disposed = false;
    let retryTimer: number | undefined;
    let attempts = 0;

    const connect = () => {
      if (disposed) return;
      let ws: WebSocket;
      try {
        ws = new WebSocket(WS_URL);
      } catch {
        setError("Unable to create WebSocket connection");
        scheduleRetry();
        return;
      }
      wsRef.current = ws;

      ws.onopen = () => {
        attempts = 0;
        setConnected(true);
        setError(null);
        while (sendQueue.current.length) {
          const queued = sendQueue.current.shift();
          if (queued && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify(queued));
          }
        }
      };

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data) as Record<string, unknown>;
          setLastMessage(msg);
          cbRef.current?.(msg);
        } catch {
          // ignore malformed messages
        }
      };

      ws.onerror = () => {
        setError("WebSocket error");
        setConnected(false);
      };

      ws.onclose = () => {
        setConnected(false);
        wsRef.current = null;
        scheduleRetry();
      };
    };

    const scheduleRetry = () => {
      if (disposed) return;
      attempts += 1;
      const delay = Math.min(10000, 800 * 2 ** Math.min(attempts, 4));
      retryTimer = window.setTimeout(connect, delay);
    };

    connect();

    return () => {
      disposed = true;
      if (retryTimer !== undefined) window.clearTimeout(retryTimer);
      sendQueue.current = [];
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, []);

  const send = useCallback((message: Record<string, unknown>) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(message));
    } else {
      sendQueue.current.push(message);
    }
  }, []);

  return { connected, lastMessage, send, error };
}

export type { GameStateDTO };
