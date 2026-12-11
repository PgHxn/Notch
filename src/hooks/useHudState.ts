import { useState, useEffect, useRef, useCallback } from "react";
import { listen } from "@tauri-apps/api/event";

export interface HudData {
  kind: "volume" | "brightness" | "microphone" | "toggle" | "notification";
  value?: number; // 0 - 100
  isMuted?: boolean;
  title?: string;
  subtitle?: string;
  icon?: string;
  status?: string;
  accent?: string;
}

interface HudEventPayload {
  kind: "volume" | "brightness" | "microphone" | "toggle" | "notification";
  value: number;
  is_muted?: boolean;
  title?: string;
  subtitle?: string;
  icon?: string;
  status?: string;
  accent?: string;
}

export function useHudState() {
  const [hud, setHud] = useState<HudData | null>(null);
  const hudTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const dismissHud = useCallback(() => {
    if (hudTimerRef.current) {
      clearTimeout(hudTimerRef.current);
      hudTimerRef.current = null;
    }
    setHud(null);
  }, []);

  const showHud = useCallback((data: HudData) => {
    setHud(data);

    if (hudTimerRef.current) {
      clearTimeout(hudTimerRef.current);
    }

    // Tampilkan selama 4.5 detik untuk notifikasi seperti di HP, atau 2 detik untuk slider/toggle biasa
    const duration = data.kind === "notification" ? 4500 : 2000;
    hudTimerRef.current = setTimeout(() => {
      setHud(null);
    }, duration);
  }, []);

  useEffect(() => {
    let unlisten: (() => void) | undefined;

    // Listen event real-time dari Windows hook & poller Rust
    listen<HudEventPayload>("hud-event", (event) => {
      if (event.payload) {
        showHud({
          kind: event.payload.kind,
          value: event.payload.value,
          isMuted: event.payload.is_muted,
          title: event.payload.title,
          subtitle: event.payload.subtitle,
          icon: event.payload.icon,
          status: event.payload.status,
          accent: event.payload.accent,
        });
      }
    }).then((fn) => {
      unlisten = fn;
    });

    return () => {
      if (unlisten) unlisten();
      if (hudTimerRef.current) clearTimeout(hudTimerRef.current);
    };
  }, [showHud]);

  return {
    hud,
    isHudActive: hud !== null,
    showHud,
    dismissHud,
  };
}
