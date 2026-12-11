import { useState, useCallback, useRef } from "react";
import { invoke } from "@tauri-apps/api/core";
import { COMMANDS, type IslandState, type WidgetTab } from "../types";

function syncWindowSize(state: IslandState, tab?: WidgetTab) {
  try {
    invoke(COMMANDS.UPDATE_ISLAND_SIZE, { state, tab }).catch(() => {});
  } catch {
    // running in pure browser
  }
}

/**
 * Hook state machine untuk island.
 * Mengelola state idle → peek → expanded dan widget aktif.
 * Mendukung dynamic per-tab window sizing.
 */
export function useIslandState() {
  const [state, setState] = useState<IslandState>("idle");
  const [activeTab, setActiveTab] = useState<WidgetTab>("music");
  const collapseTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearCollapseTimer = useCallback(() => {
    if (collapseTimerRef.current) {
      clearTimeout(collapseTimerRef.current);
      collapseTimerRef.current = null;
    }
  }, []);

  const expand = useCallback((targetTab?: WidgetTab) => {
    clearCollapseTimer();
    const tabToUse = targetTab || activeTab;
    if (targetTab) {
      setActiveTab(targetTab);
    }
    setState("expanded");
    syncWindowSize("expanded", tabToUse);
  }, [clearCollapseTimer, activeTab]);

  const collapse = useCallback(() => {
    clearCollapseTimer();
    setState("idle");
    syncWindowSize("idle");
  }, [clearCollapseTimer]);

  const switchTab = useCallback((tab: WidgetTab) => {
    setActiveTab(tab);
    if (state === "expanded") {
      syncWindowSize("expanded", tab);
    }
  }, [state]);

  /**
   * Auto-collapse setelah beberapa detik tidak ada interaksi.
   * @param delayMs - delay dalam ms (default 5 detik)
   */
  const scheduleCollapse = useCallback(
    (delayMs = 5000) => {
      clearCollapseTimer();
      collapseTimerRef.current = setTimeout(() => {
        setState("idle");
        syncWindowSize("idle");
      }, delayMs);
    },
    [clearCollapseTimer]
  );

  return {
    state,
    activeTab,
    setActiveTab: switchTab,
    expand,
    collapse,
    scheduleCollapse,
    clearCollapseTimer,
  };
}

