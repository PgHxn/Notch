use std::collections::HashSet;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter};

#[cfg(target_os = "windows")]
pub fn bring_window_to_foreground(title_substr: &str) -> bool {
    use windows::Win32::UI::WindowsAndMessaging::{
        EnumWindows, GetWindowTextW, IsWindowVisible, SetForegroundWindow, ShowWindow, SW_RESTORE,
    };
    use windows::Win32::Foundation::{BOOL, HWND, LPARAM};

    struct Context<'a> {
        substr: &'a str,
        found_hwnd: Option<HWND>,
    }

    unsafe extern "system" fn enum_proc(hwnd: HWND, lparam: LPARAM) -> BOOL {
        let ctx = &mut *(lparam.0 as *mut Context);
        if IsWindowVisible(hwnd).as_bool() {
            let mut buf = [0u16; 256];
            let len = GetWindowTextW(hwnd, &mut buf);
            if len > 0 {
                let title = String::from_utf16_lossy(&buf[..len as usize]);
                if title.to_lowercase().contains(ctx.substr) {
                    ctx.found_hwnd = Some(hwnd);
                    return BOOL(0);
                }
            }
        }
        BOOL(1)
    }

    let mut ctx = Context {
        substr: &title_substr.to_lowercase(),
        found_hwnd: None,
    };

    unsafe {
        let _ = EnumWindows(Some(enum_proc), LPARAM(&mut ctx as *mut Context as isize));
        if let Some(hwnd) = ctx.found_hwnd {
            let _ = ShowWindow(hwnd, SW_RESTORE);
            let _ = SetForegroundWindow(hwnd);
            return true;
        }
    }
    false
}

#[cfg(target_os = "windows")]
extern "system" {
    fn LoadLibraryA(lp_lib_file_name: *const u8) -> *mut std::ffi::c_void;
    fn GetProcAddress(h_module: *mut std::ffi::c_void, lp_proc_name: *const u8) -> *mut std::ffi::c_void;
    fn FreeLibrary(h_module: *mut std::ffi::c_void) -> i32;
}

type Sqlite3OpenV2 = unsafe extern "system" fn(*const u8, *mut *mut std::ffi::c_void, i32, *const u8) -> i32;
type Sqlite3PrepareV2 = unsafe extern "system" fn(*mut std::ffi::c_void, *const u8, i32, *mut *mut std::ffi::c_void, *mut *const u8) -> i32;
type Sqlite3BindInt = unsafe extern "system" fn(*mut std::ffi::c_void, i32, i32) -> i32;
type Sqlite3Step = unsafe extern "system" fn(*mut std::ffi::c_void) -> i32;
type Sqlite3ColumnBlob = unsafe extern "system" fn(*mut std::ffi::c_void, i32) -> *const u8;
type Sqlite3ColumnBytes = unsafe extern "system" fn(*mut std::ffi::c_void, i32) -> i32;
type Sqlite3Finalize = unsafe extern "system" fn(*mut std::ffi::c_void) -> i32;
type Sqlite3Close = unsafe extern "system" fn(*mut std::ffi::c_void) -> i32;

/// Ambil payload XML notifikasi langsung dari SQLite database Action Center Windows (wpndatabase.db)
#[cfg(target_os = "windows")]
pub fn get_notification_launch_payload(notif_id: u32) -> Option<String> {
    let local_appdata = std::env::var("LOCALAPPDATA").ok()?;
    let db_path = format!("{}\\Microsoft\\Windows\\Notifications\\wpndatabase.db", local_appdata);
    let uri_path = format!("file:{}?mode=ro\0", db_path.replace('\\', "/"));

    unsafe {
        let h_mod = LoadLibraryA(b"winsqlite3.dll\0".as_ptr());
        if h_mod.is_null() {
            return None;
        }

        let p_open = GetProcAddress(h_mod, b"sqlite3_open_v2\0".as_ptr());
        let p_prep = GetProcAddress(h_mod, b"sqlite3_prepare_v2\0".as_ptr());
        let p_bind = GetProcAddress(h_mod, b"sqlite3_bind_int\0".as_ptr());
        let p_step = GetProcAddress(h_mod, b"sqlite3_step\0".as_ptr());
        let p_blob = GetProcAddress(h_mod, b"sqlite3_column_blob\0".as_ptr());
        let p_bytes = GetProcAddress(h_mod, b"sqlite3_column_bytes\0".as_ptr());
        let p_fin = GetProcAddress(h_mod, b"sqlite3_finalize\0".as_ptr());
        let p_close = GetProcAddress(h_mod, b"sqlite3_close\0".as_ptr());

        if p_open.is_null() || p_prep.is_null() || p_bind.is_null() || p_step.is_null()
            || p_blob.is_null() || p_bytes.is_null() || p_fin.is_null() || p_close.is_null()
        {
            FreeLibrary(h_mod);
            return None;
        }

        let sqlite3_open_v2: Sqlite3OpenV2 = std::mem::transmute(p_open);
        let sqlite3_prepare_v2: Sqlite3PrepareV2 = std::mem::transmute(p_prep);
        let sqlite3_bind_int: Sqlite3BindInt = std::mem::transmute(p_bind);
        let sqlite3_step: Sqlite3Step = std::mem::transmute(p_step);
        let sqlite3_column_blob: Sqlite3ColumnBlob = std::mem::transmute(p_blob);
        let sqlite3_column_bytes: Sqlite3ColumnBytes = std::mem::transmute(p_bytes);
        let sqlite3_finalize: Sqlite3Finalize = std::mem::transmute(p_fin);
        let sqlite3_close: Sqlite3Close = std::mem::transmute(p_close);

        let mut db: *mut std::ffi::c_void = std::ptr::null_mut();
        // SQLITE_OPEN_READONLY (1) | SQLITE_OPEN_URI (0x40)
        let rc = sqlite3_open_v2(uri_path.as_ptr(), &mut db, 1 | 0x40, std::ptr::null());
        if rc != 0 || db.is_null() {
            FreeLibrary(h_mod);
            return None;
        }

        let sql = b"SELECT Payload FROM Notification WHERE Id = ? LIMIT 1\0";
        let mut stmt: *mut std::ffi::c_void = std::ptr::null_mut();
        let rc = sqlite3_prepare_v2(db, sql.as_ptr(), sql.len() as i32, &mut stmt, std::ptr::null_mut());
        if rc != 0 || stmt.is_null() {
            sqlite3_close(db);
            FreeLibrary(h_mod);
            return None;
        }

        sqlite3_bind_int(stmt, 1, notif_id as i32);

        let mut payload_opt = None;
        if sqlite3_step(stmt) == 100 {
            let blob_ptr = sqlite3_column_blob(stmt, 0);
            let blob_len = sqlite3_column_bytes(stmt, 0);
            if !blob_ptr.is_null() && blob_len > 0 {
                let slice = std::slice::from_raw_parts(blob_ptr, blob_len as usize);
                if let Ok(s) = std::str::from_utf8(slice) {
                    payload_opt = Some(s.to_string());
                } else {
                    payload_opt = Some(String::from_utf8_lossy(slice).to_string());
                }
            }
        }

        sqlite3_finalize(stmt);
        sqlite3_close(db);
        FreeLibrary(h_mod);

        payload_opt
    }
}

pub fn extract_launch_attribute(payload: &str) -> Option<String> {
    let start_needle = "launch=\"";
    let start_idx = payload.find(start_needle)?;
    let after_start = &payload[start_idx + start_needle.len()..];
    let end_idx = after_start.find('"')?;
    let raw_val = &after_start[..end_idx];
    Some(
        raw_val
            .replace("&amp;", "&")
            .replace("&quot;", "\"")
            .replace("&apos;", "'")
            .replace("&lt;", "<")
            .replace("&gt;", ">"),
    )
}

#[cfg(target_os = "windows")]
pub fn launch_protocol_uri(uri: &str) -> bool {
    use windows::Win32::UI::Shell::ShellExecuteW;
    use windows::Win32::UI::WindowsAndMessaging::SW_SHOWNORMAL;
    use windows::core::PCWSTR;

    let verb: Vec<u16> = "open\0".encode_utf16().collect();
    let uri_w: Vec<u16> = format!("{}\0", uri).encode_utf16().collect();

    let res = unsafe {
        ShellExecuteW(
            None,
            PCWSTR::from_raw(verb.as_ptr()),
            PCWSTR::from_raw(uri_w.as_ptr()),
            PCWSTR::null(),
            PCWSTR::null(),
            SW_SHOWNORMAL,
        )
    };
    (res.0 as isize) > 32
}

#[cfg(target_os = "windows")]
pub fn activate_toast_notification(aumid: &str, launch_args: &str) -> bool {
    use windows::Win32::System::Com::{CoCreateInstance, CLSCTX_ALL};
    use windows::core::{GUID, PCWSTR};
    use windows::Win32::UI::Notifications::INotificationActivationCallback;

    let clsid_opt = if aumid.to_lowercase().contains("whatsapp") {
        Some(GUID::from_u128(0xbebd6a5e_1b14_4a57_a195_c772d28b6d15))
    } else {
        None
    };

    if let Some(clsid) = clsid_opt {
        let activator: Result<INotificationActivationCallback, _> = unsafe {
            CoCreateInstance(&clsid, None, CLSCTX_ALL)
        };

        if let Ok(act) = activator {
            let aumid_wide: Vec<u16> = aumid.encode_utf16().chain(std::iter::once(0)).collect();
            let args_wide: Vec<u16> = launch_args.encode_utf16().chain(std::iter::once(0)).collect();

            let act_res = unsafe {
                act.Activate(
                    PCWSTR::from_raw(aumid_wide.as_ptr()),
                    PCWSTR::from_raw(args_wide.as_ptr()),
                    &[],
                )
            };

            if act_res.is_ok() {
                std::thread::sleep(std::time::Duration::from_millis(150));
                let _ = bring_window_to_foreground("whatsapp");
                return true;
            }
        }
    }
    false
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct LaptopNotification {
    pub id: String,
    pub app_name: String,
    pub app_id: Option<String>,
    pub title: String,
    pub message: String,
    pub time: String,
    pub unread: bool,
    pub icon_bg: String,
    pub icon_symbol: String,
}

fn sanitize_text(s: &str) -> String {
    s.replace('\u{FFFD}', "-")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", "\"")
        .replace("&apos;", "'")
        .trim()
        .to_string()
}

#[cfg(target_os = "windows")]
extern "system" {
    fn RegOpenKeyExW(
        h_key: isize,
        lp_sub_key: *const u16,
        ul_options: u32,
        sam_desired: u32,
        phk_result: *mut isize,
    ) -> i32;
    fn RegQueryValueExW(
        h_key: isize,
        lp_value_name: *const u16,
        lp_reserved: *mut u32,
        lp_type: *mut u32,
        lp_data: *mut u8,
        lpcb_data: *mut u32,
    ) -> i32;
    fn RegSetValueExW(
        h_key: isize,
        lp_value_name: *const u16,
        reserved: u32,
        dw_type: u32,
        lp_data: *const u8,
        cb_data: u32,
    ) -> i32;
    fn RegCloseKey(h_key: isize) -> i32;
}

#[cfg(target_os = "windows")]
const HKEY_CURRENT_USER: isize = 0x80000001u32 as i32 as isize;
#[cfg(target_os = "windows")]
const KEY_READ: u32 = 0x20019;
#[cfg(target_os = "windows")]
const KEY_SET_VALUE: u32 = 0x0002;
#[cfg(target_os = "windows")]
const REG_DWORD: u32 = 4;

static DND_ACTIVE: AtomicBool = AtomicBool::new(false);
static SEEN_IDS: Mutex<Option<HashSet<String>>> = Mutex::new(None);
static READ_IDS: Mutex<Option<HashSet<String>>> = Mutex::new(None);
// Riwayat notifikasi yang sudah pernah dimunculkan sebagai pop-up (per ID dan per isi),
// agar notifikasi yang sama tidak muncul berulang walau daftar Windows berkedip/diposting ulang.
static ANNOUNCED: Mutex<Option<std::collections::HashMap<String, std::time::Instant>>> = Mutex::new(None);

const ANNOUNCE_CONTENT_TTL_SECS: u64 = 600;
const ANNOUNCE_ID_TTL_SECS: u64 = 6 * 3600;

/// Kembalikan true bila notifikasi ini BELUM pernah diumumkan (dan tandai sebagai sudah).
fn claim_announcement(n: &LaptopNotification) -> bool {
    let now = std::time::Instant::now();
    let mut lock = match ANNOUNCED.lock() {
        Ok(l) => l,
        Err(_) => return true,
    };
    let map = lock.get_or_insert_with(std::collections::HashMap::new);

    map.retain(|k, t| {
        let ttl = if k.starts_with("id:") { ANNOUNCE_ID_TTL_SECS } else { ANNOUNCE_CONTENT_TTL_SECS };
        now.duration_since(*t).as_secs() < ttl
    });

    let id_key = format!("id:{}", n.id);
    let content_key = format!("c:{}|{}|{}", n.app_name, n.title, n.message);

    if map.contains_key(&id_key) || map.contains_key(&content_key) {
        map.insert(id_key, now);
        return false;
    }
    map.insert(id_key, now);
    map.insert(content_key, now);
    true
}

#[cfg(target_os = "windows")]
pub fn get_windows_dnd_registry() -> bool {
    use std::ffi::OsStr;
    use std::os::windows::ffi::OsStrExt;

    // 1. Cek ToastEnabled di PushNotifications
    let sub_key1: Vec<u16> = OsStr::new(r"Software\Microsoft\Windows\CurrentVersion\PushNotifications")
        .encode_wide()
        .chain(std::iter::once(0))
        .collect();
    let val_name1: Vec<u16> = OsStr::new("ToastEnabled")
        .encode_wide()
        .chain(std::iter::once(0))
        .collect();

    unsafe {
        let mut h_key: isize = 0;
        if RegOpenKeyExW(HKEY_CURRENT_USER, sub_key1.as_ptr(), 0, KEY_READ, &mut h_key) == 0 {
            let mut val: u32 = 1;
            let mut val_type: u32 = 0;
            let mut val_size: u32 = std::mem::size_of::<u32>() as u32;

            let res = RegQueryValueExW(
                h_key,
                val_name1.as_ptr(),
                std::ptr::null_mut(),
                &mut val_type,
                &mut val as *mut u32 as *mut u8,
                &mut val_size,
            );
            RegCloseKey(h_key);

            if res == 0 && val_type == REG_DWORD && val == 0 {
                return true;
            }
        }
    }

    // 2. Cek NOC_GLOBAL_SETTING_TOASTS_ENABLED di Notifications\Settings
    let sub_key2: Vec<u16> = OsStr::new(r"Software\Microsoft\Windows\CurrentVersion\Notifications\Settings")
        .encode_wide()
        .chain(std::iter::once(0))
        .collect();
    let val_name2: Vec<u16> = OsStr::new("NOC_GLOBAL_SETTING_TOASTS_ENABLED")
        .encode_wide()
        .chain(std::iter::once(0))
        .collect();

    unsafe {
        let mut h_key: isize = 0;
        if RegOpenKeyExW(HKEY_CURRENT_USER, sub_key2.as_ptr(), 0, KEY_READ, &mut h_key) == 0 {
            let mut val: u32 = 1;
            let mut val_type: u32 = 0;
            let mut val_size: u32 = std::mem::size_of::<u32>() as u32;

            let res = RegQueryValueExW(
                h_key,
                val_name2.as_ptr(),
                std::ptr::null_mut(),
                &mut val_type,
                &mut val as *mut u32 as *mut u8,
                &mut val_size,
            );
            RegCloseKey(h_key);

            if res == 0 && val_type == REG_DWORD && val == 0 {
                return true;
            }
        }
    }

    false
}

#[cfg(not(target_os = "windows"))]
pub fn get_windows_dnd_registry() -> bool {
    false
}

#[cfg(target_os = "windows")]
pub fn set_windows_dnd_registry(dnd_active: bool) -> bool {
    use std::ffi::OsStr;
    use std::os::windows::ffi::OsStrExt;

    // 0 = toast dimatikan (DND aktif), 1 = toast dinyalakan normal
    let toast_val: u32 = if dnd_active { 0 } else { 1 };

    let sub_key1: Vec<u16> = OsStr::new(r"Software\Microsoft\Windows\CurrentVersion\PushNotifications")
        .encode_wide()
        .chain(std::iter::once(0))
        .collect();
    let val_name1: Vec<u16> = OsStr::new("ToastEnabled")
        .encode_wide()
        .chain(std::iter::once(0))
        .collect();

    let sub_key2: Vec<u16> = OsStr::new(r"Software\Microsoft\Windows\CurrentVersion\Notifications\Settings")
        .encode_wide()
        .chain(std::iter::once(0))
        .collect();
    let val_name2: Vec<u16> = OsStr::new("NOC_GLOBAL_SETTING_TOASTS_ENABLED")
        .encode_wide()
        .chain(std::iter::once(0))
        .collect();

    unsafe {
        let mut h_key1: isize = 0;
        if RegOpenKeyExW(HKEY_CURRENT_USER, sub_key1.as_ptr(), 0, KEY_SET_VALUE, &mut h_key1) == 0 {
            let _ = RegSetValueExW(
                h_key1,
                val_name1.as_ptr(),
                0,
                REG_DWORD,
                &toast_val as *const u32 as *const u8,
                4,
            );
            RegCloseKey(h_key1);
        }

        let mut h_key2: isize = 0;
        if RegOpenKeyExW(HKEY_CURRENT_USER, sub_key2.as_ptr(), 0, KEY_SET_VALUE, &mut h_key2) == 0 {
            let _ = RegSetValueExW(
                h_key2,
                val_name2.as_ptr(),
                0,
                REG_DWORD,
                &toast_val as *const u32 as *const u8,
                4,
            );
            RegCloseKey(h_key2);
        }
    }
    true
}

#[cfg(not(target_os = "windows"))]
pub fn set_windows_dnd_registry(_dnd_active: bool) -> bool {
    true
}

pub fn is_dnd_active() -> bool {
    get_windows_dnd_registry()
}

pub fn set_do_not_disturb(active: bool) -> bool {
    DND_ACTIVE.store(active, Ordering::Relaxed);
    set_windows_dnd_registry(active);

    crate::hud::trigger_hud_toggle(
        "Jangan Ganggu",
        if active { "DND Aktif: Notifikasi Disenyapkan" } else { "DND Nonaktif: Notifikasi Diizinkan" },
        "🌙",
        if active { "active" } else { "inactive" },
        "#8b5cf6",
    );
    active
}

pub fn toggle_do_not_disturb() -> bool {
    let current = is_dnd_active();
    set_do_not_disturb(!current)
}

/// Buka aplikasi Antigravity IDE
pub fn activate_antigravity_window() -> bool {
    let mut launched = false;
    if let Ok(local_app_data) = std::env::var("LOCALAPPDATA") {
        let path = format!(r"{}\Programs\Antigravity IDE\Antigravity IDE.exe", local_app_data);
        if std::path::Path::new(&path).exists() {
            let _ = std::process::Command::new(&path).spawn();
            launched = true;
        }
    }
    if !launched {
        if let Ok(program_files) = std::env::var("ProgramFiles") {
            let path = format!(r"{}\Antigravity IDE\Antigravity IDE.exe", program_files);
            if std::path::Path::new(&path).exists() {
                let _ = std::process::Command::new(&path).spawn();
                launched = true;
            }
        }
    }
    if !launched {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "Antigravity IDE"]).spawn();
    }
    true
}

/// Buka aplikasi yang bersangkutan saat kartu notifikasi diklik,
/// langsung melompat ke pesan/obrolan atau halaman tujuan spesifik (Deep-Link / Toast Activation)
pub fn launch_notification_app(
    app_name: &str,
    app_id: Option<&str>,
    notification_id: Option<&str>,
) -> bool {
    let lower = app_name.to_lowercase();
    println!(
        "launch_notification_app: app_name='{}', app_id={:?}, notif_id={:?}",
        app_name, app_id, notification_id
    );

    // 0. Khusus Antigravity IDE: jangan alihkan ke VS Code biasa
    if lower.contains("antigravity") || app_id.as_deref() == Some("antigravity") {
        return activate_antigravity_window();
    }

    // 1. Ekstraksi launch payload spesifik dari database Windows Action Center (wpndatabase.db)
    #[cfg(target_os = "windows")]
    if let Some(nid_str) = notification_id {
        if let Ok(nid) = nid_str.parse::<u32>() {
            if let Some(payload) = get_notification_launch_payload(nid) {
                if let Some(launch_args) = extract_launch_attribute(&payload) {
                    println!("Ditemukan launch_args notifikasi #{}: {}", nid, launch_args);

                    // A. Jika berupa protokol URI (seperti windowsdefender://, http://, ms-settings:, dll)
                    if launch_args.contains("://") || launch_args.starts_with("ms-") {
                        if launch_protocol_uri(&launch_args) {
                            return true;
                        }
                    }

                    // B. Jika merupakan aplikasi dengan COM Toast Activator (WhatsApp, dll)
                    let aumid_to_use = app_id.unwrap_or(if lower.contains("whatsapp") {
                        "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"
                    } else {
                        ""
                    });

                    if !aumid_to_use.is_empty() {
                        if activate_toast_notification(aumid_to_use, &launch_args) {
                            return true;
                        }
                    }
                }
            }
        }
    }

    // 2. Prioritaskan Windows AUMID (AppUserModelId) jika ada dan valid
    // Ini cara resmi dan paling andal di Windows untuk membuka aplikasi apapun (Lenovo Vantage, WhatsApp, VS Code, dll)
    if let Some(id) = app_id {
        let id = id.trim();
        if !id.is_empty() && !id.starts_with("Windows.SystemToast") {
            let target = format!("shell:AppsFolder\\{}", id);
            let res = std::process::Command::new("explorer.exe")
                .arg(&target)
                .spawn();
            if res.is_ok() {
                std::thread::sleep(std::time::Duration::from_millis(200));
                let _ = bring_window_to_foreground(app_name);
                return true;
            }
        }
    }

    // 3. Fallback jika merupakan notifikasi sistem Windows atau tidak memiliki AUMID,
    // gunakan URI protocol resmi Windows
    if lower.contains("storage") || lower.contains("disk") || lower.contains("ruang") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "ms-settings:storagesense"]).spawn();
        return true;
    } else if lower.contains("wifi") || lower.contains("wi-fi") || lower.contains("jaringan") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "ms-settings:network-wifi"]).spawn();
        return true;
    } else if lower.contains("battery") || lower.contains("baterai") || lower.contains("daya") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "ms-settings:batterysaver"]).spawn();
        return true;
    } else if lower.contains("bluetooth") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "ms-settings:bluetooth"]).spawn();
        return true;
    } else if lower.contains("settings") || lower.contains("pengaturan") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "ms-settings:"]).spawn();
        return true;
    } else if lower.contains("whatsapp") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "whatsapp:"]).spawn();
        std::thread::sleep(std::time::Duration::from_millis(200));
        let _ = bring_window_to_foreground("whatsapp");
        return true;
    } else if lower.contains("code") || lower.contains("visual studio") || lower.contains("vscode") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "vscode:"]).spawn();
        return true;
    } else if lower.contains("spotify") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "spotify:"]).spawn();
        return true;
    } else if lower.contains("discord") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "discord:"]).spawn();
        return true;
    } else if lower.contains("telegram") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "tg:"]).spawn();
        return true;
    } else if lower.contains("nvidia") || lower.contains("geforce") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "nvidiaapp://route/#nvapp/drivers"]).spawn();
        return true;
    } else if lower.contains("mail") || lower.contains("outlook") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "mailto:"]).spawn();
        return true;
    } else if lower.contains("calendar") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "outlookcal:"]).spawn();
        return true;
    } else if lower.contains("chrome") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "chrome"]).spawn();
        return true;
    } else if lower.contains("edge") {
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", "microsoft-edge:"]).spawn();
        return true;
    }

    let _ = bring_window_to_foreground(app_name);
    false
}

#[cfg(target_os = "windows")]
pub fn fetch_windows_notifications() -> Result<Vec<LaptopNotification>, String> {
    use windows::UI::Notifications::Management::{UserNotificationListener, UserNotificationListenerAccessStatus};
    use windows::UI::Notifications::NotificationKinds;

    let listener = UserNotificationListener::Current().map_err(|e| format!("Current listener error: {:?}", e))?;
    let access_op = listener.RequestAccessAsync().map_err(|e| format!("RequestAccess error: {:?}", e))?;
    let access = access_op.get().map_err(|e| format!("Get access status error: {:?}", e))?;

    if access != UserNotificationListenerAccessStatus::Allowed {
        return Err(format!("Access not allowed: {:?}", access));
    }

    let notifs_op = listener.GetNotificationsAsync(NotificationKinds::Toast).map_err(|e| format!("GetNotificationsAsync error: {:?}", e))?;
    let notifs = notifs_op.get().map_err(|e| format!("GetNotificationsAsync result error: {:?}", e))?;

    let mut result = Vec::new();

    for n in notifs {
        let id = n.Id().unwrap_or(0).to_string();

        let mut app_name = "Windows".to_string();
        let mut app_id = None;
        if let Ok(app_info) = n.AppInfo() {
            if let Ok(aumid) = app_info.AppUserModelId() {
                let s = aumid.to_string().trim().to_string();
                if !s.is_empty() {
                    app_id = Some(s);
                }
            }
            if let Ok(disp) = app_info.DisplayInfo() {
                if let Ok(name) = disp.DisplayName() {
                    let s = name.to_string().trim().to_string();
                    if !s.is_empty() {
                        app_name = s;
                    }
                }
            }
        }

        let mut title = String::new();
        let mut body_lines = Vec::new();

        if let Ok(notif) = n.Notification() {
            if let Ok(visual) = notif.Visual() {
                if let Ok(binding) = visual.GetBinding(&windows::core::HSTRING::from("ToastGeneric")) {
                    if let Ok(texts) = binding.GetTextElements() {
                        let mut idx = 0;
                        for t in texts {
                            if let Ok(text) = t.Text() {
                                let s = sanitize_text(&text.to_string());
                                if !s.is_empty() {
                                    if idx == 0 {
                                        title = s;
                                    } else {
                                        body_lines.push(s);
                                    }
                                    idx += 1;
                                }
                            }
                        }
                    }
                }
            }
        }

        if title.is_empty() && body_lines.is_empty() {
            continue;
        }

        let message = body_lines.join(" ");

        // Deteksi jika notifikasi sebenarnya berasal dari Antigravity
        if title.to_lowercase().contains("antigravity") || message.to_lowercase().contains("antigravity") {
            app_name = "Antigravity".to_string();
            app_id = Some("antigravity".to_string());
        }

        // Hitung waktu relatif dari timestamp Windows (CreationTime)
        let time_str = if let Ok(dt) = n.CreationTime() {
            let unix_epoch_diff: i64 = 116444736000000000;
            let filetime: i64 = dt.UniversalTime;
            let unix_timestamp_sec = (filetime - unix_epoch_diff) / 10000000;
            let now_sec = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_secs() as i64)
                .unwrap_or(unix_timestamp_sec);
            let diff_min = (now_sec - unix_timestamp_sec).max(0) / 60;
            if diff_min < 1 {
                "Baru saja".to_string()
            } else if diff_min < 60 {
                format!("{}m lalu", diff_min)
            } else {
                let diff_hr = diff_min / 60;
                if diff_hr < 24 {
                    format!("{}j lalu", diff_hr)
                } else {
                    format!("{}h lalu", diff_hr / 24)
                }
            }
        } else {
            "Baru saja".to_string()
        };

        let (icon_bg, icon_symbol) = pick_app_icon(&app_name);

        let is_unread = {
            let read_lock = READ_IDS.lock().unwrap();
            if let Some(ref set) = *read_lock {
                !set.contains(&id)
            } else {
                true
            }
        };

        result.push(LaptopNotification {
            id,
            app_name,
            app_id,
            title,
            message,
            time: time_str,
            unread: is_unread,
            icon_bg,
            icon_symbol,
        });
    }

    // Urutkan dari notifikasi TERBARU ke terlama (Newest first)
    result.reverse();

    Ok(result)
}

pub fn mark_notifications_read(ids: Vec<String>) {
    let mut read_lock = READ_IDS.lock().unwrap();
    if let Some(ref mut set) = *read_lock {
        for id in ids {
            set.insert(id);
        }
    } else {
        let mut set = HashSet::new();
        for id in ids {
            set.insert(id);
        }
        *read_lock = Some(set);
    }
}

#[cfg(not(target_os = "windows"))]
pub fn fetch_windows_notifications() -> Result<Vec<LaptopNotification>, String> {
    Ok(Vec::new())
}

#[cfg(target_os = "windows")]
pub fn remove_notification(id: u32) -> bool {
    use windows::UI::Notifications::Management::UserNotificationListener;
    let id_str = id.to_string();
    if let Ok(mut seen_lock) = SEEN_IDS.lock() {
        if let Some(ref mut seen) = *seen_lock {
            seen.remove(&id_str);
        }
    }
    if let Ok(mut read_lock) = READ_IDS.lock() {
        if let Some(ref mut read) = *read_lock {
            read.remove(&id_str);
        }
    }
    if let Ok(listener) = UserNotificationListener::Current() {
        let _ = listener.RemoveNotification(id);
        return true;
    }
    false
}

#[cfg(not(target_os = "windows"))]
pub fn remove_notification(_id: u32) -> bool {
    true
}

#[cfg(target_os = "windows")]
pub fn clear_all_notifications() -> bool {
    use windows::UI::Notifications::Management::UserNotificationListener;
    if let Some(ref mut set) = *READ_IDS.lock().unwrap() {
        set.clear();
    }
    if let Ok(listener) = UserNotificationListener::Current() {
        let _ = listener.ClearNotifications();
        return true;
    }
    false
}

fn pick_app_icon(name: &str) -> (String, String) {
    let lower = name.to_lowercase();
    if lower.contains("whatsapp") {
        ("#25D366".to_string(), "whatsapp".to_string())
    } else if lower.contains("telegram") {
        ("#24A1DE".to_string(), "telegram".to_string())
    } else if lower.contains("discord") {
        ("#5865F2".to_string(), "discord".to_string())
    } else if lower.contains("spotify") {
        ("#1DB954".to_string(), "spotify".to_string())
    } else if lower.contains("youtube") {
        ("#FF0000".to_string(), "youtube".to_string())
    } else if lower.contains("chrome") || lower.contains("google") {
        ("#4285F4".to_string(), "chrome".to_string())
    } else if lower.contains("edge") {
        ("#0078D7".to_string(), "edge".to_string())
    } else if lower.contains("gmail") {
        ("#EA4335".to_string(), "gmail".to_string())
    } else if lower.contains("mail") || lower.contains("outlook") || lower.contains("pesan masuk") {
        ("#0078D4".to_string(), "outlook".to_string())
    } else if lower.contains("instagram") {
        ("#E1306C".to_string(), "instagram".to_string())
    } else if lower.contains("twitter") || lower == "x" || lower.starts_with("x ") {
        ("#111827".to_string(), "x".to_string())
    } else if lower.contains("tiktok") {
        ("#010101".to_string(), "tiktok".to_string())
    } else if lower.contains("github") {
        ("#24292F".to_string(), "github".to_string())
    } else if lower.contains("steam") {
        ("#171A21".to_string(), "steam".to_string())
    } else if lower.contains("slack") {
        ("#4A154B".to_string(), "slack".to_string())
    } else if lower.contains("code") || lower.contains("visual studio") || lower.contains("vscode") {
        ("#007ACC".to_string(), "vscode".to_string())
    } else if lower.contains("zoom") {
        ("#2D8CFF".to_string(), "zoom".to_string())
    } else if lower.contains("teams") {
        ("#464EB8".to_string(), "teams".to_string())
    } else if lower.contains("security") || lower.contains("defender") || lower.contains("keamanan") {
        ("#0078D7".to_string(), "defender".to_string())
    } else if lower.contains("settings") || lower.contains("pengaturan") {
        ("#475569".to_string(), "settings".to_string())
    } else if lower.contains("calendar") || lower.contains("kalender") {
        ("#1A73E8".to_string(), "calendar".to_string())
    } else if lower.contains("storage") || lower.contains("disk") || lower.contains("ruang") {
        ("#F59E0B".to_string(), "storage".to_string())
    } else if lower.contains("battery") || lower.contains("power") || lower.contains("daya") {
        ("#10B981".to_string(), "battery".to_string())
    } else if lower.contains("antigravity") {
        ("#0381FE".to_string(), "antigravity".to_string())
    } else if lower.contains("windows") || lower.contains("system") {
        ("#0078D7".to_string(), "windows".to_string())
    } else {
        ("#4F46E5".to_string(), "bell".to_string())
    }
}

/// Background thread monitoring Windows Action Center notifications
pub fn start_notification_monitor(app: AppHandle) {
    // Sinkronisasi status DND awal dari Windows Registry
    #[cfg(target_os = "windows")]
    {
        let reg_dnd = get_windows_dnd_registry();
        DND_ACTIVE.store(reg_dnd, Ordering::Relaxed);
    }

    std::thread::spawn(move || {
        loop {
            std::thread::sleep(std::time::Duration::from_millis(1000));

            // 1. Sinkronisasi dua arah real-time dengan status DND Windows
            #[cfg(target_os = "windows")]
            {
                let current_dnd = get_windows_dnd_registry();
                let prev_dnd = DND_ACTIVE.swap(current_dnd, Ordering::Relaxed);
                if current_dnd != prev_dnd {
                    let _ = app.emit("dnd-updated", current_dnd);
                }
            }

            // 2. Monitoring notifikasi Windows secara real-time
            if let Ok(notifs) = fetch_windows_notifications() {
                let mut seen_lock = SEEN_IDS.lock().unwrap();
                let current_ids: HashSet<String> = notifs.iter().map(|n| n.id.clone()).collect();
                let mut has_changes = false;
                let mut newly_arrived = Vec::new();

                if let Some(ref mut seen) = *seen_lock {
                    // Deteksi jika ada notifikasi baru
                    for n in &notifs {
                        if !seen.contains(&n.id) {
                            newly_arrived.push(n.clone());
                        }
                    }

                    // Deteksi jika ada notifikasi yang ditutup/sudah dibaca di aplikasi asal (WhatsApp, Action Center, dll)
                    let removed_any = seen.len() != current_ids.len() || seen.iter().any(|id| !current_ids.contains(id));

                    if !newly_arrived.is_empty() || removed_any {
                        has_changes = true;
                    }

                    // Sinkronkan seen IDs agar selalu mencerminkan kondisi Windows terkini
                    *seen = current_ids;
                } else {
                    let mut initial_set = HashSet::new();
                    for n in &notifs {
                        initial_set.insert(n.id.clone());
                    }
                    *seen_lock = Some(initial_set);
                    has_changes = true;
                }

                if has_changes {
                    let _ = app.emit("notifications-updated", &notifs);

                    // Jika Do Not Disturb TIDAK aktif, munculkan animasi banner ponsel di notch hanya untuk notifikasi baru
                    // Saring: hanya yang benar-benar belum pernah diumumkan (satu pop-up per notifikasi)
                    let mut fresh: Vec<LaptopNotification> = Vec::new();
                    for n in &newly_arrived {
                        if claim_announcement(n) {
                            fresh.push(n.clone());
                        }
                    }

                    if !fresh.is_empty() && !is_dnd_active() {
                        if let Some(latest) = fresh.first() {
                            let subtitle = if !latest.title.is_empty() && !latest.message.is_empty() {
                                format!("{}: {}", latest.title, latest.message)
                            } else if !latest.title.is_empty() {
                                latest.title.clone()
                            } else {
                                latest.message.clone()
                            };

                            crate::hud::trigger_hud_notification(
                                &latest.app_name,
                                &subtitle,
                                &latest.icon_symbol,
                                &latest.icon_bg,
                            );
                        }
                    }
                }
            }
        }
    });
}
