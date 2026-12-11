import { useState, useRef, useEffect, useCallback, useMemo } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import {
  BellOff,
  RotateCw,
  Moon,
  ChevronDown,
  X,
} from "lucide-react";
import { COMMANDS, EVENTS, type LaptopNotification } from "../../types";
import { AppIcon, getAppBrand } from "../common/AppIcon";

interface NotifWidgetProps {
  isFull?: boolean;
  onToggleFull?: (full: boolean) => void;
  onCollapse?: () => void;
  notifs?: LaptopNotification[];
  setNotifs?: React.Dispatch<React.SetStateAction<LaptopNotification[]>>;
  onRefreshNotifs?: () => void;
}

interface NotificationGroup {
  key: string;
  appName: string;
  appId?: string;
  iconBg: string;
  iconSymbol: string;
  items: LaptopNotification[];
  latestTime: string;
  unreadCount: number;
}

function cleanTitle(title: string, appName?: string): string {
  let s = (title || "").trim();
  if (s.startsWith("Antigravity - ")) {
    s = s.replace("Antigravity - ", "");
  }
  return s || appName || "Pemberitahuan";
}

function formatOneUiTime(time: string): string {
  const s = (time || "").trim();
  if (!s) return "";
  // Format jam ala Samsung One UI Indonesia: 08:50 -> 08.50
  return s.replace(/^(\d{1,2}):(\d{2})/, "$1.$2");
}

function getBodyText(item: LaptopNotification): string {
  const msg = (item.message || "").trim();
  if (msg) return msg;
  const title = (item.title || "").trim();
  if (title && title.toLowerCase() !== (item.appName || "").toLowerCase()) {
    return title;
  }
  return "Ketuk untuk membuka aplikasi";
}

function getAvatarTone(name: string): string {
  const tones = ["#272b3d", "#242a3a", "#2b283b", "#232d35", "#2d2934"];
  let hash = 0;
  for (let i = 0; i < name.length; i++) {
    hash = name.charCodeAt(i) + ((hash << 5) - hash);
  }
  return tones[Math.abs(hash) % tones.length];
}

function getInitial(name: string): string {
  const cleaned = name.replace(/[^a-zA-Z0-9]/g, "").trim();
  return (cleaned.charAt(0) || "N").toUpperCase();
}

interface OneUiSinglePillProps {
  item: LaptopNotification;
  brandBg: string;
  isExpanded: boolean;
  onToggleExpand: (id: string, e: React.MouseEvent) => void;
  onOpen: (item: LaptopNotification, e?: React.MouseEvent | React.PointerEvent) => void;
  onDismiss: (id: string, e?: React.MouseEvent | React.PointerEvent) => void;
}

function OneUiSinglePill({
  item,
  brandBg,
  isExpanded,
  onToggleExpand,
  onOpen,
  onDismiss,
}: OneUiSinglePillProps) {
  const [offsetX, setOffsetX] = useState(0);
  const [isDragging, setIsDragging] = useState(false);
  const [isDismissing, setIsDismissing] = useState<"left" | "right" | null>(null);

  const startXRef = useRef<number | null>(null);
  const draggedRef = useRef(false);

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("button")) return;
    startXRef.current = e.clientX;
    draggedRef.current = false;
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (startXRef.current === null) return;
    const dx = e.clientX - startXRef.current;
    if (!draggedRef.current && Math.abs(dx) > 10) {
      draggedRef.current = true;
      setIsDragging(true);
      try {
        e.currentTarget.setPointerCapture(e.pointerId);
      } catch {}
    }
    if (draggedRef.current) {
      setOffsetX(dx);
    }
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (startXRef.current === null) return;
    const dx = e.clientX - startXRef.current;
    startXRef.current = null;

    if (draggedRef.current) {
      setIsDragging(false);
      try {
        e.currentTarget.releasePointerCapture(e.pointerId);
      } catch {}

      if (Math.abs(dx) > 76) {
        const dir = dx < 0 ? "left" : "right";
        setIsDismissing(dir);
        setTimeout(() => {
          onDismiss(item.id);
        }, 170);
      } else {
        setOffsetX(0);
      }
      setTimeout(() => {
        draggedRef.current = false;
      }, 0);
    }
  };

  const handlePointerCancel = () => {
    startXRef.current = null;
    draggedRef.current = false;
    setIsDragging(false);
    setOffsetX(0);
  };

  const swipeTransform = isDismissing
    ? `translate3d(${isDismissing === "left" ? "-110%" : "110%"}, 0, 0)`
    : `translate3d(${offsetX}px, 0, 0)`;

  const swipeOpacity = isDismissing
    ? 0
    : Math.max(0.25, 1 - Math.abs(offsetX) / 220);

  const heading = cleanTitle(item.title, item.appName);
  const bodyText = getBodyText(item);
  const timeText = formatOneUiTime(item.time);

  return (
    <div
      className={`oneui-notif-pill ${isExpanded ? "is-expanded" : ""}`}
      style={{
        transform: swipeTransform,
        opacity: swipeOpacity,
        transition: isDragging
          ? "none"
          : "transform 0.18s cubic-bezier(0.2, 0.9, 0.3, 1), opacity 0.16s ease, background 0.15s ease, border-color 0.15s ease, border-radius 0.18s ease",
      }}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerCancel}
      onClick={(e) => {
        e.stopPropagation();
        if (!draggedRef.current) {
          onOpen(item, e);
        }
      }}
      title={`Ketuk untuk membuka ${item.appName} (atau geser untuk hapus)`}
    >
      <div className="oneui-notif-pill-main">
        {/* Kiri: Ikon Squircle One UI 9 */}
        <div className="oneui-notif-squircle" style={{ background: brandBg }}>
          <AppIcon
            appName={item.appName}
            appId={item.appId}
            iconSymbol={item.iconSymbol}
            size={22}
          />
        </div>

        {/* Tengah: Baris 1 (Judul Tebal + Jam inline), Baris 2 (Isi 2 baris bersih) */}
        <div className="oneui-notif-text">
          <div className="oneui-notif-row1">
            <span className="oneui-notif-heading">{heading}</span>
            {timeText && <span className="oneui-notif-time">{timeText}</span>}
          </div>
          <div className={`oneui-notif-body ${isExpanded ? "full" : ""}`}>
            {bodyText}
          </div>
        </div>

        {/* Kanan: Chevron Minimalis ala One UI 9 */}
        <button
          type="button"
          className={`oneui-notif-chevron-btn ${isExpanded ? "rotated" : ""}`}
          onPointerDown={(e) => e.stopPropagation()}
          onClick={(e) => onToggleExpand(item.id, e)}
          title={isExpanded ? "Ciutkan notifikasi" : "Perluas notifikasi"}
          aria-label={isExpanded ? "Ciutkan notifikasi" : "Perluas notifikasi"}
        >
          <ChevronDown size={16} strokeWidth={2.1} />
        </button>
      </div>

      {/* Footer Aksi saat Kartu Tunggal Diperluas */}
      {isExpanded && (
        <div className="oneui-notif-expanded-footer" onClick={(e) => e.stopPropagation()}>
          <span className="oneui-notif-app-source">{item.appName}</span>
          <div className="oneui-notif-inline-actions">
            <button
              type="button"
              className="oneui-notif-action-pill"
              onClick={(e) => onDismiss(item.id, e)}
            >
              <X size={11} />
              <span>Hapus</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function NotifWidget({
  isFull = false,
  onToggleFull,
  onCollapse,
  notifs: propNotifs,
  setNotifs: propSetNotifs,
  onRefreshNotifs,
}: NotifWidgetProps) {
  const [localNotifs, setLocalNotifs] = useState<LaptopNotification[]>([]);
  const notifs = propNotifs ?? localNotifs;
  const setNotifs = propSetNotifs ?? setLocalNotifs;

  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isDnd, setIsDnd] = useState<boolean>(false);
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>({});
  const [expandedSingles, setExpandedSingles] = useState<Record<string, boolean>>({});

  const lastAppLaunchTimeRef = useRef<number>(0);

  const toggleSingle = useCallback((id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setExpandedSingles((prev) => ({
      ...prev,
      [id]: !prev[id],
    }));
  }, []);

  const toggleGroup = useCallback(
    (key: string, e?: React.MouseEvent) => {
      if (e) {
        e.stopPropagation();
      }
      setExpandedGroups((prev) => {
        const nextOpen = !prev[key];
        const nextState = {
          ...prev,
          [key]: nextOpen,
        };
        const hasAnyOpen = Object.values(nextState).some(Boolean);
        if (hasAnyOpen && !isFull) {
          onToggleFull?.(true);
        } else if (!hasAnyOpen && isFull) {
          onToggleFull?.(false);
        }
        return nextState;
      });
    },
    [isFull, onToggleFull]
  );

  const refreshDnd = useCallback(() => {
    invoke<boolean>(COMMANDS.GET_DO_NOT_DISTURB)
      .then((active) => setIsDnd(active))
      .catch(() => {});
  }, []);

  const fetchNotifications = useCallback(() => {
    if (onRefreshNotifs) {
      onRefreshNotifs();
      return;
    }
    setIsLoading(true);
    invoke<LaptopNotification[]>(COMMANDS.GET_LAPTOP_NOTIFICATIONS)
      .then((data) => {
        if (Array.isArray(data)) {
          setNotifs(data);
        }
      })
      .catch((err) => {
        console.error("Gagal mengambil notifikasi laptop:", err);
      })
      .finally(() => {
        setIsLoading(false);
      });
  }, [onRefreshNotifs, setNotifs]);

  useEffect(() => {
    if (!propNotifs) {
      fetchNotifications();
    }
    refreshDnd();

    let unlistenNotifs: (() => void) | undefined;
    if (!propNotifs) {
      listen<LaptopNotification[]>(EVENTS.NOTIFICATIONS_UPDATED, (event) => {
        if (Array.isArray(event.payload)) {
          setNotifs(event.payload);
        }
      }).then((fn) => {
        unlistenNotifs = fn;
      });
    }

    let unlistenDnd: (() => void) | undefined;
    listen<boolean>(EVENTS.DND_UPDATED, (event) => {
      setIsDnd(event.payload);
    }).then((fn) => {
      unlistenDnd = fn;
    });

    return () => {
      if (unlistenNotifs) unlistenNotifs();
      if (unlistenDnd) unlistenDnd();
    };
  }, [fetchNotifications, refreshDnd, propNotifs, setNotifs]);

  const groups: NotificationGroup[] = useMemo(() => {
    const map = new Map<string, NotificationGroup>();
    for (const item of notifs) {
      const key = (item.appName || "Windows").toLowerCase();
      if (!map.has(key)) {
        const brand = getAppBrand(item.appName, item.iconSymbol, item.iconBg, item.appId);
        map.set(key, {
          key,
          appName: item.appName || "Windows",
          appId: item.appId,
          iconBg: brand.bg,
          iconSymbol: item.iconSymbol,
          items: [item],
          latestTime: item.time,
          unreadCount: item.unread ? 1 : 0,
        });
      } else {
        const g = map.get(key)!;
        g.items.push(item);
        if (item.unread) {
          g.unreadCount += 1;
        }
      }
    }
    return Array.from(map.values());
  }, [notifs]);

  const unreadCount = notifs.filter((n) => n.unread).length;

  useEffect(() => {
    const unreadIds = notifs.filter((n) => n.unread).map((n) => n.id);
    if (unreadIds.length > 0) {
      const timer = setTimeout(() => {
        setNotifs((list) => list.map((n) => ({ ...n, unread: false })));
        invoke(COMMANDS.MARK_LAPTOP_NOTIFICATIONS_READ, { ids: unreadIds }).catch(() => {});
      }, 1200);
      return () => clearTimeout(timer);
    }
  }, [notifs, setNotifs]);

  const handleRemoveOne = useCallback(
    (id: string, e?: React.MouseEvent | React.PointerEvent) => {
      if (e) {
        e.stopPropagation();
        e.preventDefault();
      }
      setNotifs((list) => list.filter((n) => n.id !== id));
      invoke(COMMANDS.REMOVE_LAPTOP_NOTIFICATION, { id }).catch(() => {});
    },
    [setNotifs]
  );

  const handleRemoveGroup = useCallback(
    (group: NotificationGroup, e?: React.MouseEvent) => {
      if (e) {
        e.stopPropagation();
        e.preventDefault();
      }
      const idsToRemove = new Set(group.items.map((i) => i.id));
      setNotifs((list) => list.filter((n) => !idsToRemove.has(n.id)));
      for (const id of idsToRemove) {
        invoke(COMMANDS.REMOVE_LAPTOP_NOTIFICATION, { id }).catch(() => {});
      }
    },
    [setNotifs]
  );

  const handleOpenApp = useCallback(
    (item: LaptopNotification, e?: React.MouseEvent | React.PointerEvent) => {
      if (e) {
        e.stopPropagation();
      }
      const now = Date.now();
      if (now - lastAppLaunchTimeRef.current < 400) return;
      lastAppLaunchTimeRef.current = now;

      invoke(COMMANDS.OPEN_NOTIFICATION_APP, {
        appName: item.appName,
        appId: item.appId || null,
        notificationId: item.id || null,
      }).catch((err) => {
        console.error("Gagal membuka aplikasi:", err);
      });

      handleRemoveOne(item.id);
      onToggleFull?.(false);
      onCollapse?.();
    },
    [handleRemoveOne, onToggleFull, onCollapse]
  );

  const handleToggleDnd = async (e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      const next = await invoke<boolean>(COMMANDS.TOGGLE_DO_NOT_DISTURB);
      setIsDnd(next);
    } catch (err) {
      console.error("Gagal toggle DND:", err);
    }
  };

  const handleClearAll = (e: React.MouseEvent) => {
    e.stopPropagation();
    setNotifs([]);
    invoke(COMMANDS.CLEAR_ALL_LAPTOP_NOTIFICATIONS).catch(() => {});
  };

  if (notifs.length === 0 && !isLoading) {
    return (
      <div className="oneui-shade-root" onClick={(e) => e.stopPropagation()}>
        <div className="oneui-shade-topbar">
          <div className="oneui-shade-title-wrap">
            <span className="oneui-shade-title">Notifikasi</span>
          </div>
          <div className="oneui-shade-actions">
            <button
              className={`oneui-shade-pill-btn dnd-btn ${isDnd ? "active-dnd" : ""}`}
              onClick={handleToggleDnd}
              title={isDnd ? "Jangan Ganggu aktif" : "Aktifkan Jangan Ganggu"}
            >
              <Moon size={11} />
              <span>{isDnd ? "DND On" : "DND"}</span>
            </button>
            <button
              className="oneui-shade-icon-btn"
              onClick={fetchNotifications}
              title="Segarkan notifikasi"
              aria-label="Segarkan notifikasi"
            >
              <RotateCw size={12} />
            </button>
          </div>
        </div>

        <div className="oneui-notif-empty">
          <div className="oneui-empty-icon">
            <BellOff size={20} strokeWidth={1.75} />
          </div>
          <p className="oneui-empty-title">Tidak ada notifikasi</p>
          <span className="oneui-empty-sub">Semua pemberitahuan Windows sudah dibaca</span>
        </div>
      </div>
    );
  }

  return (
    <div
      className={`oneui-shade-root ${isFull ? "is-expanded" : ""}`}
      onClick={(e) => e.stopPropagation()}
    >
      {/* ── Minimal One UI 9 Shade Top Bar ── */}
      <div className="oneui-shade-topbar">
        <div className="oneui-shade-title-wrap">
          <span className="oneui-shade-title">
            {unreadCount > 0 ? `${unreadCount} Baru` : "Notifikasi"}
          </span>
          <span className="oneui-shade-count">{notifs.length}</span>
        </div>

        <div className="oneui-shade-actions">
          <button
            className={`oneui-shade-pill-btn dnd-btn ${isDnd ? "active-dnd" : ""}`}
            onClick={handleToggleDnd}
            title={
              isDnd
                ? "Jangan Ganggu aktif: notifikasi disenyapkan"
                : "Aktifkan Jangan Ganggu (Do Not Disturb)"
            }
          >
            <Moon size={11} />
            <span>{isDnd ? "DND On" : "DND"}</span>
          </button>

          <button
            className="oneui-shade-icon-btn"
            onClick={fetchNotifications}
            title="Segarkan dari Windows"
            aria-label="Segarkan notifikasi"
          >
            <RotateCw size={12} />
          </button>

          <button
            className="oneui-clear-all-btn"
            onClick={handleClearAll}
            title="Hapus semua notifikasi Windows"
          >
            Hapus
          </button>
        </div>
      </div>

      {/* ── One UI 9 Floating Stadium Pill Notification Feed ── */}
      <div
        className="oneui-shade-list"
        onWheel={(e) => {
          e.stopPropagation();
          e.currentTarget.scrollTop += e.deltaY;
        }}
      >
        {groups.map((group) => {
          const isMulti = group.items.length > 1;

          // 1. Notifikasi Tunggal — Floating Pill One UI 9
          if (!isMulti) {
            const item = group.items[0];
            const brand = getAppBrand(item.appName, item.iconSymbol, item.iconBg, item.appId);
            return (
              <OneUiSinglePill
                key={item.id}
                item={item}
                brandBg={brand.bg}
                isExpanded={Boolean(expandedSingles[item.id])}
                onToggleExpand={toggleSingle}
                onOpen={handleOpenApp}
                onDismiss={handleRemoveOne}
              />
            );
          }

          // 2. Notifikasi Grup (Beberapa pesan dari aplikasi yang sama)
          const isExpanded = Boolean(expandedGroups[group.key]);
          const latestItem = group.items[0];
          const groupTime = formatOneUiTime(group.latestTime);

          if (!isExpanded) {
            const latestTitle = cleanTitle(latestItem.title, group.appName);
            const latestMsg = getBodyText(latestItem);
            const previewLine =
              latestTitle.toLowerCase() !== group.appName.toLowerCase()
                ? `${latestTitle}: ${latestMsg}`
                : latestMsg;

            return (
              <div
                key={group.key}
                className="oneui-notif-pill oneui-notif-group-collapsed"
                onClick={(e) => toggleGroup(group.key, e)}
                title={`Ketuk untuk melihat ${group.items.length} notifikasi dari ${group.appName}`}
              >
                <div className="oneui-notif-pill-main">
                  <div className="oneui-notif-squircle" style={{ background: group.iconBg }}>
                    <AppIcon
                      appName={group.appName}
                      appId={group.appId}
                      iconSymbol={group.iconSymbol}
                      size={22}
                    />
                  </div>

                  <div className="oneui-notif-text">
                    <div className="oneui-notif-row1">
                      <span className="oneui-notif-heading">{group.appName}</span>
                      {groupTime && <span className="oneui-notif-time">{groupTime}</span>}
                    </div>
                    <div className="oneui-notif-body">{previewLine}</div>
                  </div>

                  <div className="oneui-group-right">
                    <span className="oneui-group-count-badge">{group.items.length}</span>
                    <button
                      type="button"
                      className="oneui-notif-chevron-btn"
                      onClick={(e) => toggleGroup(group.key, e)}
                      title={`Perluas ${group.items.length} notifikasi`}
                      aria-label={`Perluas ${group.items.length} notifikasi`}
                    >
                      <ChevronDown size={16} strokeWidth={2.1} />
                    </button>
                  </div>
                </div>
              </div>
            );
          }

          // Expanded Group Card — Frosted One UI 9 Rounded Stack
          return (
            <div key={group.key} className="oneui-notif-group-expanded">
              <div
                className="oneui-group-exp-header"
                onClick={(e) => toggleGroup(group.key, e)}
                title="Ciutkan grup notifikasi"
              >
                <div className="oneui-group-exp-left">
                  <div className="oneui-notif-squircle sm" style={{ background: group.iconBg }}>
                    <AppIcon
                      appName={group.appName}
                      appId={group.appId}
                      iconSymbol={group.iconSymbol}
                      size={16}
                    />
                  </div>
                  <span className="oneui-notif-heading sm">{group.appName}</span>
                  {groupTime && <span className="oneui-notif-time">{groupTime}</span>}
                  <span className="oneui-group-count-badge">{group.items.length}</span>
                </div>

                <div className="oneui-group-exp-actions" onClick={(e) => e.stopPropagation()}>
                  <button
                    type="button"
                    className="oneui-notif-action-pill"
                    onClick={(e) => handleRemoveGroup(group, e)}
                    title={`Hapus semua notifikasi ${group.appName}`}
                  >
                    <X size={11} />
                  </button>
                  <button
                    type="button"
                    className="oneui-notif-chevron-btn rotated"
                    onClick={(e) => toggleGroup(group.key, e)}
                    title="Ciutkan grup"
                    aria-label="Ciutkan grup"
                  >
                    <ChevronDown size={16} strokeWidth={2.1} />
                  </button>
                </div>
              </div>

              <div className="oneui-group-exp-list">
                {group.items.map((item) => {
                  const sender = cleanTitle(item.title, group.appName);
                  const msg = getBodyText(item);
                  const itemTime = formatOneUiTime(item.time);
                  return (
                    <div
                      key={item.id}
                      className="oneui-group-row"
                      onClick={(e) => handleOpenApp(item, e)}
                      title={`Ketuk untuk membuka ${group.appName}`}
                    >
                      <div
                        className="oneui-sender-squircle"
                        style={{ background: getAvatarTone(sender) }}
                      >
                        {getInitial(sender)}
                      </div>
                      <div className="oneui-group-row-content">
                        <div className="oneui-notif-row1">
                          <span className="oneui-group-row-title">{sender}</span>
                          {itemTime && <span className="oneui-notif-time">{itemTime}</span>}
                        </div>
                        <div className="oneui-group-row-body">{msg}</div>
                      </div>
                      <button
                        type="button"
                        className="oneui-row-dismiss-btn"
                        onClick={(e) => handleRemoveOne(item.id, e)}
                        title="Hapus notifikasi ini"
                        aria-label="Hapus notifikasi ini"
                      >
                        <X size={12} />
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
