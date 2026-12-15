import { useCallback, useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";

export type XenaStatus =
  | "offline"
  | "idle"
  | "listening"
  | "thinking"
  | "speaking"
  | "awaiting_approval";

const KNOWN: XenaStatus[] = ["offline", "idle", "listening", "thinking", "speaking", "awaiting_approval"];
const RETRY_MIN = 2000;
const RETRY_MAX = 15000;
const PING_EVERY = 20000;

interface XenaSession {
  port: number;
  token: string;
}

/** notch = jendela utama (menampilkan izin + menjalankan aksi); settings = jendela Pengaturan. */
export type XenaRole = "notch" | "settings";

// Koneksi WebSocket ke Xena Core lokal. Auto-reconnect ringan dengan backoff.
export function useXena(onEvent?: (msg: Record<string, unknown>) => void, role?: XenaRole, enabled = true) {
  const [status, setStatus] = useState<XenaStatus>("offline");
  const wsRef = useRef<WebSocket | null>(null);
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;
  const roleRef = useRef(role);
  roleRef.current = role;

  useEffect(() => {
    if (!enabled) {
      setStatus("offline");
      return;
    }
    let disposed = false;
    let retry = RETRY_MIN;
    let timer: number | undefined;
    let ping: number | undefined;

    const scheduleRetry = () => {
      if (disposed) return;
      timer = window.setTimeout(connect, retry);
      retry = Math.min(retry * 2, RETRY_MAX);
    };

    const connect = async () => {
      let session: XenaSession;
      try {
        session = await invoke<XenaSession>("xena_session");
      } catch {
        setStatus("offline");
        scheduleRetry();
        return;
      }
      if (disposed) return;

      const ws = new WebSocket(`ws://127.0.0.1:${session.port}/ws`);
      wsRef.current = ws;

      ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token: session.token, role: roleRef.current }));
      ws.onmessage = (ev) => {
        let msg: { type?: string; state?: string };
        try {
          msg = JSON.parse(ev.data);
        } catch {
          return;
        }
        onEventRef.current?.(msg as Record<string, unknown>);
        if ((msg.type === "ready" || msg.type === "state") && KNOWN.includes(msg.state as XenaStatus)) {
          if (msg.type === "ready") retry = RETRY_MIN;
          setStatus(msg.state as XenaStatus);
        }
      };
      ws.onclose = () => {
        window.clearInterval(ping);
        wsRef.current = null;
        setStatus("offline");
        scheduleRetry();
      };
      ws.onerror = () => ws.close();

      ping = window.setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "ping" }));
      }, PING_EVERY);
    };

    connect();
    return () => {
      disposed = true;
      window.clearTimeout(timer);
      window.clearInterval(ping);
      wsRef.current?.close();
    };
  }, [enabled]);

  const send = useCallback((payload: object) => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(payload));
  }, []);

  return { status, send };
}
