import React from "react";

// Standardized monochrome notification icon resources sourced from
// BetterAndroid/android-notification-icon-project (ANIP, Apache-2.0 License)
import anipAppleMusic from "../../assets/anip/applemusic.png";
import anipBattery from "../../assets/anip/battery.png";
import anipBluetooth from "../../assets/anip/bluetooth.png";
import anipBrowser from "../../assets/anip/browser.png";
import anipCalendar from "../../assets/anip/calendar.png";
import anipClock from "../../assets/anip/clock.png";
import anipCloud from "../../assets/anip/cloud.png";
import anipDownloads from "../../assets/anip/downloads.png";
import anipDuolingo from "../../assets/anip/duolingo.png";
import anipEdge from "../../assets/anip/edge.png";
import anipEpic from "../../assets/anip/epic.png";
import anipFiles from "../../assets/anip/files.png";
import anipFirefox from "../../assets/anip/firefox.png";
import anipGallery from "../../assets/anip/gallery.png";
import anipMail from "../../assets/anip/mail.png";
import anipMessages from "../../assets/anip/messages.png";
import anipMusic from "../../assets/anip/music.png";
import anipNotes from "../../assets/anip/notes.png";
import anipOutlook from "../../assets/anip/outlook.png";
import anipSecurity from "../../assets/anip/security.png";
import anipSettings from "../../assets/anip/settings.png";
import anipShare from "../../assets/anip/share.png";
import anipSteam from "../../assets/anip/steam.png";
import anipTiktok from "../../assets/anip/tiktok.png";
import anipUpdate from "../../assets/anip/update.png";
import anipWeather from "../../assets/anip/weather.png";
import anipWechat from "../../assets/anip/wechat.png";
import anipWps from "../../assets/anip/wps.png";

export interface AppBrand {
  key: string;
  name: string;
  bg: string;
}

const ANIP_PNG_MAP: Record<string, string> = {
  edge: anipEdge,
  outlook: anipOutlook,
  firefox: anipFirefox,
  steam: anipSteam,
  tiktok: anipTiktok,
  epic: anipEpic,
  wechat: anipWechat,
  applemusic: anipAppleMusic,
  wps: anipWps,
  duolingo: anipDuolingo,
  settings: anipSettings,
  defender: anipSecurity,
  downloads: anipDownloads,
  storage: anipFiles,
  mail: anipMail,
  chat: anipMessages,
  browser: anipBrowser,
  bluetooth: anipBluetooth,
  calendar: anipCalendar,
  battery: anipBattery,
  update: anipUpdate,
  weather: anipWeather,
  clock: anipClock,
  notes: anipNotes,
  cloud: anipCloud,
  gallery: anipGallery,
  music: anipMusic,
  share: anipShare,
};

export function detectAppKey(appName = "", iconSymbol = "", appId = ""): string {
  const norm = `${appName} ${appId} ${iconSymbol}`.toLowerCase().trim();

  // Messaging & Social
  if (norm.includes("whatsapp")) return "whatsapp";
  if (norm.includes("telegram")) return "telegram";
  if (norm.includes("discord")) return "discord";
  if (norm.includes("wechat") || norm.includes("weixin")) return "wechat";
  if (norm.includes("instagram")) return "instagram";
  if (norm.includes("tiktok") || norm.includes("douyin")) return "tiktok";
  if (norm.includes("twitter") || norm === "x" || norm.includes(" x ") || norm.startsWith("x ")) return "x";
  if (norm.includes("slack")) return "slack";
  if (norm.includes("teams") || norm.includes("msteams")) return "teams";
  if (norm.includes("zoom")) return "zoom";

  // Media & Entertainment
  if (norm.includes("spotify")) return "spotify";
  if (norm.includes("apple music") || norm.includes("itunes")) return "applemusic";
  if (norm.includes("youtube")) return "youtube";
  if (norm.includes("steam")) return "steam";
  if (norm.includes("epic games") || norm.includes("epicgames")) return "epic";
  if (norm.includes("duolingo")) return "duolingo";

  // Browsers
  if (norm.includes("chrome") || norm.includes("chromium")) return "chrome";
  if (norm.includes("edge") || norm.includes("msedge")) return "edge";
  if (norm.includes("firefox") || norm.includes("mozilla")) return "firefox";
  if (norm.includes("brave") || norm.includes("opera") || norm.includes("vivaldi") || norm.includes("arc") || norm.includes("browser")) return "browser";

  // Mail & Productivity
  if (norm.includes("gmail")) return "gmail";
  if (norm.includes("outlook")) return "outlook";
  if (norm.includes("wps")) return "wps";
  if (norm.includes("notion")) return "notion";
  if (norm.includes("github")) return "github";
  if (norm.includes("visual studio") || norm.includes("vscode") || norm.includes("code.exe")) return "vscode";
  if (norm.includes("antigravity") || norm.includes("windows island") || norm.includes("notch")) return "antigravity";

  // OEM & Windows System Apps
  if (norm.includes("lenovo") || norm.includes("vantage")) return "lenovo";
  if (norm.includes("microsoft store") || norm.includes("windowsstore") || norm.includes("galaxy store") || norm.includes("store")) return "store";
  if (norm.includes("windows update") || norm.includes("pembaruan") || norm.includes("update")) return "update";
  if (norm.includes("defender") || norm.includes("sechealth") || norm.includes("security") || norm.includes("keamanan") || norm.includes("antivirus") || norm.includes("firewall")) return "defender";
  if (norm.includes("settings") || norm.includes("pengaturan") || norm.includes("control panel") || norm.includes("immersivecontrolpanel")) return "settings";
  if (norm.includes("bluetooth")) return "bluetooth";
  if (norm.includes("wifi") || norm.includes("wi-fi") || norm.includes("network") || norm.includes("jaringan") || norm.includes("nearby") || norm.includes("quick share")) return "share";
  if (norm.includes("onedrive") || norm.includes("google drive") || norm.includes("dropbox") || norm.includes("icloud") || norm.includes("cloud")) return "cloud";
  if (norm.includes("download") || norm.includes("unduh") || norm.includes("idm")) return "downloads";
  if (norm.includes("calendar") || norm.includes("kalender") || norm.includes("jadwal")) return "calendar";
  if (norm.includes("weather") || norm.includes("cuaca")) return "weather";
  if (norm.includes("clock") || norm.includes("alarm") || norm.includes("timer") || norm.includes("jam")) return "clock";
  if (norm.includes("note") || norm.includes("catatan") || norm.includes("notepad") || norm.includes("sticky")) return "notes";
  if (norm.includes("photo") || norm.includes("gallery") || norm.includes("snipping") || norm.includes("screenshot") || norm.includes("tangkapan") || norm.includes("camera")) return "gallery";
  if (norm.includes("storage") || norm.includes("disk") || norm.includes("explorer") || norm.includes("ruang penyimpanan") || norm.includes("usb") || norm.includes("file")) return "storage";
  if (norm.includes("battery") || norm.includes("baterai") || norm.includes("daya") || norm.includes("charger") || norm.includes("power")) return "battery";
  if (norm.includes("mail") || norm.includes("email") || norm.includes("thunderbird")) return "mail";
  if (norm.includes("music") || norm.includes("media") || norm.includes("vlc") || norm.includes("audio")) return "music";
  if (norm.includes("phone") || norm.includes("yourphone") || norm.includes("chat") || norm.includes("pesan") || norm.includes("message") || norm.includes("sms")) return "chat";

  return "default";
}

export function getAppBrand(appName = "", iconSymbol = "", fallbackBg = "", appId = ""): AppBrand {
  const key = detectAppKey(appName, iconSymbol, appId);

  switch (key) {
    case "whatsapp":
      return { key, name: "WhatsApp", bg: "linear-gradient(145deg, #2EE070 0%, #1DB954 100%)" };
    case "telegram":
      return { key, name: "Telegram", bg: "linear-gradient(145deg, #34B5F2 0%, #1E88C7 100%)" };
    case "discord":
      return { key, name: "Discord", bg: "#5865F2" };
    case "wechat":
      return { key, name: "WeChat", bg: "linear-gradient(145deg, #09D168 0%, #069E4E 100%)" };
    case "spotify":
      return { key, name: "Spotify", bg: "linear-gradient(145deg, #22CE5E 0%, #169C46 100%)" };
    case "applemusic":
      return { key, name: "Apple Music", bg: "linear-gradient(145deg, #FF3B5C 0%, #D81B60 100%)" };
    case "youtube":
      return { key, name: "YouTube", bg: "linear-gradient(145deg, #FF2A2A 0%, #CC0000 100%)" };
    case "chrome":
      return { key, name: "Chrome", bg: "linear-gradient(145deg, #4285F4 0%, #1A63D8 100%)" };
    case "edge":
      return { key, name: "Microsoft Edge", bg: "linear-gradient(145deg, #1EA7F8 0%, #0A5EC2 100%)" };
    case "firefox":
      return { key, name: "Firefox", bg: "linear-gradient(145deg, #FF823A 0%, #D93848 100%)" };
    case "gmail":
      return { key, name: "Gmail", bg: "linear-gradient(145deg, #F25042 0%, #C5221F 100%)" };
    case "outlook":
      return { key, name: "Outlook", bg: "linear-gradient(145deg, #1E90E8 0%, #0066B8 100%)" };
    case "mail":
      return { key, name: appName || "Mail", bg: "linear-gradient(145deg, #3E91FF 0%, #1D68D8 100%)" };
    case "instagram":
      return { key, name: "Instagram", bg: "linear-gradient(135deg, #F58529 0%, #E1306C 100%)" };
    case "x":
      return { key, name: "X", bg: "linear-gradient(145deg, #27272A 0%, #09090B 100%)" };
    case "tiktok":
      return { key, name: "TikTok", bg: "linear-gradient(145deg, #27272E 0%, #0E0E12 100%)" };
    case "github":
      return { key, name: "GitHub", bg: "linear-gradient(145deg, #343A42 0%, #161B22 100%)" };
    case "steam":
      return { key, name: "Steam", bg: "linear-gradient(145deg, #2C4A68 0%, #172434 100%)" };
    case "epic":
      return { key, name: "Epic Games", bg: "linear-gradient(145deg, #363A44 0%, #1B1D23 100%)" };
    case "slack":
      return { key, name: "Slack", bg: "#4A154B" };
    case "vscode":
      return { key, name: "VS Code", bg: "linear-gradient(145deg, #1C96EA 0%, #0066B8 100%)" };
    case "zoom":
      return { key, name: "Zoom", bg: "linear-gradient(145deg, #3C98FF 0%, #146CF0 100%)" };
    case "teams":
      return { key, name: "Microsoft Teams", bg: "#505AC9" };
    case "notion":
      return { key, name: "Notion", bg: "linear-gradient(145deg, #32343C 0%, #18191E 100%)" };
    case "wps":
      return { key, name: "WPS Office", bg: "linear-gradient(145deg, #F55F42 0%, #D13318 100%)" };
    case "duolingo":
      return { key, name: "Duolingo", bg: "linear-gradient(145deg, #66DB0C 0%, #4AA802 100%)" };
    case "lenovo":
      return { key, name: appName || "Lenovo Vantage", bg: "linear-gradient(145deg, #2B7BFF 0%, #1852CC 100%)" };
    case "store":
      return { key, name: appName || "Store", bg: "linear-gradient(145deg, #3E91FF 0%, #1C62D4 100%)" };
    case "antigravity":
      return { key, name: "Antigravity", bg: "linear-gradient(145deg, #2F3448 0%, #1A1D29 100%)" };
    case "defender":
      return { key, name: "Windows Security", bg: "linear-gradient(145deg, #1C93F5 0%, #0064C0 100%)" };
    case "settings":
      return { key, name: "Pengaturan", bg: "linear-gradient(145deg, #616B80 0%, #3E4556 100%)" };
    case "update":
      return { key, name: "Pembaruan", bg: "linear-gradient(145deg, #3E91FF 0%, #1E6BE0 100%)" };
    case "bluetooth":
      return { key, name: "Bluetooth", bg: "linear-gradient(145deg, #3B82F6 0%, #1D4ED8 100%)" };
    case "share":
      return { key, name: appName || "Jaringan", bg: "linear-gradient(145deg, #3E91FF 0%, #2563EB 100%)" };
    case "cloud":
      return { key, name: appName || "Cloud", bg: "linear-gradient(145deg, #22A7F0 0%, #0277BD 100%)" };
    case "downloads":
      return { key, name: "Unduhan", bg: "linear-gradient(145deg, #3E91FF 0%, #1E63D6 100%)" };
    case "calendar":
      return { key, name: "Kalender", bg: "linear-gradient(145deg, #3288F5 0%, #185EC2 100%)" };
    case "weather":
      return { key, name: "Cuaca", bg: "linear-gradient(145deg, #38BDF8 0%, #0284C7 100%)" };
    case "clock":
      return { key, name: "Jam", bg: "linear-gradient(145deg, #3E91FF 0%, #1D64D4 100%)" };
    case "notes":
      return { key, name: "Catatan", bg: "linear-gradient(145deg, #F5B82E 0%, #D48A06 100%)" };
    case "gallery":
      return { key, name: "Galeri", bg: "linear-gradient(145deg, #F45B9A 0%, #D1256F 100%)" };
    case "storage":
      return { key, name: "File & Disk", bg: "linear-gradient(145deg, #EA9228 0%, #C2650A 100%)" };
    case "battery":
      return { key, name: "Baterai", bg: "linear-gradient(145deg, #22C55E 0%, #15803D 100%)" };
    case "music":
      return { key, name: appName || "Media", bg: "linear-gradient(145deg, #FF4D6D 0%, #D92654 100%)" };
    case "chat":
      return { key, name: appName || "Pesan", bg: "linear-gradient(145deg, #3E91FF 0%, #226CE0 100%)" };
    case "browser":
      return { key, name: appName || "Browser", bg: "linear-gradient(145deg, #3E91FF 0%, #1D5ED4 100%)" };
    default:
      return {
        key: "default",
        name: appName || "Notifikasi",
        bg:
          fallbackBg && fallbackBg.startsWith("#") && fallbackBg.toLowerCase() !== "#6366f1"
            ? fallbackBg
            : "linear-gradient(145deg, #3E91FF 0%, #2468DB 100%)",
      };
  }
}

interface AppIconProps {
  appName?: string;
  appId?: string;
  iconSymbol?: string;
  size?: number;
  className?: string;
  style?: React.CSSProperties;
}

export function AppIcon({
  appName = "",
  appId = "",
  iconSymbol = "",
  size = 22,
  className = "",
  style,
}: AppIconProps) {
  const key = detectAppKey(appName, iconSymbol, appId);

  // 1. Gunakan ikon monochrome standar ANIP (BetterAndroid/android-notification-icon-project) jika tersedia
  const anipSrc = ANIP_PNG_MAP[key];
  if (anipSrc) {
    return (
      <img
        src={anipSrc}
        alt=""
        aria-hidden="true"
        draggable={false}
        width={size}
        height={size}
        className={className}
        style={{
          width: size,
          height: size,
          objectFit: "contain",
          display: "block",
          pointerEvents: "none",
          ...style,
        }}
      />
    );
  }

  // 2. Ikon SVG monochrome putih solid selaras dengan standar desain ANIP
  switch (key) {
    case "lenovo":
      // Lenovo Vantage bold geometric V + status dot (monochrome putih solid)
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M4.2 5.5h3.5l4.3 9.7 4.3-9.7h3.5l-6.1 13.4a1.85 1.85 0 0 1-3.4 0L4.2 5.5z" />
          <circle cx="12" cy="6.2" r="2.1" />
        </svg>
      );

    case "whatsapp":
      // WhatsApp ANIP monochrome: siluet gelembung + gagang telepon cutout murni (tanpa warna lain)
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path
            fillRule="evenodd"
            clipRule="evenodd"
            d="M12.04 2C6.58 2 2.13 6.45 2.13 11.91c0 1.75.46 3.45 1.32 4.95L2.05 22l5.25-1.38c1.45.79 3.08 1.21 4.74 1.21 5.46 0 9.91-4.45 9.91-9.91 0-2.65-1.03-5.14-2.9-7.01A9.85 9.85 0 0 0 12.04 2zm4.44 12.85c-.24.67-1.39 1.28-1.95 1.37-.49.07-1.12.1-1.81-.11-.42-.13-.96-.31-1.64-.61-2.89-1.25-4.78-4.16-4.92-4.35-.14-.19-1.18-1.56-1.18-2.98 0-1.42.74-2.12 1.01-2.41.26-.29.58-.36.77-.36l.55.01c.18.01.41-.07.65.49.24.58.82 2 .89 2.14.07.14.12.31.02.5-.1.19-.15.31-.29.48-.14.17-.3.38-.43.51-.14.14-.29.3-.13.59.17.29.75 1.23 1.6 2 1.1 1 2.03 1.29 2.32 1.43.29.14.46.12.62-.07.17-.19.72-.84.91-1.13.19-.29.39-.24.65-.14.26.1 1.68.79 1.97.94.29.14.48.22.55.34.07.12.07.7-.17 1.37z"
          />
        </svg>
      );

    case "telegram":
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M20.665 3.717l-17.73 6.837c-1.21.486-1.203 1.161-.222 1.462l4.552 1.42 10.532-6.645c.498-.303.953-.14.579.192l-8.533 7.701v.002l-.313 4.693c.46 0 .663-.211.921-.46l2.211-2.15 4.599 3.397c.848.467 1.457.227 1.668-.785l3.019-14.228c.309-1.239-.473-1.8-1.282-1.434z" />
        </svg>
      );

    case "discord":
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994.021-.041.001-.09-.041-.106a13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.929 1.793 8.18 1.793 12.061 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.893.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.028zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z" />
        </svg>
      );

    case "spotify":
      // Pure-white ANIP monochrome Spotify emblem
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M12 2C6.477 2 2 6.477 2 12s4.477 10 10 10 10-4.477 10-10S17.523 2 12 2zm4.586 14.424a.625.625 0 0 1-.86.208c-2.357-1.44-5.324-1.765-8.818-.966a.625.625 0 0 1-.28-1.218c3.824-.875 7.106-.508 9.75 1.116.3.183.393.575.208.86zm1.225-2.724a.782.782 0 0 1-1.076.257c-2.698-1.658-6.81-2.14-9.999-1.172a.782.782 0 0 1-.462-1.493c3.642-1.107 8.187-.57 11.28 1.332.37.227.487.706.257 1.076zm.105-2.836C14.68 8.924 9.356 8.746 6.27 9.683a.938.938 0 1 1-.55-1.794c3.541-1.074 9.42-.867 13.14 1.344a.938.938 0 0 1-.944 1.63z" />
        </svg>
      );

    case "youtube":
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M21.58 7.19a2.5 2.5 0 0 0-1.76-1.77C18.26 5 12 5 12 5s-6.26 0-7.82.42A2.5 2.5 0 0 0 2.42 7.19 26.16 26.16 0 0 0 2 12c0 1.63.14 3.2.42 4.81a2.5 2.5 0 0 0 1.76 1.77C5.74 19 12 19 12 19s6.26 0 7.82-.42a2.5 2.5 0 0 0 1.76-1.77c.28-1.61.42-3.18.42-4.81 0-1.63-.14-3.2-.42-4.81zM10 15V9l5.2 3L10 15z" />
        </svg>
      );

    case "chrome":
      // Pure-white ANIP monochrome Chrome emblem
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <circle cx="12" cy="12" r="3.4" />
          <path d="M12 2a10 10 0 0 0-8.28 4.41l3.09 5.35A5.18 5.18 0 0 1 12 6.82h8.56A10 10 0 0 0 12 2z" />
          <path d="M3.06 7.56A10 10 0 0 0 11.4 21.98l3.1-5.36A5.18 5.18 0 0 1 7.52 14.6L3.06 7.56z" />
          <path d="M21.33 8.32h-5.67a5.18 5.18 0 0 1 .84 6.28l-3.7 6.4A10 10 0 0 0 21.33 8.32z" />
        </svg>
      );

    case "gmail":
      // Pure-white ANIP monochrome Gmail M envelope
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M20 4H4c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6c0-1.1-.9-2-2-2zm-1.4 14H17v-7.4l-5 3.7-5-3.7V18H5.4V7.6L12 12.5l6.6-4.9V18z" />
        </svg>
      );

    case "instagram":
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M7.8 2h8.4C19.4 2 22 4.6 22 7.8v8.4a5.8 5.8 0 0 1-5.8 5.8H7.8C4.6 22 2 19.4 2 16.2V7.8A5.8 5.8 0 0 1 7.8 2zm-.2 2A3.6 3.6 0 0 0 4 7.6v8.8C4 18.39 5.61 20 7.6 20h8.8a3.6 3.6 0 0 0 3.6-3.6V7.6C20 5.61 18.39 4 16.4 4H7.6zm9.65 1.5a1.25 1.25 0 1 1 0 2.5 1.25 1.25 0 0 1 0-2.5zM12 7a5 5 0 1 1 0 10 5 5 0 0 1 0-10zm0 2a3 3 0 1 0 0 6 3 3 0 0 0 0-6z" />
        </svg>
      );

    case "x":
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z" />
        </svg>
      );

    case "github":
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path
            fillRule="evenodd"
            clipRule="evenodd"
            d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0 1 12 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0 0 22 12.017C22 6.484 17.522 2 12 2z"
          />
        </svg>
      );

    case "slack":
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M5.042 15.165a2.528 2.528 0 0 1-2.52 2.523A2.528 2.528 0 0 1 0 15.165a2.527 2.527 0 0 1 2.522-2.52h2.52v2.52zm1.271 0a2.527 2.527 0 0 1 2.521-2.52 2.527 2.527 0 0 1 2.521 2.52v6.313A2.528 2.528 0 0 1 8.834 24a2.528 2.528 0 0 1-2.521-2.522v-6.313zM8.834 5.042a2.528 2.528 0 0 1-2.521-2.52A2.528 2.528 0 0 1 8.834 0a2.528 2.528 0 0 1 2.521 2.522v2.52H8.834zm0 1.271a2.528 2.528 0 0 1 2.521 2.521 2.528 2.528 0 0 1-2.521 2.521H2.522A2.528 2.528 0 0 1 0 8.834a2.528 2.528 0 0 1 2.522-2.521h6.312zm10.124 2.521a2.528 2.528 0 0 1 2.522-2.521A2.528 2.528 0 0 1 24 8.834a2.528 2.528 0 0 1-2.52 2.521h-2.522V8.834zm-1.271 0a2.528 2.528 0 0 1-2.521 2.521 2.527 2.527 0 0 1-2.521-2.521V2.522A2.527 2.527 0 0 1 15.166 0a2.528 2.528 0 0 1 2.521 2.522v6.312zm-2.521 10.124a2.528 2.528 0 0 1 2.521 2.521A2.528 2.528 0 0 1 15.166 24a2.527 2.527 0 0 1-2.521-2.522v-2.52h2.521zm0-1.271a2.528 2.528 0 0 1-2.521-2.521 2.527 2.527 0 0 1 2.521-2.521h6.312A2.528 2.528 0 0 1 24 15.165a2.528 2.528 0 0 1-2.52 2.522h-6.313z" />
        </svg>
      );

    case "vscode":
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M17.5 1.5L6.5 9.4 2.2 6.1 0.8 7.5 4.8 12l-4 4.5 1.4 1.4 4.3-3.3 11 7.9 5.7-2.8V4.3l-5.7-2.8zm-1.2 6.4L11.5 12l4.8 4.1V7.9z" />
        </svg>
      );

    case "zoom":
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M3.5 6.5A2.5 2.5 0 0 0 1 9v6a2.5 2.5 0 0 0 2.5 2.5h10.2A2.3 2.3 0 0 0 16 15.2V8.8a2.3 2.3 0 0 0-2.3-2.3H3.5zm14 3.4 4.2-2.7a.9.9 0 0 1 1.3.8v8a.9.9 0 0 1-1.3.8l-4.2-2.7V9.9z" />
        </svg>
      );

    case "teams":
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M15.5 7.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zm4.5 1a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM3.5 6.5h9a1.5 1.5 0 0 1 1.5 1.5v9a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 2 17V8a1.5 1.5 0 0 1 1.5-1.5zm2 2.5v1.6h2v5.4h1.7v-5.4h2V9H5.5zm10 0h5a1.5 1.5 0 0 1 1.5 1.5v4a3.5 3.5 0 0 1-6.5 1.8V9z" />
        </svg>
      );

    case "notion":
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M4.5 3.5h15a1.5 1.5 0 0 1 1.5 1.5v14a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 19V5a1.5 1.5 0 0 1 1.5-1.5zm2.8 4.2v8.6h2.2v-5.3l4.7 5.3h2.3V7.7h-2.2v5.2L9.6 7.7H7.3z" />
        </svg>
      );

    case "store":
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M16 6V5a4 4 0 0 0-8 0v1H4.5A1.5 1.5 0 0 0 3 7.5v12A2.5 2.5 0 0 0 5.5 22h13a2.5 2.5 0 0 0 2.5-2.5v-12A1.5 1.5 0 0 0 19.5 6H16zm-6-1a2 2 0 1 1 4 0v1h-4V5zm-1.5 5.2a1.2 1.2 0 1 1 0 2.4 1.2 1.2 0 0 1 0-2.4zm7 0a1.2 1.2 0 1 1 0 2.4 1.2 1.2 0 0 1 0-2.4z" />
        </svg>
      );

    case "antigravity":
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M12 2.5 19.5 20h-3.4l-1.5-3.8H9.4L7.9 20H4.5L12 2.5zm0 5.6-1.7 4.7h3.4L12 8.1z" />
        </svg>
      );

    default:
      // Solid filled ANIP-style Android notification bell
      return (
        <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} fill="#FFFFFF">
          <path d="M12 22a2.2 2.2 0 0 0 2.18-1.9h-4.36A2.2 2.2 0 0 0 12 22zm6.4-5.9v-5.1c0-3.18-1.7-5.84-4.7-6.55V3.7a1.7 1.7 0 1 0-3.4 0v.75C7.3 5.16 5.6 7.81 5.6 11v5.1L4 17.7v.9h16v-.9l-1.6-1.6z" />
        </svg>
      );
  }
}
