import { memo } from "react";
import type { WeatherData } from "../../hooks/useWeather";

export type WeatherScene =
  | "sunny-cloudy"
  | "hot-sunny"
  | "golden-hour"
  | "overcast"
  | "rain"
  | "storm"
  | "fog"
  | "night";

export type WeatherTone = "bright" | "mid" | "dark";

export const WEATHER_PREVIEW_ORDER: Array<WeatherScene | "auto"> = [
  "auto",
  "sunny-cloudy",
  "hot-sunny",
  "golden-hour",
  "overcast",
  "rain",
  "storm",
  "fog",
  "night",
];

export const WEATHER_SCENE_META: Record<
  WeatherScene,
  { label: string; tone: WeatherTone }
> = {
  "sunny-cloudy": { label: "Sebagian Berawan", tone: "bright" },
  "hot-sunny": { label: "Cerah Panas", tone: "bright" },
  "golden-hour": { label: "Senja", tone: "mid" },
  overcast: { label: "Mendung", tone: "mid" },
  rain: { label: "Hujan", tone: "dark" },
  storm: { label: "Badai Petir", tone: "dark" },
  fog: { label: "Berkabut", tone: "mid" },
  night: { label: "Malam", tone: "dark" },
};

export function resolveWeatherScene(
  weather?: WeatherData,
  overrideScene?: WeatherScene | "auto"
): { scene: WeatherScene; tone: WeatherTone; label: string } {
  if (overrideScene && overrideScene !== "auto") {
    const meta = WEATHER_SCENE_META[overrideScene];
    return { scene: overrideScene, tone: meta.tone, label: meta.label };
  }

  const code = weather?.weatherCode ?? 1;
  const isDay = weather?.isDay ?? true;
  const isDusk = weather?.isDusk ?? false;
  const temp = weather?.temp ?? 29;

  let scene: WeatherScene;

  if (code === 95 || code === 96 || code === 99) {
    scene = "storm";
  } else if ((code >= 51 && code <= 67) || (code >= 80 && code <= 82)) {
    scene = "rain";
  } else if (code === 45 || code === 48) {
    scene = "fog";
  } else if (!isDay && !isDusk) {
    scene = "night";
  } else if (isDusk) {
    // Senja hanya menggantikan skena cerah / berawan ringan
    scene = code <= 2 ? "golden-hour" : "overcast";
  } else {
    // Siang: skena "Cerah Panas" hanya untuk langit benar-benar cerah & panas,
    // agar "Hujan Lokal" / "Mendung" tidak pernah tampil sebagai cerah.
    if (code === 0 && temp >= 33) {
      scene = "hot-sunny";
    } else if (code === 3) {
      scene = "overcast";
    } else if (code === 0 || code === 1 || code === 2) {
      scene = "sunny-cloudy";
    } else {
      scene = "sunny-cloudy";
    }
  }

  const meta = WEATHER_SCENE_META[scene];
  return { scene, tone: meta.tone, label: meta.label };
}

interface WeatherBackdropProps {
  variant: "mini" | "expanded";
  weather?: WeatherData;
  overrideScene?: WeatherScene | "auto";
}

// Palet horizon laut & bukit bergaya Samsung One UI Weather per kondisi cuaca
const LANDSCAPE_PALETTE: Record<
  WeatherScene,
  {
    seaTop: string;
    seaBottom: string;
    shimmer: string;
    hillFarTop: string;
    hillFarBottom: string;
    hillNearTop: string;
    hillNearBottom: string;
  }
> = {
  "sunny-cloudy": {
    seaTop: "#5ec1e6",
    seaBottom: "#3594c7",
    shimmer: "rgba(225, 248, 255, 0.52)",
    hillFarTop: "#6bb494",
    hillFarBottom: "#3d8676",
    hillNearTop: "#5aa482",
    hillNearBottom: "#2a6966",
  },
  "hot-sunny": {
    seaTop: "#66ccf0",
    seaBottom: "#2f8dc9",
    shimmer: "rgba(255, 247, 214, 0.56)",
    hillFarTop: "#7bb88a",
    hillFarBottom: "#45886c",
    hillNearTop: "#64a678",
    hillNearBottom: "#2f6b5f",
  },
  "golden-hour": {
    seaTop: "#d9926c",
    seaBottom: "#5c6082",
    shimmer: "rgba(255, 215, 168, 0.48)",
    hillFarTop: "#5f5b78",
    hillFarBottom: "#363954",
    hillNearTop: "#444761",
    hillNearBottom: "#23283d",
  },
  overcast: {
    seaTop: "#627c94",
    seaBottom: "#445c73",
    shimmer: "rgba(216, 230, 245, 0.25)",
    hillFarTop: "#56707c",
    hillFarBottom: "#3b525f",
    hillNearTop: "#445e6a",
    hillNearBottom: "#2c414d",
  },
  rain: {
    seaTop: "#3c5870",
    seaBottom: "#253b50",
    shimmer: "rgba(180, 212, 238, 0.2)",
    hillFarTop: "#344e5e",
    hillFarBottom: "#213644",
    hillNearTop: "#28404f",
    hillNearBottom: "#172936",
  },
  storm: {
    seaTop: "#293952",
    seaBottom: "#172234",
    shimmer: "rgba(176, 198, 235, 0.18)",
    hillFarTop: "#233045",
    hillFarBottom: "#151f30",
    hillNearTop: "#1a2538",
    hillNearBottom: "#0f1726",
  },
  fog: {
    seaTop: "#7a8c9c",
    seaBottom: "#5b6d7d",
    shimmer: "rgba(235, 242, 248, 0.34)",
    hillFarTop: "#6a7e8a",
    hillFarBottom: "#4d606c",
    hillNearTop: "#586d79",
    hillNearBottom: "#3c4f5b",
  },
  night: {
    seaTop: "#1b3358",
    seaBottom: "#0f1f3a",
    shimmer: "rgba(196, 222, 255, 0.28)",
    hillFarTop: "#192d4a",
    hillFarBottom: "#101e36",
    hillNearTop: "#13233d",
    hillNearBottom: "#0b1528",
  },
};

const MINI_STARS = [
  { x: 14, y: 22, r: 1.2, d: "0s" },
  { x: 26, y: 54, r: 1.0, d: "0.9s" },
  { x: 42, y: 26, r: 1.4, d: "1.6s" },
  { x: 58, y: 48, r: 1.0, d: "0.4s" },
  { x: 71, y: 24, r: 1.3, d: "1.2s" },
  { x: 84, y: 46, r: 1.1, d: "2.1s" },
  { x: 92, y: 20, r: 1.2, d: "0.7s" },
];

const EXPANDED_STARS = [
  { x: 9, y: 12, r: 1.3, d: "0s" },
  { x: 18, y: 24, r: 1.0, d: "1.1s" },
  { x: 27, y: 10, r: 1.5, d: "0.5s" },
  { x: 36, y: 20, r: 1.0, d: "1.8s" },
  { x: 48, y: 14, r: 1.3, d: "0.8s" },
  { x: 61, y: 11, r: 1.1, d: "2.2s" },
  { x: 72, y: 22, r: 1.4, d: "0.3s" },
  { x: 82, y: 15, r: 1.0, d: "1.5s" },
  { x: 91, y: 25, r: 1.2, d: "0.9s" },
  { x: 14, y: 36, r: 0.9, d: "1.4s" },
  { x: 66, y: 33, r: 0.9, d: "2.0s" },
];

function WeatherBackdrop({
  variant,
  weather,
  overrideScene = "auto",
}: WeatherBackdropProps) {
  const { scene } = resolveWeatherScene(weather, overrideScene);
  const palette = LANDSCAPE_PALETTE[scene];
  const uid = `wb-${variant}-${scene}`;

  const showSun =
    scene === "sunny-cloudy" || scene === "hot-sunny" || scene === "golden-hour";
  const showClouds =
    scene === "sunny-cloudy" ||
    scene === "overcast" ||
    scene === "rain" ||
    scene === "storm" ||
    scene === "golden-hour" ||
    scene === "night";
  const showRain = scene === "rain" || scene === "storm";
  const showLightning = scene === "storm";
  const showFog = scene === "fog" || scene === "rain";
  const showNightSky = scene === "night";

  return (
    <div
      className={`oneui-weather-bg ${variant} scene-${scene}`}
      aria-hidden="true"
    >
      {/* 1. Langit Atmosferik Dasar */}
      <div className="owb-sky" />

      {/* 2. Cahaya Matahari / Senja */}
      {showSun && (
        <div className="owb-sun-layer">
          <span className="owb-sun-halo" />
          <span className="owb-sun-core" />
          {variant === "expanded" && scene !== "golden-hour" && (
            <span className="owb-sun-rays" />
          )}
        </div>
      )}

      {/* 3. Bintang & Cahaya Bulan (Malam) */}
      {showNightSky && (
        <div className="owb-night-layer">
          <span className="owb-moon-halo" />
          {(variant === "mini" ? MINI_STARS : EXPANDED_STARS).map((s, idx) => (
            <span
              key={idx}
              className="owb-star"
              style={{
                left: `${s.x}%`,
                top: `${s.y}%`,
                width: `${s.r * 2}px`,
                height: `${s.r * 2}px`,
                animationDelay: s.d,
              }}
            />
          ))}
        </div>
      )}

      {/* 4. Awan Berlapis Melayang Halus */}
      {showClouds && (
        <div className="owb-clouds-layer">
          <span className="owb-cloud c1" />
          <span className="owb-cloud c2" />
          <span className="owb-cloud c3" />
          {variant === "expanded" && <span className="owb-cloud c4" />}
        </div>
      )}

      {/* 5. Kabut Atmosferik */}
      {showFog && (
        <div className="owb-fog-layer">
          <span className="owb-fog f1" />
          <span className="owb-fog f2" />
        </div>
      )}

      {/* 6. Kilatan Petir di Balik Awan (Badai Petir) */}
      {showLightning && <div className="owb-lightning-flash" />}

      {/* 7. Tetesan Hujan Miring Berlapis */}
      {showRain && (
        <div className={`owb-rain-layer ${scene === "storm" ? "heavy" : ""}`}>
          <span className="owb-rain-sheet far" />
          <span className="owb-rain-sheet near" />
        </div>
      )}

      {/* 8. Siluet Horizon Laut & Bukit Lembut (Khusus Mode Expanded — Idle Fokus Langit) */}
      {variant === "expanded" && (
        <svg
          className="owb-landscape-svg"
          viewBox="0 0 480 140"
          preserveAspectRatio="none"
        >
          <defs>
            <linearGradient id={`${uid}-sea`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={palette.seaTop} stopOpacity="0.88" />
              <stop offset="100%" stopColor={palette.seaBottom} stopOpacity="0.96" />
            </linearGradient>
            <linearGradient id={`${uid}-far`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={palette.hillFarTop} stopOpacity="0.9" />
              <stop offset="100%" stopColor={palette.hillFarBottom} stopOpacity="0.98" />
            </linearGradient>
            <linearGradient id={`${uid}-near`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={palette.hillNearTop} stopOpacity="0.95" />
              <stop offset="100%" stopColor={palette.hillNearBottom} stopOpacity="1" />
            </linearGradient>
            <linearGradient id={`${uid}-shimmer`} x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor={palette.shimmer} stopOpacity="0" />
              <stop offset="35%" stopColor={palette.shimmer} stopOpacity="0.7" />
              <stop offset="68%" stopColor={palette.shimmer} stopOpacity="1" />
              <stop offset="100%" stopColor={palette.shimmer} stopOpacity="0" />
            </linearGradient>
          </defs>

          {/* Horizon Pulau / Pegunungan Sangat Jauh */}
          <path
            d="M 0 54 Q 72 44, 152 50 T 320 46 Q 406 40, 480 48 L 480 76 L 0 76 Z"
            fill={palette.seaTop}
            opacity="0.45"
          />

          {/* Lapisan Laut Tenang */}
          <rect x="0" y="52" width="480" height="88" fill={`url(#${uid}-sea)`} />

          {/* Pantulan Cahaya di Permukaan Air */}
          <ellipse cx="310" cy="64" rx="135" ry="7" fill={`url(#${uid}-shimmer)`} />
          <ellipse cx="220" cy="76" rx="165" ry="5" fill={`url(#${uid}-shimmer)`} opacity="0.58" />

          {/* Bukit Jauh (Pesisir Lembut) */}
          <path
            d="M 0 92 C 84 78, 178 86, 272 82 C 354 78, 424 72, 480 84 L 480 140 L 0 140 Z"
            fill={`url(#${uid}-far)`}
          />

          {/* Bukit Dekat (Bawah) */}
          <path
            d="M 0 106 C 95 94, 195 98, 294 103 C 378 107, 434 94, 480 99 L 480 140 L 0 140 Z"
            fill={`url(#${uid}-near)`}
          />
        </svg>
      )}

      {/* 9. Adaptive Readability Scrim agar Teks & Kartu Kaca Tetap 100% Tajam */}
      <div className="owb-readability-scrim" />
    </div>
  );
}

export default memo(
  WeatherBackdrop,
  (prev, next) =>
    prev.variant === next.variant &&
    prev.overrideScene === next.overrideScene &&
    prev.weather?.weatherCode === next.weather?.weatherCode &&
    prev.weather?.isDay === next.weather?.isDay &&
    prev.weather?.isDusk === next.weather?.isDusk &&
    Math.round(prev.weather?.temp ?? 0) === Math.round(next.weather?.temp ?? 0)
);
