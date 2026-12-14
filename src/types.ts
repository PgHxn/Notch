// Shared TypeScript types antar main process dan renderer

export type IslandState = "idle" | "expanded";

export type WidgetTab = "music" | "notif" | "control" | "system" | "todo" | "shelf";

export type TodoPriority = "low" | "medium" | "high";

export interface TodoItem {
  id: string;
  text: string;
  done: boolean;
  priority: TodoPriority;
  /** Tenggat dalam epoch ms (null = tanpa tenggat) */
  due: number | null;
  /** true jika pengguna menentukan jam; false = hanya tanggal (pengingat 08.00) */
  hasTime?: boolean;
  createdAt: number;
  /** Sudah diingatkan (pop-up) untuk tenggat ini */
  reminded?: boolean;
}

export interface MediaInfo {
  title: string;
  artist: string;
  album: string;
  albumArtUrl?: string;
  isPlaying: boolean;
  position: number;    // detik
  duration: number;    // detik
  appName: string;
  hasSession?: boolean;
}

export interface SystemInfo {
  cpuPercent: number;
  ramPercent: number;
  batteryPercent: number;
  batteryCharging: boolean;
  networkUp: number;   // KB/s
  networkDown: number; // KB/s
}

export interface WeatherInfo {
  temp: number;
  condition: string;
  icon: string;
  city: string;
  feelsLike: number;
}

export interface WifiInfo {
  enabled: boolean;
  connected: boolean;
  ssid: string;
  signal: number;
}

export interface WifiNetworkItem {
  ssid: string;
  signal: number;
  auth: string;
  isConnected: boolean;
  isSaved: boolean;
  isAvailable: boolean;
}

export interface BluetoothDeviceItem {
  name: string;
  id: string;
  connected: boolean;
  available: boolean;
  paired: boolean;
}

export interface BluetoothInfo {
  enabled: boolean;
  connectedDevice?: string | null;
  devices: BluetoothDeviceItem[];
}

// Tauri IPC command names
export const COMMANDS = {
  GET_MEDIA_INFO: "get_media_info",
  MEDIA_TOGGLE_PLAY: "media_toggle_play",
  MEDIA_NEXT: "media_next",
  MEDIA_PREV: "media_prev",
  MEDIA_SEEK: "media_seek",
  GET_MEDIA_APP_VOLUME: "get_media_app_volume",
  SET_MEDIA_APP_VOLUME: "set_media_app_volume",
  GET_LAPTOP_VOLUME: "get_laptop_volume",
  SET_LAPTOP_VOLUME: "set_laptop_volume",
  TOGGLE_LAPTOP_MUTE: "toggle_laptop_mute",
  GET_LAPTOP_BRIGHTNESS: "get_laptop_brightness",
  SET_LAPTOP_BRIGHTNESS: "set_laptop_brightness",
  OPEN_WINDOWS_SETTINGS: "open_windows_settings",
  SET_KEEP_AWAKE: "set_keep_awake",
  SET_IGNORE_CURSOR: "set_ignore_cursor",
  UPDATE_ISLAND_SIZE: "update_island_size",
  GET_SYSTEM_INFO: "get_system_info",
  GET_CURSOR_DIRECTION: "get_cursor_direction",
  GET_AUTOSTART: "get_autostart",
  SET_AUTOSTART: "set_autostart",
  GET_WIFI_INFO: "get_wifi_info",
  GET_WIFI_NETWORKS: "get_wifi_networks",
  SET_WIFI_ENABLED: "set_wifi_enabled",
  CONNECT_WIFI: "connect_wifi",
  DISCONNECT_WIFI: "disconnect_wifi",
  GET_BLUETOOTH_INFO: "get_bluetooth_info",
  SET_BLUETOOTH_ENABLED: "set_bluetooth_enabled",
  CONNECT_BLUETOOTH_DEVICE: "connect_bluetooth_device",
  GET_MICROPHONE_MUTE: "get_microphone_mute",
  GET_MICROPHONE_VOLUME: "get_microphone_volume",
  SET_MICROPHONE_VOLUME: "set_microphone_volume",
  TOGGLE_MICROPHONE_MUTE: "toggle_microphone_mute",
  GET_NIGHT_LIGHT: "get_night_light",
  TOGGLE_NIGHT_LIGHT: "toggle_night_light",
  GET_NOTCH_HIDDEN: "get_notch_hidden",
  TOGGLE_NOTCH_HIDDEN: "toggle_notch_hidden",
  GET_SYSTEM_STATS: "get_system_stats",
  GET_LAPTOP_NOTIFICATIONS: "get_laptop_notifications",
  REMOVE_LAPTOP_NOTIFICATION: "remove_laptop_notification",
  CLEAR_ALL_LAPTOP_NOTIFICATIONS: "clear_all_laptop_notifications",
  MARK_LAPTOP_NOTIFICATIONS_READ: "mark_laptop_notifications_read",
  GET_DO_NOT_DISTURB: "get_do_not_disturb",
  SET_DO_NOT_DISTURB: "set_do_not_disturb",
  TOGGLE_DO_NOT_DISTURB: "toggle_do_not_disturb",
  OPEN_NOTIFICATION_APP: "open_notification_app",
  SEND_TEST_NOTIFICATION: "send_test_notification",
  IS_WIZTREE_INSTALLED: "is_wiztree_installed",
  OPEN_WIZTREE: "open_wiztree",
  GET_FILE_INFO: "get_file_info",
  COMPRESS_IMAGE: "compress_image",
  CONVERT_IMAGE: "convert_image",
  CONVERT_DOCUMENT: "convert_document",
  OPEN_NOTCH_FOLDER: "open_notch_folder",
  GET_NOTCH_ROOT_PATH: "get_notch_root_path",
  SHOW_ITEM_IN_FOLDER: "show_item_in_folder",
  PICK_FILE: "pick_file",
  OPEN_EXTERNAL_URL: "open_external_url",
  GET_DEVICE_LOCATION: "get_device_location",
} as const;

export type FileCategory = "image" | "word" | "excel" | "powerpoint" | "pdf" | "text" | "other";

export interface ProcessedFileInfo {
  path: string;
  name: string;
  size_bytes: number;
  size_formatted: string;
  extension: string;
  is_image: boolean;
  file_category: FileCategory;
  available_targets: string[];
}

export interface FileProcessResult {
  success: boolean;
  input_path: string;
  output_path: string;
  output_name: string;
  original_size_bytes: number;
  new_size_bytes: number;
  original_size_formatted: string;
  new_size_formatted: string;
  saved_percent: number;
  message: string;
}

export interface LaptopNotification {
  id: string;
  appName: string;
  appId?: string;
  title: string;
  message: string;
  time: string;
  unread: boolean;
  iconBg: string;
  iconSymbol: string;
}

export interface DiskStats {
  letter: string;
  label: string;
  usedGb: number;
  freeGb: number;
  totalGb: number;
  percent: number;
  exists: boolean;
}

export interface SystemStats {
  cpuPercent: number;
  cpuName: string;
  threads: number;
  /** null = laptop tidak menyediakan sensor suhu yang bisa dipercaya. */
  tempC: number | null;
  ramUsedGb: number;
  ramTotalGb: number;
  ramPercent: number;
  downloadKb: number;
  uploadKb: number;
  diskC: DiskStats;
  diskD: DiskStats;
}

// Tauri event names (Rust → JS)
export const EVENTS = {
  MEDIA_CHANGED: "media-changed",
  NOTIFICATION_IN: "notification-in",
  NOTIFICATIONS_UPDATED: "notifications-updated",
  DND_UPDATED: "dnd-updated",
  SYSTEM_UPDATE: "system-update",
  NOTCH_VISIBILITY_CHANGED: "notch-visibility-changed",
  NOTCH_DODGE_CHANGED: "notch-dodge-changed",
  NOTCH_APP_BEHIND_CHANGED: "notch-app-behind-changed",
  NOTCH_EDGE_EXPAND: "notch-edge-expand",
} as const;

