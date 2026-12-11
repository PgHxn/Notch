import { useState, useEffect, useRef, useCallback } from "react";
import { invoke } from "@tauri-apps/api/core";
import { COMMANDS, type MediaInfo } from "../types";

const INITIAL_MEDIA: MediaInfo = {
  title: "Spotify",
  artist: "Tidak ada lagu diputar",
  album: "",
  isPlaying: false,
  position: 0,
  duration: 0,
  appName: "Spotify",
  hasSession: false,
};

// Cache artwork URL agar tidak fetch berulang kali untuk lagu yang sama
const artworkCache = new Map<string, string>();

async function fetchOnlineArtwork(artist: string, title: string): Promise<string | null> {
  const cacheKey = `${artist.toLowerCase().trim()} - ${title.toLowerCase().trim()}`;
  if (artworkCache.has(cacheKey)) {
    return artworkCache.get(cacheKey) || null;
  }

  try {
    const query = encodeURIComponent(`${artist} ${title}`);
    const res = await fetch(`https://itunes.apple.com/search?term=${query}&entity=song&limit=1`);
    if (!res.ok) return null;
    const data = await res.json();
    if (data.results && data.results.length > 0 && data.results[0].artworkUrl100) {
      // Ambil resolusi tinggi (600x600)
      const highRes = data.results[0].artworkUrl100.replace("100x100bb", "600x600bb");
      artworkCache.set(cacheKey, highRes);
      return highRes;
    }
  } catch {}

  return null;
}

export function useSpotifyMedia() {
  const [media, setMedia] = useState<MediaInfo>(INITIAL_MEDIA);
  const [position, setPosition] = useState<number>(0);
  const [appVolume, setAppVolumeState] = useState<number>(80);
  const isScrubbingRef = useRef<boolean>(false);
  const lastSyncRef = useRef<{ title: string; artist: string }>({ title: "", artist: "" });
  const lastSeekTimeRef = useRef<number>(0);
  const lastSeekPosRef = useRef<number>(0);

  // Sync state dari Rust backend GSMTC
  const syncMediaInfo = useCallback(async () => {
    try {
      const info = await invoke<MediaInfo>(COMMANDS.GET_MEDIA_INFO);
      if (!info) return;

      // Cek apakah judul atau artis berubah
      const trackChanged =
        lastSyncRef.current.title !== info.title ||
        lastSyncRef.current.artist !== info.artist;

      if (trackChanged) {
        lastSyncRef.current = { title: info.title, artist: info.artist };
        // Reset guard seek seketika saat lagu baru terdeteksi
        lastSeekTimeRef.current = 0;
        lastSeekPosRef.current = 0;
        // Langsung sesuaikan posisi ke posisi awal lagu baru
        setPosition(info.position);

        // Jika tidak ada cover art dari GSMTC, fetch artwork via iTunes online search
        if (!info.albumArtUrl && info.hasSession && info.title && info.artist) {
          fetchOnlineArtwork(info.artist, info.title).then((art) => {
            if (art) {
              setMedia((m) => ({ ...m, albumArtUrl: art }));
            }
          });
        }
      }

      // Update state media hanya jika ada perubahan nyata agar tidak memicu re-render IslandCore terus-menerus
      setMedia((prev) => {
        // Jika lagu berganti, artwork jangan pakai prev lama yang beda lagu!
        const artwork = trackChanged
          ? info.albumArtUrl || undefined
          : info.albumArtUrl || prev.albumArtUrl;

        if (
          !trackChanged &&
          prev.isPlaying === info.isPlaying &&
          prev.duration === info.duration &&
          prev.appName === info.appName &&
          prev.hasSession === info.hasSession &&
          prev.album === info.album &&
          prev.albumArtUrl === artwork
        ) {
          return prev;
        }

        return {
          ...info,
          albumArtUrl: artwork,
        };
      });

      // Update position jika tidak sedang di-drag/scrub oleh user
      if (!isScrubbingRef.current) {
        // Cek jika baru saja melakukan seek dalam 2.5 detik terakhir
        const timeSinceSeek = Date.now() - lastSeekTimeRef.current;
        if (timeSinceSeek < 2500) {
          // Jika Windows/browser belum selesai buffering dan masih melaporkan posisi lama,
          // jangan timpa posisi yang baru saja dipilih oleh user!
          if (info.position < lastSeekPosRef.current - 2) {
            return;
          }
        }

        setPosition((prevPos) => {
          if (trackChanged) return info.position;
          // Sinkronisasi posisi jika selisih >= 2 detik (misal buffering atau drift)
          if (Math.abs(prevPos - info.position) >= 2) {
            return info.position;
          }
          return prevPos;
        });
      }
    } catch {}
  }, []);

  // Sync volume aplikasi media (Spotify / Edge / Chrome / VLC)
  const syncAppVolume = useCallback(async (appName?: string) => {
    if (isSettingVolumeRef.current || pendingVolumeRef.current !== null) return;
    try {
      const target = appName || media.appName;
      const vol = await invoke<number>(COMMANDS.GET_MEDIA_APP_VOLUME, {
        appName: target,
      });
      if (typeof vol === "number" && !isSettingVolumeRef.current && pendingVolumeRef.current === null) {
        setAppVolumeState(vol);
      }
    } catch {}
  }, [media.appName]);

  const pendingVolumeRef = useRef<number | null>(null);
  const isSettingVolumeRef = useRef<boolean>(false);

  const flushVolume = useCallback(async (vol: number, appName: string) => {
    isSettingVolumeRef.current = true;
    try {
      await invoke(COMMANDS.SET_MEDIA_APP_VOLUME, {
        appName,
        volume: vol,
      });
    } catch {} finally {
      isSettingVolumeRef.current = false;
      if (pendingVolumeRef.current !== null && pendingVolumeRef.current !== vol) {
        const next = pendingVolumeRef.current;
        pendingVolumeRef.current = null;
        flushVolume(next, appName);
      }
    }
  }, []);

  // Set volume khusus aplikasi media tanpa mengubah volume laptop utama
  const setAppVolume = useCallback(
    (newVol: number) => {
      const clamped = Math.max(0, Math.min(100, Math.round(newVol)));
      setAppVolumeState(clamped);
      if (isSettingVolumeRef.current) {
        pendingVolumeRef.current = clamped;
      } else {
        pendingVolumeRef.current = null;
        flushVolume(clamped, media.appName);
      }
    },
    [media.appName, flushVolume]
  );

  // Sync volume saat pertama kali jalan dan saat nama aplikasi berganti
  useEffect(() => {
    syncAppVolume(media.appName);
  }, [media.appName, syncAppVolume]);

  // Polling loop: cepat saat memutar, hemat daya saat idle/pause
  useEffect(() => {
    syncMediaInfo();
    const intervalTime = media.isPlaying ? 1000 : 2500;
    const interval = setInterval(syncMediaInfo, intervalTime);
    return () => clearInterval(interval);
  }, [media.isPlaying, syncMediaInfo]);

  // Smooth local tick setiap 1 detik saat lagu memutar
  useEffect(() => {
    if (!media.isPlaying || media.duration <= 0) return;
    const tickInterval = setInterval(() => {
      if (!isScrubbingRef.current) {
        setPosition((pos) => {
          if (pos >= media.duration) return media.duration;
          return pos + 1;
        });
      }
    }, 1000);
    return () => clearInterval(tickInterval);
  }, [media.isPlaying, media.duration]);

  // Toggle Play / Pause
  const togglePlay = useCallback(async () => {
    // Optimistic UI update
    setMedia((m) => ({ ...m, isPlaying: !m.isPlaying }));
    try {
      await invoke(COMMANDS.MEDIA_TOGGLE_PLAY);
      setTimeout(syncMediaInfo, 250);
    } catch {}
  }, [syncMediaInfo]);

  // Next Track
  const nextTrack = useCallback(async () => {
    lastSeekTimeRef.current = 0;
    lastSeekPosRef.current = 0;
    setPosition(0);
    try {
      await invoke(COMMANDS.MEDIA_NEXT);
      setTimeout(syncMediaInfo, 250);
      setTimeout(syncMediaInfo, 700);
      setTimeout(syncMediaInfo, 1300);
    } catch {}
  }, [syncMediaInfo]);

  // Prev Track
  const prevTrack = useCallback(async () => {
    lastSeekTimeRef.current = 0;
    lastSeekPosRef.current = 0;
    setPosition(0);
    try {
      await invoke(COMMANDS.MEDIA_PREV);
      setTimeout(syncMediaInfo, 250);
      setTimeout(syncMediaInfo, 700);
      setTimeout(syncMediaInfo, 1300);
    } catch {}
  }, [syncMediaInfo]);

  // Seek position (geser ke menit/detik tertentu)
  const seek = useCallback(
    async (newPos: number) => {
      const cleanPos = Math.max(0, Math.min(media.duration || 99999, Math.round(newPos)));
      lastSeekTimeRef.current = Date.now();
      lastSeekPosRef.current = cleanPos;
      setPosition(cleanPos);
      isScrubbingRef.current = true;
      try {
        await invoke(COMMANDS.MEDIA_SEEK, { position: cleanPos });
      } catch (err) {
        console.error("Gagal seek posisi lagu:", err);
      } finally {
        setTimeout(() => {
          isScrubbingRef.current = false;
        }, 800);
      }
    },
    [media.duration]
  );

  const setIsScrubbing = useCallback((scrubbing: boolean) => {
    isScrubbingRef.current = scrubbing;
  }, []);

  return {
    media,
    position,
    appVolume,
    setAppVolume,
    togglePlay,
    nextTrack,
    prevTrack,
    seek,
    setIsScrubbing,
    refreshMedia: syncMediaInfo,
  };
}
