import { useState, useEffect } from "react";
import { Bell, UploadCloud, Calendar, Pause } from "lucide-react";
import type { MediaInfo } from "../../types";
import type { HudData } from "../../hooks/useHudState";
import type { WeatherData } from "../../hooks/useWeather";
import { useLyrics } from "../../hooks/useLyrics";
import { WeatherIcon, renderHudIcon } from "../common/LucideIcons";
import { AppIcon, getAppBrand } from "../common/AppIcon";
import NowBarWave from "../common/NowBarWave";
import WeatherBackdrop, { type WeatherScene } from "../common/WeatherBackdrop";

interface NotchClosedProps {
  media: MediaInfo;
  hud?: HudData | null;
  unreadCount?: number;
  onOpenNotif?: () => void;
  weather?: WeatherData;
  weatherShort?: string;
  weatherBgEnabled?: boolean;
  weatherPreviewScene?: WeatherScene | "auto";
  position?: number;
  currentLine?: string | null;
  hasLyrics?: boolean;
  isDraggingFile?: boolean;
  lyricsEnabled?: boolean;
}

export default function NotchClosed({
  media,
  hud,
  unreadCount = 0,
  onOpenNotif,
  weather,
  weatherShort,
  weatherBgEnabled = true,
  weatherPreviewScene = "auto",
  position = 0,
  currentLine: propCurrentLine,
  hasLyrics: propHasLyrics,
  isDraggingFile = false,
  lyricsEnabled = true,
}: NotchClosedProps) {
  const [time, setTime] = useState("");

  // Gunakan data lyrics dari IslandCore jika tersedia, hindari double network fetch
  const fallbackLyrics = useLyrics(
    propHasLyrics !== undefined ? "" : media.title,
    propHasLyrics !== undefined ? "" : media.artist,
    position,
    media.duration,
    media.isPlaying
  );

  const currentLine = propHasLyrics !== undefined ? propCurrentLine : fallbackLyrics.currentLine;
  const hasLyrics = propHasLyrics !== undefined ? propHasLyrics : fallbackLyrics.hasLyrics;

  useEffect(() => {
    const updateClock = () => {
      const now = new Date();
      const hours = now.getHours().toString().padStart(2, "0");
      const mins = now.getMinutes().toString().padStart(2, "0");
      setTime(`${hours}:${mins}`);
    };
    updateClock();
    const interval = setInterval(updateClock, 1000);
    return () => clearInterval(interval);
  }, []);

  // ── ONE UI 9 NOW BAR HUD (Brief Pop-up / Toggle / Borderless Thick Pill Slider) ──
  if (hud) {
    // 1. One UI 9 Brief Pop-up Notification HUD
    if (hud.kind === "notification") {
      const brand = getAppBrand(hud.title, hud.icon, hud.accent);
      return (
        <div
          className="notch-hud-view notification"
          key={`notif-${hud.title}-${hud.subtitle}`}
          style={{ "--hud-accent": brand.bg } as React.CSSProperties}
        >
          <div className="notch-hud-notif-left">
            <div
              className="notch-hud-notif-icon-wrap"
              style={{ background: brand.bg }}
            >
              <AppIcon appName={hud.title} iconSymbol={hud.icon} size={17} />
            </div>
            <div className="notch-hud-notif-text">
              <div className="notch-hud-notif-header">
                <span className="notch-hud-notif-app">{hud.title || "Notifikasi"}</span>
                <span className="notch-hud-notif-badge">Baru saja</span>
              </div>
              <span className="notch-hud-notif-sub" title={hud.subtitle}>
                {hud.subtitle}
              </span>
            </div>
          </div>
        </div>
      );
    }

    // 2. One UI 9 Quick Toggle Confirmation HUD
    if (hud.kind === "toggle") {
      const toggleStatus = hud.status || "info";
      return (
        <div
          className="notch-hud-view toggle"
          key={`toggle-${hud.title}-${hud.subtitle}`}
          style={{ "--hud-accent": hud.accent || "#3e91ff" } as React.CSSProperties}
        >
          <div className="notch-hud-toggle-left">
            <span className={`notch-hud-toggle-icon ${toggleStatus}`}>
              {renderHudIcon(hud.icon, hud.kind, false, 14)}
            </span>
            <div className="notch-hud-toggle-text">
              <span className="notch-hud-toggle-title">{hud.title}</span>
              <span className="notch-hud-toggle-sub">{hud.subtitle}</span>
            </div>
          </div>
          <div className="notch-hud-toggle-right">
            <span className={`notch-hud-toggle-badge ${toggleStatus}`}>
              {toggleStatus === "active"
                ? "ON"
                : toggleStatus === "inactive"
                ? "OFF"
                : "AKTIF"}
            </span>
          </div>
        </div>
      );
    }

    // 3. One UI 9 Borderless Thick Pill Slider HUD (Volume, Kecerahan, Mikrofon)
    const isVol = hud.kind === "volume";
    const isMic = hud.kind === "microphone";
    const val = typeof hud.value === "number" ? hud.value : 0;
    const clampedPct = hud.isMuted ? 0 : Math.min(100, Math.max(0, val));

    const hudLabel = isMic
      ? (hud.isMuted ? "Mikrofon Mati" : "Mikrofon")
      : isVol
      ? (hud.isMuted ? "Dibisukan" : "Volume")
      : "Kecerahan";

    return (
      <div className="notch-hud-view slider oneui-pill-hud" key={`${hud.kind}-${val}-${hud.isMuted}`}>
        <div className="oneui-hud-pill-track">
          <div
            className={`oneui-hud-pill-fill ${hud.kind} ${hud.isMuted ? "muted" : ""}`}
            style={{ width: `${clampedPct}%` }}
          />
          <div className="oneui-hud-pill-overlay">
            <div className="oneui-hud-pill-left">
              <span className="oneui-hud-pill-icon">
                {renderHudIcon(undefined, hud.kind, hud.isMuted, 14)}
              </span>
              <span className="oneui-hud-pill-label">{hudLabel}</span>
            </div>
            <span className={`oneui-hud-pill-value ${hud.isMuted ? "muted" : ""}`}>
              {hud.isMuted ? "Mute" : `${val}%`}
            </span>
          </div>
        </div>
      </div>
    );
  }

  // ── DRAG & DROP FILE FEEDBACK (One UI Quick Share Drop Cue) ──
  if (isDraggingFile) {
    return (
      <div className="notch-closed-dragging">
        <span className="notch-drag-icon">
          <UploadCloud size={15} />
        </span>
        <span className="notch-drag-text">Lepaskan file ke sini untuk Kompres / Konversi</span>
      </div>
    );
  }

  // ── ONE UI 9 NOW BAR (Idle di Bezel Atas) ──
  const hasTrack = Boolean(
    media.hasSession && media.title && media.title !== "Spotify"
  );
  const hasActiveLyrics = Boolean(media.isPlaying && hasLyrics && currentLine);


  const showIdleWeatherSky = weatherBgEnabled && !media.isPlaying;

  return (
    <div
      className={`notch-closed ${hasActiveLyrics ? "has-active-lyrics" : ""} ${
        showIdleWeatherSky ? "has-weather-sky" : ""
      }`}
      aria-label="One UI 9 Now Bar"
    >
      {/* ── Idle Background: Saat musik berputar pakai gelombang Now Bar; saat tidak memutar musik & fitur aktif pakai langit cuaca One UI ── */}
      {showIdleWeatherSky ? (
        <WeatherBackdrop
          variant="mini"
          weather={weather}
          overrideScene={weatherPreviewScene}
        />
      ) : (
        <NowBarWave variant="mini" isPlaying={media.isPlaying && lyricsEnabled} />
      )}

      {/* ── Sisi Kiri: Jam Digital & Pill Notifikasi One UI ── */}
      <div className="notch-closed-left">
        <span className="notch-time">{time || "12:00"}</span>
        {unreadCount > 0 && (
          <div
            className="notch-idle-notif-badge"
            title={`${unreadCount} notifikasi belum dibaca (Klik untuk lihat)`}
            onClick={(e) => {
              e.stopPropagation();
              onOpenNotif?.();
            }}
          >
            <span className="notch-idle-notif-icon">
              <Bell size={10} />
            </span>
            <span className="notch-idle-notif-count">{unreadCount}</span>
          </div>
        )}
      </div>

      {/* ── Sisi Kanan: Now Bar Live Media / Synced Lyrics / Now Brief Cuaca ── */}
      <div className={`notch-closed-right ${hasActiveLyrics ? "with-lyrics" : ""}`}>
        {media.isPlaying ? (
          <div
            className={`notch-music-status playing ${hasActiveLyrics ? "wide-lyrics-mode" : ""}`}
            title={
              hasActiveLyrics
                ? `Lirik: "${currentLine}" (${media.title} — ${media.artist})`
                : `${media.title} — ${media.artist} (Sedang Memutar)`
            }
          >
            {hasActiveLyrics ? (
              <>
                <div className="notch-lyrics-container">
                  <span
                    className="notch-lyric-active singleline"
                    title={currentLine ?? undefined}
                    key={currentLine}
                  >
                    {currentLine}
                  </span>
                </div>

                <div className="mini-visualizer" aria-label="Audio Visualizer">
                  <span className="v-bar bar-1" />
                  <span className="v-bar bar-2" />
                  <span className="v-bar bar-3" />
                </div>
              </>
            ) : (
              <>
                {media.albumArtUrl ? (
                  <img
                    src={media.albumArtUrl}
                    alt=""
                    className="nowbar-mini-art"
                  />
                ) : (
                  <div className="mini-visualizer" aria-label="Audio Visualizer">
                    <span className="v-bar bar-1" />
                    <span className="v-bar bar-2" />
                    <span className="v-bar bar-3" />
                  </div>
                )}

                <div className="notch-subtitle-container">
                  <div className="notch-marquee-track">
                    <span className="notch-track-text">{media.title}</span>
                    <span className="notch-track-sep">—</span>
                    <span className="notch-artist-text">{media.artist}</span>
                    <span className="notch-track-gap" aria-hidden="true" />
                    <span className="notch-track-text">{media.title}</span>
                    <span className="notch-track-sep">—</span>
                    <span className="notch-artist-text">{media.artist}</span>
                    <span className="notch-track-gap" aria-hidden="true" />
                  </div>
                </div>
              </>
            )}
          </div>
        ) : hasTrack ? (
          <div
            className="notch-music-status paused"
            title={`${media.title} — ${media.artist} (Jeda)`}
          >
            <span className="notch-pause-icon">
              <Pause size={9} fill="currentColor" />
            </span>
            <div className="notch-subtitle-container">
              <span className="notch-track-paused-text">
                {media.title}
                {media.artist ? <span className="notch-artist-dim"> — {media.artist}</span> : null}
              </span>
            </div>
          </div>
        ) : (
          <div className="notch-idle-status">
            <span className="notch-status-badge">
              <Calendar size={10} />
              <span>{new Date().toLocaleDateString("id-ID", { day: "numeric", month: "short" })}</span>
            </span>
            <span className="notch-status-dot" />
            {weather ? (
              <span
                className="notch-status-weather"
                title={`Cuaca: ${weather.condition}, ${weather.temp}°C`}
              >
                <WeatherIcon
                  code={weather.weatherCode}
                  isDay={weather.isDay}
                  size={11}
                />
                <span>{Math.round(weather.temp)}°</span>
              </span>
            ) : (
              <span className="notch-status-weather" title="Cuaca Saat Ini">
                {weatherShort || "29°"}
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
