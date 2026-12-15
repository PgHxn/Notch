import { useState, useEffect, useCallback, useRef } from "react";
import { invoke } from "@tauri-apps/api/core";
import { COMMANDS } from "../types";
import {
  STATIONS_URL,
  applyStation,
  averageForecast,
  forecastUrl,
  nearestStation,
  type Station,
} from "./weatherSources";

export type WeatherLocationSource = "windows" | "ipv4" | "cache";

export interface WeatherData {
  city: string;
  region: string;
  country: string;
  lat: number;
  lon: number;
  temp: number;
  weatherCode: number;
  isDay: boolean;
  /** Senja: 40 menit setelah matahari terbenam (untuk skena Golden Hour) */
  isDusk?: boolean;
  condition: string;
  icon: string;
  isLoading: boolean;
  lastUpdated: number;
  locationSource: WeatherLocationSource;
  locationAccuracy?: number;
  cloudCover?: number;
  precipitation?: number;
}

interface DeviceLocationResult {
  lat: number;
  lon: number;
  accuracy: number;
}

interface ResolvedLocation {
  lat: number;
  lon: number;
  city: string;
  region: string;
  country: string;
  source: WeatherLocationSource;
  accuracy?: number;
}

const STORAGE_KEY = "windows_island_weather_data";
const GEOCODE_CACHE_KEY = "windows_island_reverse_geo_cache";
const LAST_FIX_KEY = "windows_island_last_fix";
// Selama ini, lokasi Windows terakhir lebih bisa dipercaya daripada tebakan dari alamat IP
const LAST_FIX_MAX_AGE_MS = 12 * 60 * 60 * 1000;

function loadLastFix(): DeviceLocationResult | null {
  try {
    const fix = JSON.parse(localStorage.getItem(LAST_FIX_KEY) ?? "null");
    if (fix && Date.now() - fix.at < LAST_FIX_MAX_AGE_MS) return fix;
  } catch {}
  return null;
}

// Laporan bandara terbit tiap 30 menit, jadi tidak perlu diambil setiap refresh
const STATIONS_TTL_MS = 10 * 60 * 1000;
let stationCache: { at: number; data: Station[] } = { at: 0, data: [] };

async function fetchStations(): Promise<Station[]> {
  if (Date.now() - stationCache.at < STATIONS_TTL_MS) return stationCache.data;
  try {
    const res = await fetch(STATIONS_URL, { signal: AbortSignal.timeout(6000) });
    if (res.ok) stationCache = { at: Date.now(), data: (await res.json()).data ?? [] };
  } catch {}
  return stationCache.data;
}

// Peta lengkap kondisi WMO Open-Meteo — teks dipertahankan apa adanya
// agar konsisten dengan layanan cuaca lainnya (termasuk web resmi Samsung).
const WEATHER_CONDITIONS: Record<number, { condition: string; icon: string }> = {
  0: { condition: "Cerah", icon: "☀️" },
  1: { condition: "Berawan", icon: "🌤️" },
  2: { condition: "Berawan", icon: "⛅" },
  3: { condition: "Mendung", icon: "☁️" },
  45: { condition: "Berkabut", icon: "🌫️" },
  48: { condition: "Berkabut", icon: "🌫️" },
  51: { condition: "Gerimis", icon: "🌦️" },
  53: { condition: "Gerimis", icon: "🌦️" },
  55: { condition: "Gerimis", icon: "🌦️" },
  56: { condition: "Gerimis Beku", icon: "🌧️" },
  57: { condition: "Gerimis Beku", icon: "🌧️" },
  61: { condition: "Hujan Ringan", icon: "🌦️" },
  63: { condition: "Hujan", icon: "🌧️" },
  65: { condition: "Hujan Lebat", icon: "🌧️" },
  66: { condition: "Hujan Beku", icon: "🌧️" },
  67: { condition: "Hujan Beku", icon: "🌧️" },
  71: { condition: "Salju Ringan", icon: "🌨️" },
  73: { condition: "Salju", icon: "❄️" },
  75: { condition: "Salju Lebat", icon: "❄️" },
  77: { condition: "Salju", icon: "❄️" },
  80: { condition: "Hujan Lokal", icon: "🌦️" },
  81: { condition: "Hujan Lokal", icon: "🌦️" },
  82: { condition: "Hujan Lokal", icon: "⛈️" },
  85: { condition: "Salju Lokal", icon: "🌨️" },
  86: { condition: "Salju Lokal", icon: "🌨️" },
  95: { condition: "Badai Petir", icon: "⛈️" },
  96: { condition: "Badai Petir", icon: "⛈️" },
  99: { condition: "Badai Petir", icon: "⛈️" },
};

function parseWeatherCode(code: number, isDay: boolean): { condition: string; icon: string } {
  const base = WEATHER_CONDITIONS[code];
  if (!base) return { condition: "Cerah", icon: isDay ? "☀️" : "🌙" };
  // Matahari & bulan hanya relevan saat langit benar-benar cerah
  if (code === 0) return { condition: base.condition, icon: isDay ? "☀️" : "🌙" };
  return base;
}

const DEFAULT_WEATHER: WeatherData = {
  city: "Lokasi Anda",
  region: "",
  country: "ID",
  lat: -6.993,
  lon: 110.421,
  temp: 29,
  weatherCode: 1,
  isDay: true,
  condition: "Berawan",
  icon: "🌤️",
  isLoading: true,
  lastUpdated: 0,
  locationSource: "cache",
};

function cleanPlaceName(raw?: string): string {
  if (!raw) return "";
  return raw
    .replace(/^Kota\s+/i, "")
    .replace(/^Kabupaten\s+/i, "")
    .replace(/^Daerah Khusus Ibukota\s+/i, "")
    .trim();
}

async function reverseGeocode(
  lat: number,
  lon: number,
  fallback: WeatherData
): Promise<{ city: string; region: string; country: string }> {
  const cacheKey = `${lat.toFixed(2)},${lon.toFixed(2)}`;
  try {
    const cachedRaw = localStorage.getItem(GEOCODE_CACHE_KEY);
    if (cachedRaw) {
      const cached = JSON.parse(cachedRaw);
      if (cached && cached.key === cacheKey && cached.city) {
        return {
          city: cached.city,
          region: cached.region || "",
          country: cached.country || "Indonesia",
        };
      }
    }
  } catch {}

  // 1. Primary: BigDataCloud (cepat, tanpa API key, CORS aman)
  try {
    const url = `https://api.bigdatacloud.net/data/reverse-geocode-client?latitude=${lat.toFixed(4)}&longitude=${lon.toFixed(4)}&localityLanguage=id`;
    const res = await fetch(url, { signal: AbortSignal.timeout(4500) });
    if (res.ok) {
      const data = await res.json();
      const city = cleanPlaceName(data.city || data.locality || data.principalSubdivision);
      const region = cleanPlaceName(data.principalSubdivision || "");
      const country = data.countryName || "Indonesia";
      if (city) {
        try {
          localStorage.setItem(
            GEOCODE_CACHE_KEY,
            JSON.stringify({ key: cacheKey, city, region, country })
          );
        } catch {}
        return { city, region, country };
      }
    }
  } catch {}

  // 2. Fallback: OpenStreetMap Nominatim
  try {
    const url = `https://nominatim.openstreetmap.org/reverse?lat=${lat.toFixed(4)}&lon=${lon.toFixed(4)}&format=json&accept-language=id`;
    const res = await fetch(url, { signal: AbortSignal.timeout(4500) });
    if (res.ok) {
      const data = await res.json();
      const addr = data?.address || {};
      const city = cleanPlaceName(addr.city || addr.town || addr.county || addr.suburb);
      const region = cleanPlaceName(addr.state || "");
      const country = addr.country || "Indonesia";
      if (city) {
        try {
          localStorage.setItem(
            GEOCODE_CACHE_KEY,
            JSON.stringify({ key: cacheKey, city, region, country })
          );
        } catch {}
        return { city, region, country };
      }
    }
  } catch {}

  return {
    city: fallback.city && fallback.city !== "Lokasi Anda" ? fallback.city : "Semarang",
    region: fallback.region || "",
    country: fallback.country || "Indonesia",
  };
}

async function detectLaptopLocation(fallback: WeatherData): Promise<ResolvedLocation> {
  // 1. Prioritas Utama: Windows Native Location Service (presisi ~150-250m).
  //    Diuji ulang setiap refresh agar lokasi tidak "nyangkut"; hasil terakhir
  //    hanya dipakai kalau percobaan kali ini gagal.
  let nativeLoc: DeviceLocationResult | null = null;
  try {
    const result = await invoke<DeviceLocationResult | null>(COMMANDS.GET_DEVICE_LOCATION);
    if (
      result &&
      Number.isFinite(result.lat) &&
      Number.isFinite(result.lon) &&
      !(result.lat === 0 && result.lon === 0)
    ) {
      nativeLoc = result;
      localStorage.setItem(LAST_FIX_KEY, JSON.stringify({ ...result, at: Date.now() }));
    }
  } catch {}

  nativeLoc ??= loadLastFix();
  if (nativeLoc) {
    const place = await reverseGeocode(nativeLoc.lat, nativeLoc.lon, fallback);
    return {
      lat: nativeLoc.lat,
      lon: nativeLoc.lon,
      city: place.city,
      region: place.region,
      country: place.country,
      source: "windows",
      accuracy: Math.round(nativeLoc.accuracy || 200),
    };
  }

  // 2. Fallback: geojs.io (baca IPv4 langsung, tanpa langkah perantara IP)
  try {
    const res = await fetch("https://get.geojs.io/v1/ip/geo.json", {
      signal: AbortSignal.timeout(4500),
    });
    if (res.ok) {
      const data = await res.json();
      const lat = Number(data?.latitude);
      const lon = Number(data?.longitude);
      if (Number.isFinite(lat) && Number.isFinite(lon)) {
        return {
          lat,
          lon,
          city: cleanPlaceName(data.city) || fallback.city,
          region: cleanPlaceName(data.region) || fallback.region,
          country: data.country || fallback.country,
          source: "ipv4",
        };
      }
    }
  } catch {}

  // 3. Fallback sekunder: ipwho.is (paksa IPv4 agar tidak kena bug routing IPv6 ISP)
  try {
    const ipRes = await fetch("https://api4.ipify.org?format=json", {
      signal: AbortSignal.timeout(4000),
    });
    if (ipRes.ok) {
      const ipJson = await ipRes.json();
      const ipv4 = typeof ipJson?.ip === "string" ? ipJson.ip.trim() : "";
      if (ipv4) {
        const geoRes = await fetch(`https://ipwho.is/${encodeURIComponent(ipv4)}`, {
          signal: AbortSignal.timeout(5000),
        });
        if (geoRes.ok) {
          const data = await geoRes.json();
          if (
            data &&
            data.success !== false &&
            typeof data.latitude === "number" &&
            typeof data.longitude === "number"
          ) {
            return {
              lat: data.latitude,
              lon: data.longitude,
              city: cleanPlaceName(data.city) || fallback.city,
              region: cleanPlaceName(data.region) || fallback.region,
              country: data.country || fallback.country,
              source: "ipv4",
            };
          }
        }
      }
    }
  } catch {}

  return {
    lat: fallback.lat || -6.993,
    lon: fallback.lon || 110.421,
    city: fallback.city && fallback.city !== "Lokasi Anda" ? fallback.city : "Semarang",
    region: fallback.region || "Jawa Tengah",
    country: fallback.country || "Indonesia",
    source: "cache",
  };
}

// Batas senja lokal: 40 menit setelah matahari terbenam
const DUSK_BUFFER_MS = 40 * 60 * 1000;

export function useWeather() {
  const [weather, setWeather] = useState<WeatherData>(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved);
        return {
          ...DEFAULT_WEATHER,
          ...parsed,
          isLoading: false,
        };
      }
    } catch {}
    return DEFAULT_WEATHER;
  });

  const weatherRef = useRef(weather);
  weatherRef.current = weather;
  const isFetchingRef = useRef(false);

  const fetchWeather = useCallback(async () => {
    if (isFetchingRef.current) return;
    isFetchingRef.current = true;

    try {
      // 1. Dapatkan lokasi presisi (Windows Location -> GeoIP, tanpa cache lama)
      const loc = await detectLaptopLocation(weatherRef.current);

      // 2. Rata-rata 5 model Open-Meteo (termasuk sunrise/sunset untuk deteksi
      //    siang/malam & senja), lalu pengamatan bandara terdekat kalau ada
      const stationsPromise = fetchStations();
      const meteoRes = await fetch(forecastUrl(loc.lat, loc.lon), {
        signal: AbortSignal.timeout(6000),
      });

      if (!meteoRes.ok) throw new Error("Gagal mengambil data Open-Meteo");

      const now = Date.now();
      const forecast = averageForecast(await meteoRes.json(), now);
      const station = nearestStation(await stationsPromise, loc.lat, loc.lon, now);
      const current = station ? applyStation(forecast, station) : forecast;
      const temp = Math.round(current.temp);
      const { weatherCode, precipitation, cloudCover } = current;

      // Hitung siang/malam & senja berdasarkan sunrise/sunset lokal
      let isDay = true;
      let isDusk = false;
      const { sunriseMs, sunsetMs } = forecast;
      if (sunriseMs && sunsetMs) {
        isDay = now >= sunriseMs && now < sunsetMs;
        isDusk = now >= sunsetMs && now < sunsetMs + DUSK_BUFFER_MS;
      }

      const { condition, icon } = parseWeatherCode(weatherCode, isDay || isDusk);

      const newWeather: WeatherData = {
        city: loc.city,
        region: loc.region,
        country: loc.country,
        lat: loc.lat,
        lon: loc.lon,
        temp,
        weatherCode,
        isDay,
        isDusk,
        condition,
        icon,
        isLoading: false,
        lastUpdated: Date.now(),
        locationSource: loc.source,
        locationAccuracy: loc.accuracy,
        cloudCover,
        precipitation,
      };

      setWeather(newWeather);
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(newWeather));
      } catch {}
    } catch (err) {
      console.error("Gagal sinkronisasi info cuaca:", err);
      setWeather((prev) => ({ ...prev, isLoading: false }));
    } finally {
      isFetchingRef.current = false;
    }
  }, []);

  useEffect(() => {
    fetchWeather();
    // Refresh otomatis setiap 3 menit agar cuaca selalu real-time
    const interval = setInterval(fetchWeather, 3 * 60 * 1000);
    window.addEventListener("online", fetchWeather);
    // Refresh saat aplikasi terlihat kembali (misal pengguna baru menutup tab cuaca di web)
    const onVisible = () => {
      if (document.visibilityState === "visible") fetchWeather();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(interval);
      window.removeEventListener("online", fetchWeather);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [fetchWeather]);

  // Format ringkas untuk Notch Closed (misal: "🌦️ 32°" atau "☀️ 31°")
  const formattedShort = `${weather.icon} ${Math.round(weather.temp)}°`;

  // URL resmi The Weather Channel (sumber Samsung One UI Weather) sesuai koordinat presisi laptop
  const weatherWebUrl = `https://weather.com/id-ID/weather/today/l/${weather.lat.toFixed(4)},${weather.lon.toFixed(4)}`;

  return {
    weather,
    formattedShort,
    weatherWebUrl,
    refreshWeather: fetchWeather,
  };
}
