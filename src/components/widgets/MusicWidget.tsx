import { useState, useRef, useCallback } from "react";
import {
  Shuffle,
  SkipBack,
  SkipForward,
  Play,
  Pause,
  Captions,
} from "lucide-react";
import type { MediaInfo } from "../../types";
import { AppIcon, getAppBrand } from "../common/AppIcon";
import NowBarWave from "../common/NowBarWave";

interface MusicWidgetProps {
  media: MediaInfo;
  onTogglePlay: () => void;
  onNext?: () => void;
  onPrev?: () => void;
  position: number;
  onSeek: (pos: number) => void;
  onScrubbingChange?: (scrubbing: boolean) => void;
  currentLyric?: string | null;
  lyricsEnabled?: boolean;
  onToggleLyrics?: () => void;
}

function formatTime(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return "00:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m.toString().padStart(2, "0")}:${s.toString().padStart(2, "0")}`;
}

export default function MusicWidget({
  media,
  onTogglePlay,
  onNext,
  onPrev,
  position,
  onSeek,
  onScrubbingChange,
  currentLyric,
  lyricsEnabled = true,
  onToggleLyrics,
}: MusicWidgetProps) {
  const [shuffle, setShuffle] = useState(false);
  const [isScrubbing, setIsScrubbing] = useState(false);
  const [scrubPosition, setScrubPosition] = useState<number | null>(null);

  const trackRef = useRef<HTMLDivElement>(null);
  const isPointerDownRef = useRef<boolean>(false);

  const currentPos = scrubPosition !== null ? scrubPosition : position;
  const progressPercent =
    media.duration > 0
      ? Math.min(100, Math.max(0, (currentPos / media.duration) * 100))
      : 0;

  const calculateSeekPos = useCallback(
    (clientX: number): number => {
      if (!trackRef.current || !media.duration || media.duration <= 0) return 0;
      const rect = trackRef.current.getBoundingClientRect();
      if (rect.width <= 0) return 0;
      const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
      return Math.round(ratio * media.duration);
    },
    [media.duration]
  );

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    e.stopPropagation();
    isPointerDownRef.current = true;
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {}
    setIsScrubbing(true);
    onScrubbingChange?.(true);
    setScrubPosition(calculateSeekPos(e.clientX));
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isPointerDownRef.current) return;
    e.stopPropagation();
    setScrubPosition(calculateSeekPos(e.clientX));
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isPointerDownRef.current) return;
    e.stopPropagation();
    isPointerDownRef.current = false;
    try {
      e.currentTarget.releasePointerCapture(e.pointerId);
    } catch {}
    const finalPos = calculateSeekPos(e.clientX);
    setScrubPosition(finalPos);
    onSeek(finalPos);
    setTimeout(() => {
      setScrubPosition(null);
      setIsScrubbing(false);
      onScrubbingChange?.(false);
    }, 280);
  };

  const handlePointerCancel = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isPointerDownRef.current) return;
    e.stopPropagation();
    isPointerDownRef.current = false;
    try {
      e.currentTarget.releasePointerCapture(e.pointerId);
    } catch {}
    setIsScrubbing(false);
    onScrubbingChange?.(false);
    setScrubPosition(null);
  };

  const handlePrevClick = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (currentPos > 3) {
      onSeek(0);
    } else if (onPrev) {
      onPrev();
    } else {
      onSeek(0);
    }
  };

  const appName = media.appName || "Spotify";
  const brand = getAppBrand(appName);
  const hasArt = Boolean(media.albumArtUrl);

  return (
    <div className={`oneui-media-card ${hasArt ? "has-art" : ""}`}>
      {/* ── Layer 0: Full-Bleed Spotify Cover Art Background ── */}
      {hasArt && (
        <div
          className="oneui-media-bg"
          style={{ backgroundImage: `url("${media.albumArtUrl}")` }}
          aria-hidden="true"
        />
      )}

      {/* ── Layer 1: Dark Legibility Scrim ── */}
      <div className="oneui-media-scrim" aria-hidden="true" />

      {/* ── Layer 2: One UI 9 Bottom Layered Wave (di atas foto, di belakang kontrol) ── */}
      <NowBarWave
        variant="expanded"
        isPlaying={media.isPlaying}
        emphasized
      />

      {/* ── Layer 3: Compact Foreground Layout ala One UI 9 ── */}
      <div className="oneui-media-foreground">
        {/* Baris 1: Sumber perangkat + Lirik ringkas / Equalizer */}
        <div className="oneui-media-topbar">
          <span className="oneui-media-device">Laptop ini</span>
          <div className="oneui-media-top-right">
            {currentLyric && (
              <span className="oneui-media-lyric-chip" title={currentLyric}>
                {currentLyric}
              </span>
            )}
            {media.isPlaying && (
              <div className="poni-audio-equalizer" title="Sedang Memutar" aria-hidden="true">
                <span className="eq-bar eq-1" />
                <span className="eq-bar eq-2" />
                <span className="eq-bar eq-3" />
                <span className="eq-bar eq-4" />
              </div>
            )}
          </div>
        </div>

        {/* Baris 2: Ikon Aplikasi + Judul Lagu & Artis dalam 1 baris tegas */}
        <div className="oneui-media-headline">
          <span
            className="oneui-media-app-badge"
            style={{ background: brand.bg }}
            title={appName}
          >
            <AppIcon appName={appName} size={11} />
          </span>
          <div className="oneui-media-title-line" title={`${media.title} — ${media.artist}`}>
            <span className="oneui-media-title">{media.title}</span>
            {media.artist && (
              <>
                <span className="oneui-media-sep">—</span>
                <span className="oneui-media-artist">{media.artist}</span>
              </>
            )}
          </div>
        </div>

        {/* Baris 3: Scrubber Kapsul Tebal One UI 9 & Durasi */}
        <div className="oneui-seek-wrapper" data-scrubbing={isScrubbing}>
          <div
            ref={trackRef}
            className="oneui-seek-track"
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerCancel={handlePointerCancel}
            onLostPointerCapture={handlePointerCancel}
            title="Geser atau klik untuk mengubah posisi waktu lagu"
          >
            <div
              className={`oneui-seek-fill ${media.isPlaying ? "playing" : ""}`}
              style={{ width: `${progressPercent}%` }}
            >
              <div className="oneui-seek-thumb" />
            </div>
          </div>

          <div className="oneui-time-row">
            <span className="oneui-time-text" title="Waktu berjalan">
              {formatTime(currentPos)}
            </span>
            <span className="oneui-time-text" title="Durasi total lagu">
              {media.duration > 0 ? formatTime(media.duration) : "--:--"}
            </span>
          </div>
        </div>

        {/* Baris 4: Tombol Kontrol Lingkaran Frosted + Volume Aplikasi */}
        <div className="poni-controls-row">
          <div className="poni-controls-left">
            <button
              className={`poni-ctrl-btn ${shuffle ? "active" : ""}`}
              onClick={(e) => {
                e.stopPropagation();
                setShuffle((s) => !s);
              }}
              title="Acak Lagu"
              aria-label="Shuffle"
            >
              <Shuffle size={14} />
            </button>
          </div>

          <div className="poni-controls-center">
            <button
              className="poni-ctrl-btn frosted"
              onClick={handlePrevClick}
              title="Lagu Sebelumnya / Kembali ke Awal"
              aria-label="Previous"
            >
              <SkipBack size={15} fill="currentColor" />
            </button>

            <button
              className="poni-play-btn"
              onClick={(e) => {
                e.stopPropagation();
                onTogglePlay();
              }}
              title={media.isPlaying ? "Jeda" : "Putar"}
              aria-label="Play/Pause"
            >
              {media.isPlaying ? (
                <Pause size={16} fill="currentColor" />
              ) : (
                <Play size={16} fill="currentColor" style={{ marginLeft: "2px" }} />
              )}
            </button>

            <button
              className="poni-ctrl-btn frosted"
              onClick={(e) => {
                e.stopPropagation();
                onNext ? onNext() : onSeek(0);
              }}
              title="Lagu Berikutnya"
              aria-label="Next"
            >
              <SkipForward size={15} fill="currentColor" />
            </button>
          </div>

          <div className="poni-controls-right">
            <button
              type="button"
              className={`poni-ctrl-btn ${lyricsEnabled ? "active" : ""}`}
              onClick={(e) => {
                e.stopPropagation();
                onToggleLyrics?.();
              }}
              title={lyricsEnabled ? "Lirik: Nyala (klik untuk matikan)" : "Lirik: Mati (klik untuk nyalakan)"}
              aria-label="Toggle Lirik"
              aria-pressed={lyricsEnabled}
            >
              <Captions size={14} />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
