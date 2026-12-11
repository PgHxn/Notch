import React from "react";
import {
  Sun,
  Moon,
  CloudSun,
  CloudMoon,
  Cloud,
  CloudFog,
  CloudDrizzle,
  CloudRain,
  Snowflake,
  CloudLightning,
  Wifi,
  Bluetooth,
  Camera,
  Eye,
  Mic,
  MicOff,
  Settings,
  FolderTree,
  Monitor,
  Coffee,
  Folder,
  Bell,
  CircleDot,
  SlidersHorizontal,
  Volume2,
  VolumeX,
  Volume1,
  Flame,
} from "lucide-react";

interface WeatherIconProps {
  code: number;
  isDay?: boolean;
  size?: number;
  className?: string;
  style?: React.CSSProperties;
}

export function WeatherIcon({
  code,
  isDay = true,
  size = 12,
  className = "",
  style,
}: WeatherIconProps) {
  // WMO Weather interpretation codes
  switch (code) {
    case 0:
      return isDay ? (
        <Sun size={size} className={className} style={style} />
      ) : (
        <Moon size={size} className={className} style={style} />
      );
    case 1:
      return isDay ? (
        <CloudSun size={size} className={className} style={style} />
      ) : (
        <CloudMoon size={size} className={className} style={style} />
      );
    case 2:
      return isDay ? (
        <CloudSun size={size} className={className} style={style} />
      ) : (
        <CloudMoon size={size} className={className} style={style} />
      );
    case 3:
      return <Cloud size={size} className={className} style={style} />;
    case 45:
    case 48:
      return <CloudFog size={size} className={className} style={style} />;
    case 51:
    case 53:
    case 55:
      return <CloudDrizzle size={size} className={className} style={style} />;
    case 61:
    case 63:
    case 65:
      return <CloudRain size={size} className={className} style={style} />;
    case 71:
    case 73:
    case 75:
      return <Snowflake size={size} className={className} style={style} />;
    case 80:
    case 81:
    case 82:
      return <CloudRain size={size} className={className} style={style} />;
    case 95:
    case 96:
    case 99:
      return <CloudLightning size={size} className={className} style={style} />;
    default:
      return isDay ? (
        <Sun size={size} className={className} style={style} />
      ) : (
        <Moon size={size} className={className} style={style} />
      );
  }
}

export function renderHudIcon(
  rawIcon?: string,
  kind?: string,
  isMuted?: boolean,
  size = 16
): React.ReactNode {
  if (kind === "volume") {
    return isMuted ? <VolumeX size={size} /> : <Volume2 size={size} />;
  }
  if (kind === "microphone") {
    return isMuted ? <MicOff size={size} /> : <Mic size={size} />;
  }
  if (kind === "brightness") {
    return <Sun size={size} />;
  }

  switch (rawIcon) {
    case "📶":
      return <Wifi size={size} />;
    case "🔵":
      return <Bluetooth size={size} />;
    case "📸":
      return <Camera size={size} />;
    case "👁":
      return <Eye size={size} />;
    case "🎙":
    case "🎙️":
      return isMuted ? <MicOff size={size} /> : <Mic size={size} />;
    case "🚫":
      return <MicOff size={size} />;
    case "🔇":
      return <VolumeX size={size} />;
    case "🔊":
      return <Volume2 size={size} />;
    case "🔈":
    case "🔉":
      return <Volume1 size={size} />;
    case "☀":
    case "☀️":
      return <Sun size={size} />;
    case "⚙":
      return <Settings size={size} />;
    case "🌳":
      return <FolderTree size={size} />;
    case "💻":
      return <Monitor size={size} />;
    case "☕":
      return <Coffee size={size} />;
    case "📁":
    case "📂":
      return <Folder size={size} />;
    case "🔔":
      return <Bell size={size} />;
    case "🏝":
      return <CircleDot size={size} />;
    case "🔥":
      return <Flame size={size} />;
    case "⚡":
      return <SlidersHorizontal size={size} />;
    default:
      if (rawIcon && rawIcon.length > 0 && !/[\u{1F300}-\u{1F6FF}]/u.test(rawIcon)) {
        return <span>{rawIcon}</span>;
      }
      return <SlidersHorizontal size={size} />;
  }
}
