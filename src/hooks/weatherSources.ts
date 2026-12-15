// Pengolahan data cuaca tanpa React: rata-rata beberapa model, lalu dikoreksi pengamatan bandara terdekat.

const MODELS = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless", "meteofrance_seamless", "ukmo_seamless"];

/** Rata-rata curah hujan per jam dari semua model yang dianggap hujan. */
const RAIN_MM = 0.5;
const STATION_MAX_KM = 25;
const STATION_MAX_AGE_MS = 90 * 60 * 1000;

/** Semua bandara Indonesia sekaligus, jadi lokasi pengguna tidak ikut terkirim. */
export const STATIONS_URL = "https://mesonet.agron.iastate.edu/api/1/currents.json?network=ID__ASOS";

export function forecastUrl(lat: number, lon: number): string {
  return `https://api.open-meteo.com/v1/forecast?latitude=${lat.toFixed(4)}&longitude=${lon.toFixed(4)}&hourly=temperature_2m,precipitation,weather_code,cloud_cover&daily=sunrise,sunset&past_hours=2&forecast_hours=3&forecast_days=1&timezone=auto&timeformat=unixtime&models=${MODELS.join(",")}`;
}

export interface Conditions {
  temp: number;
  weatherCode: number;
  precipitation: number;
  cloudCover: number;
}

export interface Forecast extends Conditions {
  sunriseMs?: number;
  sunsetMs?: number;
}

export interface Station {
  lat: number;
  lon: number;
  utc_valid: string;
  tmpf: number | null;
  wxcodes: string | string[] | null;
  skyc1?: string | null;
  skyc2?: string | null;
  skyc3?: string | null;
  skyc4?: string | null;
}

type Series = Record<string, Array<number | null> | undefined>;

const mean = (values: number[]) => values.reduce((a, b) => a + b, 0) / values.length;

function skyCode(cloudCover: number): number {
  if (cloudCover < 25) return 0;
  if (cloudCover < 50) return 1;
  if (cloudCover < 85) return 2;
  return 3;
}

export function averageForecast(data: { hourly: Series; daily?: Series }, now: number): Forecast {
  const times = (data.hourly.time ?? []) as number[];
  if (!times.length) throw new Error("Data cuaca kosong");
  let hour = 0;
  times.forEach((t, i) => {
    if (Math.abs(t * 1000 - now) < Math.abs(times[hour] * 1000 - now)) hour = i;
  });

  const values = (field: string) =>
    MODELS.map((m) => data.hourly[`${field}_${m}`]?.[hour]).filter((v): v is number => typeof v === "number");

  const temps = values("temperature_2m");
  if (!temps.length) throw new Error("Data cuaca kosong");
  const rains = values("precipitation");
  const clouds = values("cloud_cover");
  const codes = values("weather_code");

  const precipitation = rains.length ? mean(rains) : 0;
  const cloudCover = clouds.length ? mean(clouds) : 0;

  let weatherCode: number;
  if (precipitation >= RAIN_MM) {
    const thunder = codes.filter((c) => c >= 95).length >= 2;
    weatherCode = thunder ? 95 : precipitation < 2.5 ? 61 : precipitation < 7.5 ? 63 : 65;
  } else {
    const fog = codes.filter((c) => c === 45 || c === 48).length >= 3;
    weatherCode = fog ? 45 : skyCode(cloudCover);
  }

  const daily = (field: string) => {
    for (const m of MODELS) {
      const v = data.daily?.[`${field}_${m}`]?.[0];
      if (typeof v === "number") return v * 1000;
    }
    return undefined;
  };

  return {
    temp: mean(temps),
    weatherCode,
    precipitation,
    cloudCover,
    sunriseMs: daily("sunrise"),
    sunsetMs: daily("sunset"),
  };
}

function distanceKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const rad = Math.PI / 180;
  const x = (lon2 - lon1) * rad * Math.cos(((lat1 + lat2) / 2) * rad);
  const y = (lat2 - lat1) * rad;
  return Math.hypot(x, y) * 6371;
}

export function nearestStation(stations: Station[], lat: number, lon: number, now: number): Station | undefined {
  let best: Station | undefined;
  let bestKm = STATION_MAX_KM;
  for (const s of stations) {
    const age = now - Date.parse(s.utc_valid);
    if (!(age < STATION_MAX_AGE_MS)) continue;
    const km = distanceKm(lat, lon, s.lat, s.lon);
    if (km <= bestKm) {
      best = s;
      bestKm = km;
    }
  }
  return best;
}

/** Kode WMO dari kejadian di bandara, atau undefined kalau tidak ada hujan/petir/kabut di tempatnya. */
function stationEvent(wxcodes: Station["wxcodes"]): number | undefined {
  const tokens = (Array.isArray(wxcodes) ? wxcodes : (wxcodes ?? "").split(" ")).filter(
    (t) => t && !t.startsWith("VC") // VC = di sekitar, bukan di bandara
  );
  const rain = tokens.find((t) => t.includes("RA"));
  // "TS" tanpa RA = petir terdengar tetapi bandara kering
  if (rain && tokens.some((t) => t.includes("TS"))) return 95;
  if (rain) return rain.startsWith("-") ? 61 : rain.startsWith("+") ? 65 : 63;
  if (tokens.some((t) => t.includes("DZ"))) return 53;
  if (tokens.some((t) => t.endsWith("FG"))) return 45;
  return undefined;
}

const SKY_CODES: Record<string, number> = { SKC: 0, CLR: 0, NSC: 0, NCD: 0, FEW: 1, SCT: 2, BKN: 2, OVC: 3 };

/** Pengamatan nyata menang atas model, termasuk saat model bilang hujan tetapi bandara kering. */
export function applyStation(forecast: Conditions, station: Station): Conditions {
  const event = stationEvent(station.wxcodes);
  const sky = [station.skyc1, station.skyc2, station.skyc3, station.skyc4]
    .map((c) => SKY_CODES[(c ?? "").trim()])
    .filter((c) => c !== undefined);
  const dryCode = sky.length ? Math.max(...sky) : skyCode(forecast.cloudCover);
  const wet = event !== undefined && event >= 51;

  return {
    temp: typeof station.tmpf === "number" ? ((station.tmpf - 32) * 5) / 9 : forecast.temp,
    weatherCode: event ?? dryCode,
    precipitation: wet ? forecast.precipitation : 0,
    cloudCover: forecast.cloudCover,
  };
}
