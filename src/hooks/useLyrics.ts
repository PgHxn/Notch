import { useState, useEffect, useRef } from "react";

export interface LyricLine {
  time: number; // In seconds
  text: string;
}

// Memory cache for lyrics so we never refetch already loaded songs
const lyricsCache = new Map<string, LyricLine[] | null>();

function cleanTrackTitle(title: string): string {
  if (!title) return "";
  return title
    .replace(/\s*-\s*.*(remaster|version|edition|live|mono|stereo|deluxe|bonus|acoustic|official|koplo|dangdut|karaoke|instrumental).*$/i, "")
    .replace(/\s*\((feat|ft|with|prod|cover|live|official|audio|video|karaoke).*?\)/i, "")
    .replace(/\s*\[.*?\]/g, "")
    .replace(/["'"]/g, "")
    .trim();
}

function parseLrc(lrcText: string): LyricLine[] {
  const lines = lrcText.split("\n");
  const result: LyricLine[] = [];
  const regex = /\[(\d{2}):(\d{2}(?:\.\d+)?)\](.*)/;

  for (const rawLine of lines) {
    const match = rawLine.match(regex);
    if (match) {
      const min = parseInt(match[1], 10);
      const sec = parseFloat(match[2]);
      const text = match[3].trim();
      result.push({
        time: min * 60 + sec,
        text,
      });
    }
  }

  return result.sort((a, b) => a.time - b.time);
}

export function useLyrics(
  title?: string,
  artist?: string,
  position?: number,
  duration?: number,
  isPlaying?: boolean
) {
  const [lyrics, setLyrics] = useState<LyricLine[] | null>(null);
  const [currentLine, setCurrentLine] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const currentKeyRef = useRef<string>("");

  useEffect(() => {
    if (!title || !artist || title === "Spotify" || !isPlaying) {
      setLyrics(null);
      setCurrentLine(null);
      currentKeyRef.current = "";
      return;
    }

    const key = `${title.trim().toLowerCase()}__${artist.trim().toLowerCase()}`;
    if (key === currentKeyRef.current) {
      return;
    }
    currentKeyRef.current = key;

    if (lyricsCache.has(key)) {
      setLyrics(lyricsCache.get(key) || null);
      return;
    }

    const abortController = new AbortController();
    setIsLoading(true);

    const fetchLyrics = async () => {
      try {
        const cleanTitle = cleanTrackTitle(title);
        const cleanArt = artist
          ? artist.replace(/\s*(,|&|feat\.|ft\.).*$/i, "").trim()
          : "";

        if (!cleanTitle) {
          lyricsCache.set(key, null);
          if (currentKeyRef.current === key) setLyrics(null);
          return;
        }

        let data: any = null;

        // 1. Coba exact match get (track + artist + duration)
        if (cleanArt) {
          let getUrl = `https://lrclib.net/api/get?track_name=${encodeURIComponent(cleanTitle)}&artist_name=${encodeURIComponent(cleanArt)}`;
          if (duration && duration > 0) {
            getUrl += `&duration=${Math.round(duration)}`;
          }

          try {
            const resp = await fetch(getUrl, {
              signal: abortController.signal,
              headers: { "User-Agent": "WindowsIsland/1.0" },
            });
            if (resp.ok) {
              const json = await resp.json();
              if (json?.syncedLyrics) data = json;
            }
          } catch {}
        }

        // 2. Coba exact match get tanpa duration (jika durasi di database sedikit berbeda)
        if (!data?.syncedLyrics && cleanArt) {
          try {
            const resp = await fetch(
              `https://lrclib.net/api/get?track_name=${encodeURIComponent(cleanTitle)}&artist_name=${encodeURIComponent(cleanArt)}`,
              {
                signal: abortController.signal,
                headers: { "User-Agent": "WindowsIsland/1.0" },
              }
            );
            if (resp.ok) {
              const json = await resp.json();
              if (json?.syncedLyrics) data = json;
            }
          } catch {}
        }

        // 3. Coba search query dengan judul + artis
        if (!data?.syncedLyrics && cleanArt) {
          try {
            const searchUrl = `https://lrclib.net/api/search?q=${encodeURIComponent(`${cleanTitle} ${cleanArt}`)}`;
            const resp = await fetch(searchUrl, {
              signal: abortController.signal,
              headers: { "User-Agent": "WindowsIsland/1.0" },
            });
            if (resp.ok) {
              const list = await resp.json();
              if (Array.isArray(list)) {
                data = list.find((item: any) => Boolean(item.syncedLyrics));
              }
            }
          } catch {}
        }

        // 4. Fallback search HANYA BERDASARKAN JUDUL LAGU (sangat krusial untuk lagu cover / dangdut / koplo / beda penyanyi)
        if (!data?.syncedLyrics) {
          try {
            const searchUrl = `https://lrclib.net/api/search?q=${encodeURIComponent(cleanTitle)}`;
            const resp = await fetch(searchUrl, {
              signal: abortController.signal,
              headers: { "User-Agent": "WindowsIsland/1.0" },
            });
            if (resp.ok) {
              const list = await resp.json();
              if (Array.isArray(list)) {
                const syncedItems = list.filter((item: any) => Boolean(item.syncedLyrics));
                if (syncedItems.length > 0) {
                  if (duration && duration > 0) {
                    // Urutkan berdasarkan kemiripan durasi
                    syncedItems.sort(
                      (a: any, b: any) =>
                        Math.abs((a.duration || 0) - duration) -
                        Math.abs((b.duration || 0) - duration)
                    );
                  }
                  data = syncedItems[0];
                }
              }
            }
          } catch {}
        }

        if (data?.syncedLyrics) {
          const parsed = parseLrc(data.syncedLyrics);
          lyricsCache.set(key, parsed);
          if (currentKeyRef.current === key) {
            setLyrics(parsed);
          }
        } else {
          lyricsCache.set(key, null);
          if (currentKeyRef.current === key) {
            setLyrics(null);
          }
        }
      } catch (err: any) {
        if (err.name !== "AbortError") {
          lyricsCache.set(key, null);
          if (currentKeyRef.current === key) {
            setLyrics(null);
          }
        }
      } finally {
        if (currentKeyRef.current === key) {
          setIsLoading(false);
        }
      }
    };

    fetchLyrics();

    return () => {
      abortController.abort();
    };
  }, [title, artist, duration, isPlaying]);

  // Sinkronisasi baris lirik aktif sesuai detik pemutaran lagu saat ini
  useEffect(() => {
    if (!lyrics || lyrics.length === 0 || typeof position !== "number") {
      setCurrentLine(null);
      return;
    }

    let active: string | null = null;
    for (let i = 0; i < lyrics.length; i++) {
      if (lyrics[i].time <= position + 0.3) {
        active = lyrics[i].text;
      } else {
        break;
      }
    }

    setCurrentLine(active && active.trim().length > 0 ? active.trim() : null);
  }, [lyrics, position]);

  return {
    lyrics,
    currentLine,
    hasLyrics: Boolean(lyrics && lyrics.length > 0),
    isLoading,
  };
}
