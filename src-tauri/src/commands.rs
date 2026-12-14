use tauri::{command, AppHandle, Manager};
use serde::{Deserialize, Serialize};
use crate::window::{animate_island_window, IDLE_WIDTH, IDLE_HEIGHT};

/// Toggle click-through mode.
#[command]
pub fn set_ignore_cursor(app: AppHandle, ignore: bool) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.set_ignore_cursor_events(ignore);
    }
}

/// Resize window saat notch membuka (expanded) atau menutup (idle)
/// Mendukung ukuran dinamis (flex-fit) per modul/tab dengan animasi halus 120fps
#[command]
pub fn update_island_size(app: AppHandle, state: String, tab: Option<String>) {
    if let Some(win) = app.get_webview_window("main") {
        let is_expanded = state == "expanded";
        let (w, h) = if is_expanded {
            match tab.as_deref().unwrap_or("music") {
                "music" => (448.0, 192.0),          // Ringkas & ramping ala kartu media One UI 9
                "notif" => (464.0, 236.0),          // One UI 9 floating pill notification shade ringkas
                "notif-full" => (464.0, 284.0),     // One UI 9 shade saat grup dibuka (ringkas & proporsional)
                "control" => (464.0, 268.0),        // One UI 9 Frosted Quick Panel (pas penuh tanpa terpotong)
                "control-detail" => (464.0, 306.0), // Lembar rincian Wi-Fi atau Bluetooth ringkas
                "shelf" => (480.0, 236.0),          // Workspace File & Konversi ringkas
                "system" => (464.0, 246.0),         // Monitor resource CPU, RAM, Network, Disk ringkas tanpa terpotong
                "todo" => (464.0, 262.0),           // Daftar tugas dengan tenggat & prioritas
                #[cfg(feature = "xena")]
                "xena" => (464.0, 262.0),           // Panel Xena (build Full)
                _ => (448.0, 192.0),
            }
        } else {
            match tab.as_deref().unwrap_or("normal") {
                // Lirik: tinggi tetap 34, lebar naik bertahap dan dibatasi ketat
                "lyrics-2" => (356.0, IDLE_HEIGHT),
                "lyrics-2-notif" => (380.0, IDLE_HEIGHT),
                "lyrics-1" => (328.0, IDLE_HEIGHT),
                "lyrics-1-notif" => (352.0, IDLE_HEIGHT),
                "hud-notif" => (360.0, 44.0),
                "hud" => (338.0, 38.0),
                _ => (IDLE_WIDTH, IDLE_HEIGHT),
            }
        };

        animate_island_window(&win, w, h, is_expanded);
    }
}

#[derive(Serialize, Deserialize)]
pub struct SystemInfo {
    pub cpu_percent: f32,
    pub ram_percent: f32,
    pub battery_percent: u8,
    pub battery_charging: bool,
}

#[command]
pub async fn get_system_info() -> SystemInfo {
    let cpu = crate::system::get_cpu_usage() as f32;
    let (_, _, ram_pct) = crate::system::get_ram_usage();
    SystemInfo {
        cpu_percent: cpu,
        ram_percent: ram_pct as f32,
        battery_percent: 100,
        battery_charging: false,
    }
}

#[command]
pub async fn get_system_stats() -> crate::system::SystemStats {
    tokio::task::spawn_blocking(crate::system::get_live_system_stats)
        .await
        .unwrap_or_else(|_| crate::system::get_live_system_stats())
}

#[command]
pub fn get_cursor_direction() -> String {
    "center".to_string()
}

/// Ambil info lagu Spotify / GSMTC Windows saat ini
#[command]
pub async fn get_media_info() -> crate::media::MediaTrackInfo {
    tokio::task::spawn_blocking(crate::media::fetch_current_media)
        .await
        .unwrap_or_default()
}

/// Play/Pause media
#[command]
pub async fn media_toggle_play() -> bool {
    tokio::task::spawn_blocking(crate::media::toggle_play_pause)
        .await
        .unwrap_or(false)
}

/// Next track
#[command]
pub async fn media_next() -> bool {
    tokio::task::spawn_blocking(crate::media::next_track)
        .await
        .unwrap_or(false)
}

/// Previous track
#[command]
pub async fn media_prev() -> bool {
    tokio::task::spawn_blocking(crate::media::previous_track)
        .await
        .unwrap_or(false)
}

/// Seek lagu (detik)
#[command]
pub async fn media_seek(position: u64) -> bool {
    tokio::task::spawn_blocking(move || {
        crate::media::seek_to_position(position)
    })
    .await
    .unwrap_or(false)
}

#[derive(Serialize, Deserialize)]
pub struct AudioStatus {
    pub volume: u32,
    pub is_muted: bool,
}

/// Ambil master volume laptop saat ini (0 - 100) dan status mute (async agar tidak memblokir animasi UI)
#[command]
pub async fn get_laptop_volume() -> AudioStatus {
    tokio::task::spawn_blocking(|| {
        let (volume, is_muted) = crate::audio::get_master_volume();
        AudioStatus { volume, is_muted }
    })
    .await
    .unwrap_or(AudioStatus {
        volume: 80,
        is_muted: false,
    })
}

/// Ambil volume khusus aplikasi media (Spotify / Edge / Chrome / Web)
#[command]
pub async fn get_media_app_volume(app_name: Option<String>) -> u32 {
    tokio::task::spawn_blocking(move || crate::audio::get_app_volume(app_name.as_deref()))
        .await
        .unwrap_or(100)
}

/// Atur volume khusus aplikasi media (Spotify / Edge / Chrome / Web) tanpa mengubah master volume laptop
#[command]
pub async fn set_media_app_volume(app_name: Option<String>, volume: u32) -> bool {
    tokio::task::spawn_blocking(move || crate::audio::set_app_volume(app_name.as_deref(), volume))
        .await
        .unwrap_or(false)
}

/// Atur master volume laptop (0 - 100)
#[command]
pub async fn set_laptop_volume(level: u32) -> bool {
    tokio::task::spawn_blocking(move || {
        let res = crate::audio::set_master_volume(level);
        crate::hud::trigger_hud("volume", level, false);
        res
    })
    .await
    .unwrap_or(false)
}

/// Toggle mute master audio laptop
#[command]
pub async fn toggle_laptop_mute() -> bool {
    tokio::task::spawn_blocking(|| {
        let res = crate::audio::toggle_master_mute();
        let (vol, is_muted) = crate::audio::get_master_volume();
        crate::hud::trigger_hud("volume", vol, is_muted);
        res
    })
    .await
    .unwrap_or(false)
}

/// Ambil tingkat kecerahan layar laptop saat ini (0 - 100) secara non-blocking
#[command]
pub async fn get_laptop_brightness() -> u32 {
    tokio::task::spawn_blocking(crate::brightness::get_brightness_fast)
        .await
        .unwrap_or_else(|_| crate::brightness::get_cached_brightness())
}

/// Atur tingkat kecerahan layar laptop (0 - 100)
#[command]
pub async fn set_laptop_brightness(level: u32) -> bool {
    tokio::task::spawn_blocking(move || {
        let res = crate::brightness::set_brightness(level);
        crate::hud::trigger_hud("brightness", level, false);
        res
    })
    .await
    .unwrap_or(false)
}

/// Buka panel pengaturan Windows native (Wi-Fi, Bluetooth, Snipping Tool, dll)
#[command]
pub fn open_windows_settings(target: String) -> bool {
    let uri = match target.as_str() {
        "wifi" => {
            crate::hud::trigger_hud_toggle("Wi-Fi", "Membuka Pengaturan Wi-Fi...", "📶", "info", "#0381fe");
            "ms-settings:network-wifi"
        }
        "bluetooth" => {
            crate::hud::trigger_hud_toggle("Bluetooth", "Membuka Pengaturan Bluetooth...", "🔵", "info", "#2b7fff");
            "ms-settings:bluetooth"
        }
        "screenshot" | "snipping" => {
            crate::hud::trigger_hud_toggle("Screenshot", "Cuplikan Layar Siap Digunakan", "📸", "active", "#a855f7");
            "ms-screenclip:"
        }
        "nightlight" => {
            crate::hud::trigger_hud_toggle("Pelindung Mata", "Membuka Pengaturan Lampu Malam...", "👁", "info", "#f59e0b");
            "ms-settings:nightlight"
        }
        "mic" => {
            crate::hud::trigger_hud_toggle("Mikrofon", "Pengaturan Privasi Mikrofon", "🎙", "info", "#10b981");
            "ms-settings:privacy-microphone"
        }
        "settings" => {
            crate::hud::trigger_hud_toggle("Pengaturan", "Membuka Windows Settings...", "⚙", "info", "#8b5cf6");
            "ms-settings:"
        }
        _ => "ms-settings:",
    };

    std::process::Command::new("cmd")
        .args(["/C", "start", uri])
        .spawn()
        .is_ok()
}

/// Cek apakah utilitas WizTree terpasang di sistem
#[command]
pub async fn is_wiztree_installed() -> bool {
    tokio::task::spawn_blocking(|| {
        let candidate_paths = [
            r"C:\Program Files\WizTree\WizTree64.exe",
            r"C:\Program Files\WizTree\WizTree.exe",
            r"C:\Program Files (x86)\WizTree\WizTree64.exe",
            r"C:\Program Files (x86)\WizTree\WizTree.exe",
            r"D:\Program Files\WizTree\WizTree64.exe",
            r"D:\Program Files\WizTree\WizTree.exe",
        ];

        candidate_paths.iter().any(|p| std::path::Path::new(p).exists())
    })
    .await
    .unwrap_or(false)
}

/// Buka WizTree untuk drive tertentu jika terpasang, atau buka langsung drive tsb di File Explorer Windows
#[command]
pub async fn open_wiztree(drive: Option<String>) -> bool {
    tokio::task::spawn_blocking(move || {
        let drive_req = drive.unwrap_or_else(|| "this-pc".to_string());

        let candidate_paths = [
            r"C:\Program Files\WizTree\WizTree64.exe",
            r"C:\Program Files\WizTree\WizTree.exe",
            r"C:\Program Files (x86)\WizTree\WizTree64.exe",
            r"C:\Program Files (x86)\WizTree\WizTree.exe",
            r"D:\Program Files\WizTree\WizTree64.exe",
            r"D:\Program Files\WizTree\WizTree.exe",
        ];

        let found_path = candidate_paths.iter().find(|p| std::path::Path::new(p).exists());

        let clean_drive = if drive_req == "this-pc" || drive_req.trim().is_empty() {
            None
        } else if drive_req.ends_with('\\') {
            Some(drive_req)
        } else if drive_req.ends_with(':') {
            Some(format!("{}\\", drive_req))
        } else {
            Some(format!("{}:\\", drive_req))
        };

        if let (Some(wiz_path), Some(target_drive)) = (found_path, clean_drive.as_deref()) {
            let drive_label = if target_drive.len() >= 2 { &target_drive[..2] } else { target_drive };

            crate::hud::trigger_hud_toggle(
                "WizTree",
                &format!("Membuka analisa drive {}...", drive_label),
                "🌳",
                "info",
                "#3e91ff",
            );

            std::process::Command::new(wiz_path)
                .arg(target_drive)
                .spawn()
                .is_ok()
        } else if let Some(target_drive) = clean_drive.as_deref() {
            let drive_label = if target_drive.len() >= 2 { &target_drive[..2] } else { target_drive };

            crate::hud::trigger_hud_toggle(
                "Penyimpanan",
                &format!("Membuka Drive {} di File Explorer...", drive_label),
                "💻",
                "info",
                "#3e91ff",
            );

            std::process::Command::new("explorer")
                .arg(target_drive)
                .spawn()
                .is_ok()
        } else {
            crate::hud::trigger_hud_toggle(
                "Penyimpanan",
                "Membuka This PC di File Explorer...",
                "💻",
                "info",
                "#3e91ff",
            );

            std::process::Command::new("explorer")
                .arg("shell:MyComputerFolder")
                .spawn()
                .is_ok()
        }
    })
    .await
    .unwrap_or(false)
}

/// Atur laptop agar tidak sleep/layar mati (Keep Awake)
#[command]
pub fn set_keep_awake(enabled: bool) -> bool {
    #[cfg(target_os = "windows")]
    unsafe {
        #[link(name = "kernel32")]
        extern "system" {
            fn SetThreadExecutionState(esFlags: u32) -> u32;
        }

        const ES_CONTINUOUS: u32 = 0x80000000;
        const ES_SYSTEM_REQUIRED: u32 = 0x00000001;
        const ES_DISPLAY_REQUIRED: u32 = 0x00000002;

        if enabled {
            SetThreadExecutionState(ES_CONTINUOUS | ES_DISPLAY_REQUIRED | ES_SYSTEM_REQUIRED);
        } else {
            SetThreadExecutionState(ES_CONTINUOUS);
        }
    }

    crate::hud::trigger_hud_toggle(
        "Keep Awake",
        if enabled { "Layar Terjaga (Anti-Sleep)" } else { "Standby Normal" },
        "☕",
        if enabled { "active" } else { "inactive" },
        "#ff8c00",
    );

    true
}

/// Ambil status mute mikrofon laptop
#[command]
pub async fn get_microphone_mute() -> bool {
    tokio::task::spawn_blocking(crate::audio::get_microphone_mute)
        .await
        .unwrap_or(false)
}

/// Ambil volume mikrofon laptop saat ini (0 - 100) dan status mute (async agar tidak memblokir animasi UI)
#[command]
pub async fn get_microphone_volume() -> AudioStatus {
    tokio::task::spawn_blocking(|| {
        let (volume, is_muted) = crate::audio::get_microphone_volume();
        AudioStatus { volume, is_muted }
    })
    .await
    .unwrap_or(AudioStatus {
        volume: 80,
        is_muted: false,
    })
}

/// Atur volume mikrofon laptop (0 - 100)
#[command]
pub async fn set_microphone_volume(volume: u32) -> bool {
    tokio::task::spawn_blocking(move || {
        let ok = crate::audio::set_microphone_volume(volume);
        let is_muted = crate::audio::get_microphone_mute();
        crate::hud::trigger_hud("microphone", volume, is_muted);
        ok
    })
    .await
    .unwrap_or(false)
}

/// Toggle mute mikrofon laptop secara native
#[command]
pub async fn toggle_microphone_mute() -> bool {
    tokio::task::spawn_blocking(|| {
        let muted = crate::audio::toggle_microphone_mute();
        let (vol, _) = crate::audio::get_microphone_volume();
        crate::hud::trigger_hud("microphone", vol, muted);
        muted
    })
    .await
    .unwrap_or(false)
}

/// Ambil status Pelindung Mata (Filter Cahaya Biru / Layar Kuning)
#[command]
pub fn get_night_light() -> bool {
    crate::nightlight::get_night_light_state()
}

/// Toggle Pelindung Mata (Eye Comfort Shield)
#[command]
pub async fn toggle_night_light() -> bool {
    tokio::task::spawn_blocking(|| {
        let active = crate::nightlight::toggle_night_light();
        crate::hud::trigger_hud_toggle(
            "Pelindung Mata",
            if active { "Filter Cahaya Biru Aktif (Hangat)" } else { "Warna Layar Standar" },
            "👁",
            if active { "active" } else { "inactive" },
            "#f59e0b",
        );
        active
    })
    .await
    .unwrap_or(false)
}

/// Cek status autostart Windows
#[command]
pub fn get_autostart() -> bool {
    #[cfg(target_os = "windows")]
    {
        use std::process::Command;
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x08000000;

        let output = Command::new("powershell")
            .args([
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "(Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run' -ErrorAction SilentlyContinue).'Windows Island'",
            ])
            .creation_flags(CREATE_NO_WINDOW)
            .output();

        if let Ok(out) = output {
            let text = String::from_utf8_lossy(&out.stdout).trim().to_string();
            return !text.is_empty();
        }
    }
    false
}

/// Atur autostart Windows (selalu menargetkan file release yang telah dikompilasi mandiri)
#[command]
pub fn set_autostart(enabled: bool) -> bool {
    #[cfg(target_os = "windows")]
    {
        use std::process::Command;
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x08000000;

        let exe_path = std::env::current_exe()
            .map(|p| p.to_string_lossy().to_string())
            .unwrap_or_else(|_| "D:\\Widget\\src-tauri\\target\\release\\windows-island.exe".to_string())
            // Path ditaruh di dalam string PowerShell berkutip tunggal: nama folder seperti O'Brien harus digandakan.
            .replace('\'', "''");

        let cmd = if enabled {
            format!(
                "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run' -Name 'Windows Island' -Value '\"{}\"'; Write-Output 'OK'",
                exe_path
            )
        } else {
            "Remove-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run' -Name 'Windows Island' -ErrorAction SilentlyContinue; Write-Output 'OK'".to_string()
        };

        let _ = Command::new("powershell")
            .args(["-NoProfile", "-NonInteractive", "-Command", &cmd])
            .creation_flags(CREATE_NO_WINDOW)
            .output();
    }
    true
}

// ── Native Wi-Fi Commands ──────────────────────────────────
#[command]
pub async fn get_wifi_info() -> crate::connectivity::WifiInfo {
    tokio::task::spawn_blocking(crate::connectivity::get_wifi_info)
        .await
        .unwrap_or(crate::connectivity::WifiInfo {
            enabled: false,
            connected: false,
            ssid: String::new(),
            signal: 0,
        })
}

#[command]
pub async fn get_wifi_networks(scan: Option<bool>) -> Vec<crate::connectivity::WifiNetworkItem> {
    let do_scan = scan.unwrap_or(true);
    tokio::task::spawn_blocking(move || crate::connectivity::get_wifi_networks(do_scan))
        .await
        .unwrap_or_default()
}

#[command]
pub async fn set_wifi_enabled(enabled: bool) -> bool {
    let res = tokio::task::spawn_blocking(move || crate::connectivity::set_wifi_enabled(enabled))
        .await
        .unwrap_or(false);

    crate::hud::trigger_hud_toggle(
        "Wi-Fi",
        if enabled { "Menghidupkan Wi-Fi..." } else { "Wi-Fi Dinonaktifkan" },
        "📶",
        if enabled { "active" } else { "inactive" },
        "#0381fe",
    );
    res
}

#[command]
pub async fn connect_wifi(ssid: String) -> bool {
    let s = ssid.clone();
    let res = tokio::task::spawn_blocking(move || crate::connectivity::connect_wifi(&s))
        .await
        .unwrap_or(false);

    crate::hud::trigger_hud_toggle(
        "Wi-Fi",
        &format!("Menghubungkan ke {}", ssid),
        "📶",
        "active",
        "#0381fe",
    );
    res
}

#[command]
pub async fn disconnect_wifi() -> bool {
    let res = tokio::task::spawn_blocking(crate::connectivity::disconnect_wifi)
        .await
        .unwrap_or(false);

    crate::hud::trigger_hud_toggle(
        "Wi-Fi",
        "Koneksi Wi-Fi Diputus",
        "📶",
        "inactive",
        "#ef4444",
    );
    res
}

// ── Native Bluetooth Commands ──────────────────────────────
#[command]
pub async fn get_bluetooth_info(scan: Option<bool>) -> crate::connectivity::BluetoothInfo {
    let do_scan = scan.unwrap_or(false);
    tokio::task::spawn_blocking(move || crate::connectivity::get_bluetooth_info(do_scan))
        .await
        .unwrap_or(crate::connectivity::BluetoothInfo {
            enabled: true,
            connected_device: None,
            devices: Vec::new(),
        })
}

#[command]
pub async fn set_bluetooth_enabled(enabled: bool) -> bool {
    let res = tokio::task::spawn_blocking(move || crate::connectivity::set_bluetooth_enabled(enabled))
        .await
        .unwrap_or(false);

    crate::hud::trigger_hud_toggle(
        "Bluetooth",
        if enabled { "Bluetooth Dihidupkan" } else { "Bluetooth Dinonaktifkan" },
        "🔵",
        if enabled { "active" } else { "inactive" },
        "#2b7fff",
    );
    res
}

#[command]
pub async fn connect_bluetooth_device(id: String, name: String) -> bool {
    let dev_id = id.clone();
    let res = tokio::task::spawn_blocking(move || crate::connectivity::connect_bluetooth(&dev_id))
        .await
        .unwrap_or(false);

    crate::hud::trigger_hud_toggle(
        "Bluetooth",
        &format!("Menghubungkan {}", name),
        "🔵",
        "active",
        "#2b7fff",
    );
    res
}

// ── Notch Visibility Commands (Alt + N Cinema Mode) ────────
#[command]
pub fn get_notch_hidden() -> bool {
    crate::hud::is_notch_hidden()
}

#[command]
pub fn toggle_notch_hidden() -> bool {
    crate::hud::toggle_notch_visibility()
}

// ── Laptop Notifications (Windows Action Center) ────────────
#[command]
pub async fn get_laptop_notifications() -> Vec<crate::notifications::LaptopNotification> {
    tokio::task::spawn_blocking(crate::notifications::fetch_windows_notifications)
        .await
        .unwrap_or(Ok(Vec::new()))
        .unwrap_or_else(|e| {
            println!("fetch_windows_notifications info: {}", e);
            Vec::new()
        })
}

#[command]
pub async fn remove_laptop_notification(id: String) -> bool {
    tokio::task::spawn_blocking(move || {
        if let Ok(num) = id.parse::<u32>() {
            crate::notifications::remove_notification(num)
        } else {
            false
        }
    })
    .await
    .unwrap_or(false)
}

#[command]
pub async fn clear_all_laptop_notifications() -> bool {
    tokio::task::spawn_blocking(crate::notifications::clear_all_notifications)
        .await
        .unwrap_or(false)
}

#[command]
pub fn mark_laptop_notifications_read(ids: Vec<String>) {
    crate::notifications::mark_notifications_read(ids);
}

// ── Do Not Disturb (Jangan Ganggu) Commands ─────────────────
#[command]
pub fn get_do_not_disturb() -> bool {
    crate::notifications::is_dnd_active()
}

#[command]
pub fn set_do_not_disturb(active: bool) -> bool {
    crate::notifications::set_do_not_disturb(active)
}

#[command]
pub fn toggle_do_not_disturb() -> bool {
    crate::notifications::toggle_do_not_disturb()
}

#[command]
pub fn open_notification_app(
    app_name: String,
    app_id: Option<String>,
    notification_id: Option<String>,
) -> bool {
    crate::notifications::launch_notification_app(
        &app_name,
        app_id.as_deref(),
        notification_id.as_deref(),
    )
}

#[command]
pub fn send_test_notification() {
    crate::hud::trigger_hud_notification(
        "WhatsApp",
        "Tim Frontend: Notifikasi masuk One UI di notch sudah aktif! 🚀",
        "whatsapp",
        "#25D366",
    );
}

// ── File Operations (Compress & Convert ke D:\Notch) ────────
#[command]
pub fn get_file_info(path: String) -> Result<crate::file_ops::FileInfo, String> {
    crate::file_ops::get_file_info(&path)
}

#[command]
pub async fn compress_image(path: String, quality: Option<u8>) -> Result<crate::file_ops::ProcessResult, String> {
    let q = quality.unwrap_or(75);
    tokio::task::spawn_blocking(move || crate::file_ops::compress_image(&path, q))
        .await
        .map_err(|e| format!("Task gagal: {}", e))?
}

#[command]
pub async fn convert_image(path: String, target_format: String) -> Result<crate::file_ops::ProcessResult, String> {
    tokio::task::spawn_blocking(move || crate::file_ops::convert_image(&path, &target_format))
        .await
        .map_err(|e| format!("Task gagal: {}", e))?
}

#[command]
pub async fn convert_document(path: String, target_format: String) -> Result<crate::file_ops::ProcessResult, String> {
    tokio::task::spawn_blocking(move || crate::file_ops::convert_document(&path, &target_format))
        .await
        .map_err(|e| format!("Task gagal: {}", e))?
}

#[command]
pub fn open_notch_folder(folder: Option<String>) {
    let dest_dir = match folder.as_deref() {
        Some("compres") => crate::file_ops::get_notch_dir("compres"),
        Some("convert") => crate::file_ops::get_notch_dir("convert"),
        _ => crate::file_ops::get_notch_base_dir(),
    };
    if !dest_dir.exists() {
        let _ = std::fs::create_dir_all(&dest_dir);
    }
    crate::file_ops::open_folder_in_explorer(&dest_dir.to_string_lossy());
}

#[command]
pub fn get_notch_root_path() -> String {
    crate::file_ops::get_notch_base_dir().to_string_lossy().to_string()
}

#[command]
pub fn show_item_in_folder(path: String) {
    crate::file_ops::open_file_item(&path);
}

#[command]
pub async fn pick_file() -> Option<String> {
    tokio::task::spawn_blocking(crate::file_ops::pick_file_dialog)
        .await
        .unwrap_or(None)
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct DeviceLocation {
    pub lat: f64,
    pub lon: f64,
    pub accuracy: f64,
}

/// Baca koordinat presisi laptop dari Windows Location Service (Wi-Fi / GPS) secara non-blocking
#[command]
pub async fn get_device_location() -> Option<DeviceLocation> {
    tokio::task::spawn_blocking(|| {
        #[cfg(target_os = "windows")]
        {
            let (tx, rx) = std::sync::mpsc::channel::<Option<DeviceLocation>>();
            std::thread::spawn(move || {
                use windows::Devices::Geolocation::Geolocator;
                use windows::Win32::System::Com::{CoInitializeEx, CoUninitialize, COINIT_MULTITHREADED};

                let com_ok = unsafe { CoInitializeEx(None, COINIT_MULTITHREADED).is_ok() };
                let result = (|| -> Option<DeviceLocation> {
                    let geolocator = Geolocator::new().ok()?;
                    let op = geolocator.GetGeopositionAsync().ok()?;
                    let pos = op.get().ok()?;
                    let coord = pos.Coordinate().ok()?;
                    let point = coord.Point().ok()?;
                    let basic = point.Position().ok()?;
                    let lat = basic.Latitude;
                    let lon = basic.Longitude;
                    let accuracy = coord.Accuracy().unwrap_or(500.0);

                    if lat.is_finite() && lon.is_finite() && !(lat == 0.0 && lon == 0.0) {
                        Some(DeviceLocation { lat, lon, accuracy })
                    } else {
                        None
                    }
                })();

                if com_ok {
                    unsafe { CoUninitialize() };
                }
                let _ = tx.send(result);
            });

            rx.recv_timeout(std::time::Duration::from_millis(3500))
                .ok()
                .flatten()
        }
        #[cfg(not(target_os = "windows"))]
        {
            None
        }
    })
    .await
    .ok()
    .flatten()
}

/// Buka URL web (http/https) secara native di browser bawaan Windows
#[command]
pub async fn open_external_url(url: String) -> bool {
    let trimmed = url.trim().to_string();
    if !(trimmed.starts_with("https://") || trimmed.starts_with("http://")) {
        return false;
    }

    tokio::task::spawn_blocking(move || {
        #[cfg(target_os = "windows")]
        {
            use std::os::windows::ffi::OsStrExt;
            use windows::core::PCWSTR;
            use windows::Win32::UI::Shell::ShellExecuteW;
            use windows::Win32::UI::WindowsAndMessaging::SW_SHOWNORMAL;

            let op: Vec<u16> = std::ffi::OsStr::new("open")
                .encode_wide()
                .chain(std::iter::once(0))
                .collect();
            let target: Vec<u16> = std::ffi::OsStr::new(&trimmed)
                .encode_wide()
                .chain(std::iter::once(0))
                .collect();

            unsafe {
                let res = ShellExecuteW(
                    None,
                    PCWSTR(op.as_ptr()),
                    PCWSTR(target.as_ptr()),
                    PCWSTR::null(),
                    PCWSTR::null(),
                    SW_SHOWNORMAL,
                );
                (res.0 as isize) > 32
            }
        }
        #[cfg(not(target_os = "windows"))]
        {
            false
        }
    })
    .await
    .unwrap_or(false)
}
