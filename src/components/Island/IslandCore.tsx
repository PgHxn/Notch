import { useState, useRef, useEffect, useLayoutEffect, useCallback } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { getCurrentWebview } from "@tauri-apps/api/webview";
import {
  Music2,
  Bell,
  SlidersHorizontal,
  Cpu,
  FolderArchive,
  ListChecks,
  ArrowUpRight,
} from "lucide-react";
import type { XenaSlot } from "./xenaSlot";
import { useIslandState } from "../../hooks/useIslandState";
import { useSpotifyMedia } from "../../hooks/useSpotifyMedia";
import { useHudState } from "../../hooks/useHudState";
import { useWeather } from "../../hooks/useWeather";
import { COMMANDS, EVENTS, type WidgetTab, type LaptopNotification, type TodoItem } from "../../types";
import { useLyrics } from "../../hooks/useLyrics";
import NotchClosed from "./NotchClosed";
import MusicWidget from "../widgets/MusicWidget";
import NotifWidget from "../widgets/NotifWidget";
import ControlWidget from "../widgets/ControlWidget";
import SystemWidget from "../widgets/SystemWidget";
import ShelfWidget from "../widgets/ShelfWidget";
import TodoWidget from "../widgets/TodoWidget";
import { useTodos } from "../../hooks/useTodos";
import { WeatherIcon } from "../common/LucideIcons";
import NowBarWave from "../common/NowBarWave";
import WeatherBackdrop, {
  WEATHER_PREVIEW_ORDER,
  resolveWeatherScene,
  type WeatherScene,
} from "../common/WeatherBackdrop";

const WEATHER_BG_STORAGE_KEY = "windows_island_weather_bg_enabled";
const LYRICS_STORAGE_KEY = "windows_island_lyrics_enabled";

interface TabItem {
  id: WidgetTab;
  Icon: React.ComponentType<{ size?: number; className?: string }>;
  label: string;
}

const TABS: TabItem[] = [
  { id: "music",   Icon: Music2, label: "Musik" },
  { id: "notif",   Icon: Bell, label: "Notifikasi" },
  { id: "control", Icon: SlidersHorizontal, label: "Control" },
  { id: "system",  Icon: Cpu, label: "Sistem" },
  { id: "todo",    Icon: ListChecks, label: "Tugas" },
  { id: "shelf",   Icon: FolderArchive, label: "File" },
];

export default function IslandCore({ ext }: { ext?: XenaSlot }) {
  const {
    state,
    activeTab,
    setActiveTab,
    expand,
    collapse,
  } = useIslandState();

  const {
    media,
    position,
    togglePlay,
    nextTrack,
    prevTrack,
    seek,
    setIsScrubbing,
  } = useSpotifyMedia();

  const { weather, formattedShort, weatherWebUrl, refreshWeather } = useWeather();

  const { hud, isHudActive, dismissHud, showHud } = useHudState();

  const todoApi = useTodos(
    useCallback(
      (todo: TodoItem, overdueMs: number) => {
        showHud({
          kind: "notification",
          title: "Pengingat Tugas",
          subtitle: overdueMs > 60000 ? `${todo.text} (terlambat)` : todo.text,
          icon: "calendar",
          accent: "#3e91ff",
          status: "new",
        });
      },
      [showHud]
    )
  );

  // Beri akses ke daftar Tugas untuk slot ext (aksi Xena). Selalu membaca state terbaru lewat ref.
  const todoRef = useRef(todoApi);
  todoRef.current = todoApi;
  const bindHost = ext?.bindHost;
  useEffect(() => {
    if (!bindHost) return;
    bindHost({
      todos: {
        list: () => todoRef.current.todos,
        add: (input) => todoRef.current.add(input),
        setDone: (id, done) => todoRef.current.update(id, { done }),
      },
    });
    return () => bindHost(null);
  }, [bindHost]);

  const [lyricsEnabled, setLyricsEnabled] = useState<boolean>(() => {
    try {
      const saved = localStorage.getItem(LYRICS_STORAGE_KEY);
      return saved === null ? true : saved === "true";
    } catch {
      return true;
    }
  });

  const handleToggleLyrics = useCallback(() => {
    setLyricsEnabled((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(LYRICS_STORAGE_KEY, String(next));
      } catch {}
      return next;
    });
  }, []);

  const lyricsData = useLyrics(
    lyricsEnabled ? media.title : "",
    lyricsEnabled ? media.artist : "",
    position,
    media.duration,
    media.isPlaying
  );
  const currentLine = lyricsEnabled ? lyricsData.currentLine : null;
  const hasLyrics = lyricsEnabled && lyricsData.hasLyrics;

  const [isNotifFull, setIsNotifFull] = useState(false);
  const [isControlDetail, setIsControlDetail] = useState(false);
  const [isHidden, setIsHidden] = useState(false);
  const [isDodged, setIsDodged] = useState(false);
  const [notifs, setNotifs] = useState<LaptopNotification[]>([]);
  const isDodgedRef = useRef(false);
  const appBehindRef = useRef(false);
  const isHiddenRef = useRef(false);
  isDodgedRef.current = isDodged;
  isHiddenRef.current = isHidden;
  const [weatherBgEnabled, setWeatherBgEnabled] = useState<boolean>(() => {
    try {
      const saved = localStorage.getItem(WEATHER_BG_STORAGE_KEY);
      return saved === null ? true : saved === "true";
    } catch {
      return true;
    }
  });
  const [weatherPreviewScene, setWeatherPreviewScene] = useState<WeatherScene | "auto">("auto");
  const leaveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const todoFormOpenRef = useRef(false);
  const [xenaOpen, setXenaOpen] = useState(false);
  const xenaLockRef = useRef(false);
  xenaLockRef.current = Boolean(ext?.lock);
  const xenaWantsOpen = Boolean(ext?.wantsOpen);
  const xenaHudOn = Boolean(ext?.hud);
  const isCollapseLocked = () => todoFormOpenRef.current || xenaLockRef.current;

  const handleToggleWeatherBg = useCallback(() => {
    setWeatherBgEnabled((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(WEATHER_BG_STORAGE_KEY, String(next));
      } catch {}
      return next;
    });
  }, []);

  const handleCycleWeatherPreview = useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setWeatherPreviewScene((curr) => {
      const idx = WEATHER_PREVIEW_ORDER.indexOf(curr);
      return WEATHER_PREVIEW_ORDER[(idx + 1) % WEATHER_PREVIEW_ORDER.length];
    });
  }, []);

  const resolvedWeather = resolveWeatherScene(weather, weatherPreviewScene);

  // Segarkan cuaca real-time otomatis saat notch dibuka jika data lebih dari 2 menit
  useEffect(() => {
    if (state === "expanded" && Date.now() - weather.lastUpdated > 2 * 60 * 1000) {
      refreshWeather();
    }
  }, [state, weather.lastUpdated, refreshWeather]);

  // ── Animasi geser halus tab bar (sliding pill) & arah perpindahan halaman ──
  const tabsListRef = useRef<HTMLDivElement | null>(null);
  const tabBtnRefs = useRef<Partial<Record<WidgetTab, HTMLButtonElement | null>>>({});
  const prevTabRef = useRef<WidgetTab>(activeTab);
  const [tabDir, setTabDir] = useState<"forward" | "backward" | "none">("none");
  const [tabSlider, setTabSlider] = useState<{
    left: number;
    width: number;
    ready: boolean;
    animate: boolean;
  }>({ left: 0, width: 0, ready: false, animate: false });

  const isNotchHidden = isHidden && !isHudActive;

  const fetchNotifications = useCallback(() => {
    invoke<LaptopNotification[]>(COMMANDS.GET_LAPTOP_NOTIFICATIONS)
      .then((data) => {
        if (Array.isArray(data)) {
          setNotifs(data);
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    fetchNotifications();

    let unlisten: (() => void) | undefined;
    listen<LaptopNotification[]>(EVENTS.NOTIFICATIONS_UPDATED, (event) => {
      if (Array.isArray(event.payload)) {
        // Pertahankan status 'sudah dibaca' pada notifikasi yang sudah dilihat sebelumnya
        setNotifs((prevList) => {
          const readIds = new Set(prevList.filter((n) => !n.unread).map((n) => n.id));
          return event.payload.map((item) => ({
            ...item,
            unread: readIds.has(item.id) ? false : item.unread,
          }));
        });
      }
    }).then((fn) => {
      unlisten = fn;
    });

    return () => {
      if (unlisten) unlisten();
    };
  }, [fetchNotifications]);

  const unreadNotifsCount = notifs.filter((n) => n.unread).length;

  // Segarkan notifikasi saat notch dibuka atau berpindah ke tab notifikasi
  useEffect(() => {
    if (state === "expanded" || activeTab === "notif") {
      fetchNotifications();
    }
  }, [state, activeTab, fetchNotifications]);

  const safeCollapse = useCallback(() => {
    setXenaOpen(false);
    setIsNotifFull(false);
    setIsControlDetail(false);
    collapse();
  }, [collapse]);

  const [isDraggingFile, setIsDraggingFile] = useState(false);
  const [droppedPaths, setDroppedPaths] = useState<string[]>([]);
  const wasOpenedByDragRef = useRef(false);

  const isWeatherBgVisible =
    weatherBgEnabled &&
    (state === "expanded" ||
      (state === "idle" && !media.isPlaying && !isHudActive && !isDraggingFile));

  const stateRef = useRef(state);
  stateRef.current = state;
  const activeTabRef = useRef(activeTab);
  activeTabRef.current = activeTab;

  // Global Drag and Drop Listener dari Windows Explorer via Tauri Webview Event
  useEffect(() => {
    let unlisten: (() => void) | undefined;

    const setupDragDrop = async () => {
      try {
        const webview = getCurrentWebview();
        unlisten = await webview.onDragDropEvent((event) => {
          const { payload } = event;
          if (payload.type === "enter") {
            if (leaveTimerRef.current) {
              clearTimeout(leaveTimerRef.current);
              leaveTimerRef.current = null;
            }
            setIsDraggingFile(true);
            if (stateRef.current === "idle") {
              wasOpenedByDragRef.current = true;
            }
            expand("shelf");
          } else if (payload.type === "over") {
            if (leaveTimerRef.current) {
              clearTimeout(leaveTimerRef.current);
              leaveTimerRef.current = null;
            }
            setIsDraggingFile(true);
          } else if (payload.type === "drop") {
            if (leaveTimerRef.current) {
              clearTimeout(leaveTimerRef.current);
              leaveTimerRef.current = null;
            }
            setIsDraggingFile(false);
            wasOpenedByDragRef.current = false;
            if (payload.paths && payload.paths.length > 0) {
              expand("shelf");
              setDroppedPaths(payload.paths);
            }
          } else if (payload.type === "leave") {
            setIsDraggingFile(false);
            if (wasOpenedByDragRef.current) {
              wasOpenedByDragRef.current = false;
              if (leaveTimerRef.current) {
                clearTimeout(leaveTimerRef.current);
              }
              leaveTimerRef.current = setTimeout(() => {
                safeCollapse();
              }, 500);
            }
          }
        });
      } catch (err) {
        console.warn("Native drag-drop tidak tersedia atau gagal dipasang:", err);
      }
    };

    setupDragDrop();

    return () => {
      if (unlisten) unlisten();
    };
  }, [expand, safeCollapse]);

  useEffect(() => {
    invoke<boolean>(COMMANDS.GET_NOTCH_HIDDEN)
      .then((val) => setIsHidden(Boolean(val)))
      .catch(() => {});

    let unlisten: (() => void) | undefined;
    listen<boolean>(EVENTS.NOTCH_VISIBILITY_CHANGED, (event) => {
      setIsHidden(event.payload);
      if (event.payload) {
        safeCollapse();
      }
    }).then((fn) => {
      unlisten = fn;
    });

    const handleKeyDown = (e: KeyboardEvent) => {
      if (
        e.altKey &&
        (e.key === "n" || e.key === "N" || e.code === "KeyN") &&
        !e.ctrlKey &&
        !e.shiftKey
      ) {
        e.preventDefault();
        invoke(COMMANDS.TOGGLE_NOTCH_HIDDEN).catch(() => {});
      }
    };
    window.addEventListener("keydown", handleKeyDown);

    return () => {
      if (unlisten) unlisten();
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [safeCollapse]);

  // Dynamic Window Sizing saat notch idle agar bounding box pas 1:1 tanpa zona transparan pengganggu klik
  useEffect(() => {
    if (state !== "idle") return;

    let idleVariant = "normal";
    if (isHudActive && hud) {
      if (hud.kind === "notification") {
        idleVariant = "hud-notif";
      } else {
        idleVariant = "hud";
      }
    } else if (xenaHudOn) {
      idleVariant = "hud";
    } else if (hasLyrics && currentLine) {
      const is2Lines = currentLine.length > 22;
      if (is2Lines) {
        idleVariant = unreadNotifsCount > 0 ? "lyrics-2-notif" : "lyrics-2";
      } else {
        idleVariant = unreadNotifsCount > 0 ? "lyrics-1-notif" : "lyrics-1";
      }
    }

    invoke(COMMANDS.UPDATE_ISLAND_SIZE, { state: "idle", tab: idleVariant }).catch(() => {});
  }, [state, hasLyrics, currentLine, unreadNotifsCount, isHudActive, hud, xenaHudOn]);

  // Kartu Izin Xena: paksa poni terbuka di panel Xena dan jangan menutup sebelum diputuskan.
  useEffect(() => {
    if (!xenaWantsOpen) return;
    if (leaveTimerRef.current) {
      clearTimeout(leaveTimerRef.current);
      leaveTimerRef.current = null;
    }
    setXenaOpen(true);
    if (stateRef.current !== "expanded") expand();
  }, [xenaWantsOpen, expand]);

  // Ukuran jendela mengikuti panel Xena (buka/tutup).
  useEffect(() => {
    if (!ext || state !== "expanded") return;
    invoke(COMMANDS.UPDATE_ISLAND_SIZE, {
      state: "expanded",
      tab: xenaOpen
        ? ext!.panelTab
        : activeTab === "notif" && isNotifFull
        ? "notif-full"
        : activeTab === "control" && isControlDetail
        ? "control-detail"
        : activeTab,
    }).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [xenaOpen, state]);

  const handleNotifFullChange = (full: boolean) => {
    setIsNotifFull(full);
    if (state === "expanded") {
      try {
        invoke(COMMANDS.UPDATE_ISLAND_SIZE, {
          state: "expanded",
          tab: full ? "notif-full" : "notif",
        }).catch(() => {});
      } catch {}
    }
  };

  const handleControlDetailChange = (detail: boolean) => {
    setIsControlDetail(detail);
    if (state === "expanded") {
      try {
        invoke(COMMANDS.UPDATE_ISLAND_SIZE, {
          state: "expanded",
          tab: detail ? "control-detail" : "control",
        }).catch(() => {});
      } catch {}
    }
  };

  const handleTabChange = (tabId: WidgetTab) => {
    if (tabId === activeTab && !xenaOpen) return;
    setXenaOpen(false);
    const prevIdx = TABS.findIndex((t) => t.id === activeTab);
    const nextIdx = TABS.findIndex((t) => t.id === tabId);
    if (prevIdx !== -1 && nextIdx !== -1) {
      setTabDir(nextIdx > prevIdx ? "forward" : "backward");
    }
    prevTabRef.current = tabId;

    if (tabId !== "notif") {
      setIsNotifFull(false);
    }
    if (tabId !== "control") {
      setIsControlDetail(false);
    }
    setActiveTab(tabId);
  };

  // Sinkronkan arah jika activeTab berubah dari luar (mis. klik notifikasi HUD)
  useEffect(() => {
    if (prevTabRef.current !== activeTab) {
      if (state === "expanded") {
        const prevIdx = TABS.findIndex((t) => t.id === prevTabRef.current);
        const nextIdx = TABS.findIndex((t) => t.id === activeTab);
        if (prevIdx !== -1 && nextIdx !== -1) {
          setTabDir(nextIdx > prevIdx ? "forward" : "backward");
        }
      } else {
        setTabDir("none");
      }
      prevTabRef.current = activeTab;
    }
  }, [activeTab, state]);

  // Reset arah & status slider saat poni menutup agar bukaan berikutnya langsung pas tanpa meluncur dari kiri
  useEffect(() => {
    if (state === "idle") {
      setTabDir("none");
      setTabSlider((prev) => (prev.ready ? { ...prev, ready: false, animate: false } : prev));
    }
  }, [state]);

  // Ukur posisi tombol tab aktif untuk animasi geser pill Samsung Blue
  useLayoutEffect(() => {
    if (state !== "expanded") return;

    let rafId: number | null = null;
    const measure = () => {
      const btn = tabBtnRefs.current[activeTab];
      if (!btn) return;
      const left = btn.offsetLeft;
      const width = btn.offsetWidth;
      setTabSlider((prev) => {
        if (!prev.ready) {
          rafId = requestAnimationFrame(() => {
            setTabSlider((curr) => (curr.ready ? { ...curr, animate: true } : curr));
          });
          return { left, width, ready: true, animate: false };
        }
        if (prev.left === left && prev.width === width) return prev;
        return { ...prev, left, width, ready: true };
      });
    };

    measure();

    const listEl = tabsListRef.current;
    let observer: ResizeObserver | null = null;
    if (listEl && typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver(() => measure());
      observer.observe(listEl);
    }

    return () => {
      if (rafId !== null) cancelAnimationFrame(rafId);
      observer?.disconnect();
    };
  }, [state, activeTab, unreadNotifsCount]);

  // Listener Opsi A Smart Auto-Minggir dari native Rust monitor
  useEffect(() => {
    let unlistenDodge: (() => void) | undefined;
    let unlistenAppBehind: (() => void) | undefined;
    let unlistenEdgeExpand: (() => void) | undefined;

    listen<boolean>(EVENTS.NOTCH_DODGE_CHANGED, (event) => {
      const dodged = Boolean(event.payload);
      isDodgedRef.current = dodged;
      setIsDodged(dodged);
    }).then((fn) => {
      unlistenDodge = fn;
    });

    listen<boolean>(EVENTS.NOTCH_APP_BEHIND_CHANGED, (event) => {
      appBehindRef.current = Boolean(event.payload);
    }).then((fn) => {
      unlistenAppBehind = fn;
    });

    listen<boolean>(EVENTS.NOTCH_EDGE_EXPAND, () => {
      if (isHiddenRef.current) return;
      if (leaveTimerRef.current) {
        clearTimeout(leaveTimerRef.current);
        leaveTimerRef.current = null;
      }
      isDodgedRef.current = false;
      setIsDodged(false);
      if (stateRef.current === "idle") {
        expand();
      }
    }).then((fn) => {
      unlistenEdgeExpand = fn;
    });

    return () => {
      if (unlistenDodge) unlistenDodge();
      if (unlistenAppBehind) unlistenAppBehind();
      if (unlistenEdgeExpand) unlistenEdgeExpand();
    };
  }, [expand]);

  // Hover untuk membuka notch (adaptif Opsi A Smart Auto-Minggir)
  const handleMouseEnter = (e: React.MouseEvent) => {
    if (isNotchHidden || isDodgedRef.current) return;
    if (leaveTimerRef.current) {
      clearTimeout(leaveTimerRef.current);
      leaveTimerRef.current = null;
    }
    if (state === "idle") {
      // Jika ada jendela aplikasi di belakang notch (Chrome, VS Code, dll.)
      // dan kursor masuk ke badan notch (bukan tepi paling atas), biarkan Smart Dodge meminggirkannya
      if (
        appBehindRef.current &&
        !isDraggingFile &&
        hud?.kind !== "notification" &&
        e.clientY > 3
      ) {
        return;
      }
      expand();
    }
  };

  // Mouse leave menutup notch kembali ke bezel
  const handleMouseLeave = () => {
    if (state === "expanded" && !isCollapseLocked()) {
      if (leaveTimerRef.current) {
        clearTimeout(leaveTimerRef.current);
      }
      leaveTimerRef.current = setTimeout(() => {
        if (!isCollapseLocked()) safeCollapse();
      }, 450);
    }
  };

  // Auto-collapse ketika kursor meninggalkan jendela browser atau jendela kehilangan fokus
  useEffect(() => {
    if (state !== "expanded") return;

    const handleWindowMouseOut = (e: MouseEvent) => {
      // e.relatedTarget === null menandakan kursor telah keluar dari seluruh batas window
      if (!e.relatedTarget && !isCollapseLocked()) {
        if (leaveTimerRef.current) {
          clearTimeout(leaveTimerRef.current);
        }
        leaveTimerRef.current = setTimeout(() => {
          if (!isCollapseLocked()) safeCollapse();
        }, 450);
      }
    };

    const handleBlur = () => {
      // Saat pengguna mengklik aplikasi lain atau area desktop
      if (isCollapseLocked()) return;
      if (leaveTimerRef.current) {
        clearTimeout(leaveTimerRef.current);
      }
      leaveTimerRef.current = setTimeout(() => {
        if (!isCollapseLocked()) safeCollapse();
      }, 250);
    };

    window.addEventListener("mouseout", handleWindowMouseOut);
    window.addEventListener("blur", handleBlur);

    return () => {
      window.removeEventListener("mouseout", handleWindowMouseOut);
      window.removeEventListener("blur", handleBlur);
    };
  }, [state, safeCollapse]);

  const handleBackdropClick = () => {
    if (state === "expanded" && !xenaWantsOpen) {
      if (leaveTimerRef.current) {
        clearTimeout(leaveTimerRef.current);
        leaveTimerRef.current = null;
      }
      safeCollapse();
    }
  };

  const handleNativeDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (!isDraggingFile) {
      setIsDraggingFile(true);
    }
  };

  const handleNativeDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
  };

  const handleNativeDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDraggingFile(false);
    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      const paths: string[] = [];
      for (let i = 0; i < e.dataTransfer.files.length; i++) {
        const file = e.dataTransfer.files[i];
        const p = (file as any).path || (file as any).webkitRelativePath;
        if (p) paths.push(p);
      }
      if (paths.length > 0) {
        expand("shelf");
        setDroppedPaths(paths);
      }
    }
  };

  return (
    <div
      className="app-root"
      data-state={state}
      onClick={handleBackdropClick}
      onDragOver={handleNativeDragOver}
      onDragLeave={handleNativeDragLeave}
      onDrop={handleNativeDrop}
    >
      <div
        className="poni-notch-container"
        data-state={state}
        data-hud={
          isHudActive
            ? hud?.kind === "notification"
              ? "notification"
              : "active"
            : "idle"
        }
        data-hidden={isNotchHidden ? "true" : "false"}
        data-dodged={isDodged && state === "idle" && !isNotchHidden ? "true" : "false"}
        data-weather-bg={isWeatherBgVisible ? "true" : "false"}
        data-weather-tone={resolvedWeather.tone}
        data-tab={
          xenaOpen
            ? ext!.panelTab
            : activeTab === "notif" && isNotifFull
            ? "notif-full"
            : activeTab === "control" && isControlDetail
            ? "control-detail"
            : activeTab === "todo"
            ? "todo"
            : activeTab
        }
        onMouseEnter={handleMouseEnter}
        onMouseLeave={handleMouseLeave}
        onDragOver={handleNativeDragOver}
        onDragLeave={handleNativeDragLeave}
        onDrop={handleNativeDrop}
        onClick={(e) => {
          e.stopPropagation();
          if (isNotchHidden) return;
          if (hud?.kind === "notification") {
            if (hud.title) {
              invoke(COMMANDS.OPEN_NOTIFICATION_APP, {
                appName: hud.title,
                appId: null,
                notificationId: null,
              }).catch(() => {});
            }
            setActiveTab("notif");
            dismissHud();
          }
          if (state !== "expanded") expand();
        }}
      >
        {/* ── State 1: Notch Tertutup (Idle di Bezel Layar atau HUD Aktif) ── */}
        {state === "idle" && ext?.hud && !isHudActive && !isDraggingFile && (
          <div className="notch-closed ext-hud-host">{ext.hud}</div>
        )}
        {state === "idle" && !(ext?.hud && !isHudActive && !isDraggingFile) && (
          <NotchClosed
            media={media}
            hud={hud}
            position={position}
            currentLine={currentLine}
            hasLyrics={hasLyrics}
            unreadCount={unreadNotifsCount}
            weather={weather}
            weatherShort={formattedShort}
            weatherBgEnabled={weatherBgEnabled}
            weatherPreviewScene={weatherPreviewScene}
            isDraggingFile={isDraggingFile}
            lyricsEnabled={lyricsEnabled}
            onOpenNotif={() => {
              setActiveTab("notif");
              expand();
            }}
          />
        )}

        {/* ── State 2: Notch Terbuka (Kartu Poni Interaktif Lengkap) ── */}
        {state === "expanded" && (
          <div className="poni-expanded-card">
            {/* ── Latar Dinamis One UI: Latar Cuaca aktif di semua 5 tab (termasuk Musik); jika nonaktif pakai Gelombang Now Bar ── */}
            {weatherBgEnabled ? (
              <WeatherBackdrop
                variant="expanded"
                weather={weather}
                overrideScene={weatherPreviewScene}
              />
            ) : (
              activeTab !== "music" && (
                <NowBarWave
                  variant="expanded"
                  isPlaying={media.isPlaying}
                />
              )
            )}

            {/* ── Module Tabs Header ── */}
            <div className="poni-tabs-header">
              <div className="poni-tabs-list" ref={tabsListRef}>
                {tabSlider.ready && !xenaOpen && (
                  <span
                    className={`poni-tab-slider ${tabSlider.animate ? "animate" : ""}`}
                    style={{
                      width: `${tabSlider.width}px`,
                      transform: `translate3d(${tabSlider.left}px, 0, 0)`,
                    }}
                    aria-hidden="true"
                  />
                )}
                {TABS.map((tab) => {
                  const Icon = tab.Icon;
                  return (
                    <button
                      key={tab.id}
                      ref={(el) => {
                        tabBtnRefs.current[tab.id] = el;
                      }}
                      className={`poni-tab-btn ${activeTab === tab.id && !xenaOpen ? "active" : ""}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        handleTabChange(tab.id);
                      }}
                    >
                      <span className="poni-tab-icon">
                        <Icon size={13} />
                      </span>
                      <span className="poni-tab-label">{tab.label}</span>
                      {tab.id === "notif" && unreadNotifsCount > 0 && (
                        <span className="poni-tab-unread-pill">{unreadNotifsCount}</span>
                      )}
                      {tab.id === "todo" && todoApi.activeCount > 0 && (
                        <span
                          className={`poni-tab-unread-pill ${
                            todoApi.overdueCount > 0 ? "is-alert" : ""
                          }`}
                        >
                          {todoApi.activeCount}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
              {ext?.renderOrb({ open: xenaOpen, onToggle: () => setXenaOpen((o) => !o) })}
            </div>

            {/* ── Active Module View ── */}
            <div className="poni-module-content">
              {ext && xenaOpen && (
                <div className="poni-page-stage dir-none">
                  {ext.renderPanel({ onClose: () => setXenaOpen(false) })}
                </div>
              )}
              {!(ext && xenaOpen) && (
              <div key={activeTab} className={`poni-page-stage dir-${tabDir}`}>
                {activeTab === "music" && (
                  <MusicWidget
                    media={media}
                    onTogglePlay={togglePlay}
                    onNext={nextTrack}
                    onPrev={prevTrack}
                    position={position}
                    onSeek={seek}
                    onScrubbingChange={setIsScrubbing}
                    currentLyric={currentLine}
                    lyricsEnabled={lyricsEnabled}
                    onToggleLyrics={handleToggleLyrics}
                  />
                )}
                {activeTab === "notif" && (
                  <NotifWidget
                    notifs={notifs}
                    setNotifs={setNotifs}
                    onRefreshNotifs={fetchNotifications}
                    isFull={isNotifFull}
                    onToggleFull={handleNotifFullChange}
                    onCollapse={safeCollapse}
                  />
                )}
                {activeTab === "control" && (
                  <ControlWidget
                    onDetailChange={handleControlDetailChange}
                    weatherBgEnabled={weatherBgEnabled}
                    onToggleWeatherBg={handleToggleWeatherBg}
                    power={ext?.power}
                  />
                )}
                {activeTab === "system" && <SystemWidget />}
                {activeTab === "todo" && (
                  <TodoWidget
                    todos={todoApi.todos}
                    onAdd={todoApi.add}
                    onUpdate={todoApi.update}
                    onToggle={todoApi.toggle}
                    onRemove={todoApi.remove}
                    onClearDone={todoApi.clearDone}
                    onFormOpenChange={(open) => {
                      todoFormOpenRef.current = open;
                      if (open && leaveTimerRef.current) {
                        clearTimeout(leaveTimerRef.current);
                        leaveTimerRef.current = null;
                      }
                    }}
                  />
                )}
                {activeTab === "shelf" && (
                  <ShelfWidget
                    externalDroppedPaths={droppedPaths}
                    onClearDroppedPaths={() => setDroppedPaths([])}
                    isDraggingOver={isDraggingFile}
                  />
                )}
              </div>
              )}
            </div>

            {/* ── One UI 9 Now Brief Footer Strip ── */}
            <div className="poni-footer-strip">
              <button
                type="button"
                className="poni-footer-weather"
                onClick={(e) => {
                  e.stopPropagation();
                  if (weatherPreviewScene !== "auto") {
                    setWeatherPreviewScene("auto");
                  }
                  refreshWeather();
                  invoke(COMMANDS.OPEN_EXTERNAL_URL, { url: weatherWebUrl }).catch(() => {});
                }}
                onContextMenu={handleCycleWeatherPreview}
                title={
                  weatherPreviewScene !== "auto"
                    ? `Mode Preview: ${resolvedWeather.label} (Klik kiri buka cuaca web, klik kanan ganti preview)`
                    : `${weather.city}${weather.region ? `, ${weather.region}` : ""} (${
                        weather.locationSource === "windows"
                          ? `Lokasi Windows ±${weather.locationAccuracy ?? 200}m`
                          : weather.locationSource === "ipv4"
                          ? "Lokasi IPv4"
                          : "Cache"
                      })${
                        weather.lastUpdated > 0
                          ? ` - Update ${new Date(weather.lastUpdated).toLocaleTimeString("id-ID", {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}`
                          : ""
                      } (Klik kiri buka web cuaca, klik kanan preview latar)`
                }
              >
                <WeatherIcon
                  code={weather.weatherCode}
                  isDay={weather.isDay}
                  size={12}
                />
                <span className="poni-footer-temp">{weather.temp}°C</span>
                <span className="poni-footer-loc">{weather.city}</span>
                <span className="poni-footer-cond">
                  {weatherPreviewScene !== "auto"
                    ? `Preview: ${resolvedWeather.label}`
                    : weather.condition}
                </span>
                <ArrowUpRight className="poni-footer-weather-ext" size={11} strokeWidth={2.2} />
              </button>

              <button
                type="button"
                className="poni-footer-shortcut"
                onClick={(e) => {
                  e.stopPropagation();
                  invoke(COMMANDS.TOGGLE_NOTCH_HIDDEN).catch(() => {});
                }}
                title="Sembunyikan Notch saat Nonton Video / Game (Alt + N)"
              >
                Alt + N
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
