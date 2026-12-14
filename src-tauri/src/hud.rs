use std::io::{BufRead, BufReader};
use std::os::windows::process::CommandExt;
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::mpsc::{self, Sender};
use std::sync::{Mutex, OnceLock};
use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, Manager};
use windows::core::w;
use windows::Win32::Foundation::{HWND, LPARAM, LRESULT, RECT, WPARAM};
use windows::Win32::UI::Accessibility::{SetWinEventHook, HWINEVENTHOOK};
use windows::Win32::UI::WindowsAndMessaging::{
    CallNextHookEx, DispatchMessageW, FindWindowExW, GetClassNameW, GetMessageW, GetWindowLongW,
    GetWindowRect, GetWindowTextLengthW, IsWindowVisible, SetWindowPos, SetWindowsHookExW,
    ShowWindowAsync, EVENT_OBJECT_CREATE, EVENT_OBJECT_LOCATIONCHANGE, EVENT_OBJECT_SHOW,
    GWL_EXSTYLE, HHOOK, KBDLLHOOKSTRUCT, MSG, OBJID_WINDOW, SWP_HIDEWINDOW, SWP_NOACTIVATE,
    SWP_NOMOVE, SWP_NOSIZE, SWP_NOZORDER, SW_HIDE, WH_KEYBOARD_LL, WINEVENT_OUTOFCONTEXT,
    WINEVENT_SKIPOWNPROCESS, WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP, WS_EX_NOACTIVATE,
    WS_EX_TOOLWINDOW, WS_EX_TOPMOST,
};

const VK_VOLUME_MUTE: u32 = 0xAD;
const VK_VOLUME_DOWN: u32 = 0xAE;
const VK_VOLUME_UP: u32 = 0xAF;
const VK_BRIGHTNESS_DOWN: u32 = 0xD8;
const VK_BRIGHTNESS_UP: u32 = 0xD9;
const VK_F20: u32 = 0x83; // Tombol Mute Mikrofon fisik keyboard laptop
const VK_N: u32 = 0x4E;

const CREATE_NO_WINDOW: u32 = 0x08000000;

#[derive(Serialize, Deserialize, Debug, Clone)]
pub struct HudPayload {
    pub kind: String, // "volume" | "brightness" | "microphone" | "toggle"
    pub value: u32,   // 0 - 100
    pub is_muted: bool,
    pub title: Option<String>,
    pub subtitle: Option<String>,
    pub icon: Option<String>,
    pub status: Option<String>,
    pub accent: Option<String>,
}

#[derive(Debug, Clone, Copy)]
enum HookAction {
    VolumeUp,
    VolumeDown,
    VolumeMute,
    BrightnessDown,
    BrightnessUp,
    MicMute,
    ToggleNotch,
}

static APP_HANDLE: OnceLock<AppHandle> = OnceLock::new();
static HOOK_TX: OnceLock<Mutex<Sender<HookAction>>> = OnceLock::new();
static LAST_VOLUME: AtomicU32 = AtomicU32::new(999);
static LAST_MUTED: AtomicU32 = AtomicU32::new(999);
static LAST_BRIGHTNESS: AtomicU32 = AtomicU32::new(999);
static LAST_MIC_VOLUME: AtomicU32 = AtomicU32::new(999);
static LAST_MIC_MUTED: AtomicU32 = AtomicU32::new(999);
static NOTCH_HIDDEN: AtomicBool = AtomicBool::new(false);

pub fn is_notch_hidden() -> bool {
    NOTCH_HIDDEN.load(Ordering::SeqCst)
}

pub fn set_notch_hidden(hidden: bool) -> bool {
    NOTCH_HIDDEN.store(hidden, Ordering::SeqCst);
    if let Some(app) = APP_HANDLE.get() {
        let _ = app.emit("notch-visibility-changed", hidden);
        if let Some(win) = app.get_webview_window("main") {
            let _ = win.set_ignore_cursor_events(hidden);
        }
        if !hidden {
            trigger_hud_toggle(
                "Notch Island",
                "Notch Ditampilkan Kembali",
                "🏝",
                "active",
                "#0381fe",
            );
        }
    }
    hidden
}

pub fn toggle_notch_visibility() -> bool {
    let next = !NOTCH_HIDDEN.load(Ordering::SeqCst);
    set_notch_hidden(next)
}

pub fn trigger_hud(kind: &str, value: u32, is_muted: bool) {
    if kind == "volume" || kind == "brightness" || kind == "microphone" {
        suppress_native_windows_osd_burst();
    }
    if let Some(app) = APP_HANDLE.get() {
        let _ = app.emit(
            "hud-event",
            HudPayload {
                kind: kind.to_string(),
                value,
                is_muted,
                title: None,
                subtitle: None,
                icon: None,
                status: None,
                accent: None,
            },
        );
    }
}

pub fn trigger_hud_toggle(title: &str, subtitle: &str, icon: &str, status: &str, accent: &str) {
    if let Some(app) = APP_HANDLE.get() {
        let _ = app.emit(
            "hud-event",
            HudPayload {
                kind: "toggle".to_string(),
                value: 0,
                is_muted: false,
                title: Some(title.to_string()),
                subtitle: Some(subtitle.to_string()),
                icon: Some(icon.to_string()),
                status: Some(status.to_string()),
                accent: Some(accent.to_string()),
            },
        );
    }
}

pub fn trigger_hud_notification(app_name: &str, title: &str, icon: &str, accent: &str) {
    if let Some(app) = APP_HANDLE.get() {
        let _ = app.emit(
            "hud-event",
            HudPayload {
                kind: "notification".to_string(),
                value: 0,
                is_muted: false,
                title: Some(app_name.to_string()),
                subtitle: Some(title.to_string()),
                icon: Some(icon.to_string()),
                status: Some("new".to_string()),
                accent: Some(accent.to_string()),
            },
        );
    }
}

// ═══════════════════════════════════════════════════════════
// SUPPRESS NATIVE WINDOWS VOLUME & BRIGHTNESS OSD FLYOUT
// Mendukung Windows 11 (XamlExplorerHostIslandWindow Hardware Confirmator)
// dan Windows 10 (NativeHWNDHost + DirectUIHWND) secara aman & presisi
// ═══════════════════════════════════════════════════════════

unsafe fn is_native_windows_osd(hwnd: HWND) -> bool {
    if hwnd.0.is_null() {
        return false;
    }

    let mut class_buf = [0u16; 128];
    let class_len = GetClassNameW(hwnd, &mut class_buf);
    if class_len <= 0 {
        return false;
    }
    let class_name = String::from_utf16_lossy(&class_buf[..class_len as usize]);

    // 1. Windows 11 Hardware Confirmator (Volume / Brightness flyout di bawah tengah layar)
    if class_name == "XamlExplorerHostIslandWindow" {
        // Pastikan tidak menyentuh Alt+Tab ("Task Switching") atau overlay layar penuh
        if GetWindowTextLengthW(hwnd) != 0 {
            return false;
        }
        let ex_style = GetWindowLongW(hwnd, GWL_EXSTYLE) as u32;
        let required_flags = WS_EX_NOACTIVATE.0 | WS_EX_TOOLWINDOW.0 | WS_EX_TOPMOST.0;
        if (ex_style & required_flags) != required_flags {
            return false;
        }

        let mut rect = RECT::default();
        if GetWindowRect(hwnd, &mut rect).is_ok() {
            let w = rect.right - rect.left;
            let h = rect.bottom - rect.top;
            return (60..=520).contains(&w) && (30..=200).contains(&h);
        }
        return false;
    }

    // 2. Windows 10 Volume / Brightness OSD (NativeHWNDHost -> DirectUIHWND)
    if class_name == "NativeHWNDHost" {
        if let Ok(child) = FindWindowExW(hwnd, HWND::default(), w!("DirectUIHWND"), None) {
            if !child.0.is_null() {
                let mut rect = RECT::default();
                if GetWindowRect(hwnd, &mut rect).is_ok() {
                    let w = rect.right - rect.left;
                    let h = rect.bottom - rect.top;
                    return (40..=520).contains(&w) && (40..=260).contains(&h);
                }
            }
        }
    }

    false
}

unsafe fn hide_osd_hwnd(hwnd: HWND) {
    let _ = ShowWindowAsync(hwnd, SW_HIDE);
    let _ = SetWindowPos(
        hwnd,
        None,
        0,
        0,
        0,
        0,
        SWP_HIDEWINDOW | SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE,
    );
}

/// Pindai dan sembunyikan jendela OSD Volume/Kecerahan bawaan Windows jika sedang tampil
fn hide_all_native_osd_windows() {
    unsafe {
        // Windows 11 Hardware Confirmator (berada di z-band khusus, ditemukan oleh FindWindowExW)
        let mut h = HWND::default();
        loop {
            match FindWindowExW(
                HWND::default(),
                h,
                w!("XamlExplorerHostIslandWindow"),
                None,
            ) {
                Ok(found) if !found.0.is_null() => {
                    h = found;
                    if is_native_windows_osd(found) && IsWindowVisible(found).as_bool() {
                        hide_osd_hwnd(found);
                    }
                }
                _ => break,
            }
        }

        // Windows 10 NativeHWNDHost
        let mut h10 = HWND::default();
        loop {
            match FindWindowExW(HWND::default(), h10, w!("NativeHWNDHost"), None) {
                Ok(found) if !found.0.is_null() => {
                    h10 = found;
                    if is_native_windows_osd(found) && IsWindowVisible(found).as_bool() {
                        hide_osd_hwnd(found);
                    }
                }
                _ => break,
            }
        }
    }
}

/// Sapu ulang singkat (0ms, 20ms, 60ms) setelah perubahan kecerahan/volume
/// agar OSD bawaan Windows (termasuk dari Fn+Brightness ACPI) langsung tersembunyi
fn suppress_native_windows_osd_burst() {
    hide_all_native_osd_windows();
    std::thread::spawn(|| {
        std::thread::sleep(std::time::Duration::from_millis(20));
        hide_all_native_osd_windows();
        std::thread::sleep(std::time::Duration::from_millis(45));
        hide_all_native_osd_windows();
    });
}

/// WinEvent hook instan: menangkap tepat saat Windows menampilkan jendela OSD Volume/Kecerahan
unsafe extern "system" fn win_event_osd_proc(
    _hook: HWINEVENTHOOK,
    _event: u32,
    hwnd: HWND,
    id_object: i32,
    id_child: i32,
    _id_event_thread: u32,
    _dwms_event_time: u32,
) {
    if id_object != OBJID_WINDOW.0 || id_child != 0 || hwnd.0.is_null() {
        return;
    }

    if is_native_windows_osd(hwnd) {
        hide_osd_hwnd(hwnd);
    }
}

fn dispatch_hook_action(action: HookAction) {
    if let Some(lock) = HOOK_TX.get() {
        if let Ok(tx) = lock.lock() {
            let _ = tx.send(action);
        }
    }
}

/// Keyboard hook ultra-ringan (<0.05ms, non-blocking) agar tidak pernah terkena timeout Windows
/// dan mencegah tombol Volume/Kecerahan/Mic memunculkan flyout bawaan Windows
unsafe extern "system" fn low_level_keyboard_proc(
    code: i32,
    wparam: WPARAM,
    lparam: LPARAM,
) -> LRESULT {
    if code >= 0 {
        let msg = wparam.0 as u32;
        let is_down = msg == WM_KEYDOWN || msg == WM_SYSKEYDOWN;
        let is_up = msg == WM_KEYUP || msg == WM_SYSKEYUP;

        if is_down || is_up {
            let kbd = *(lparam.0 as *const KBDLLHOOKSTRUCT);
            match kbd.vkCode {
                VK_VOLUME_UP => {
                    if is_down {
                        dispatch_hook_action(HookAction::VolumeUp);
                    }
                    return LRESULT(1);
                }
                VK_VOLUME_DOWN => {
                    if is_down {
                        dispatch_hook_action(HookAction::VolumeDown);
                    }
                    return LRESULT(1);
                }
                VK_VOLUME_MUTE => {
                    if is_down {
                        dispatch_hook_action(HookAction::VolumeMute);
                    }
                    return LRESULT(1);
                }
                VK_BRIGHTNESS_DOWN => {
                    if is_down {
                        dispatch_hook_action(HookAction::BrightnessDown);
                    }
                    return LRESULT(1);
                }
                VK_BRIGHTNESS_UP => {
                    if is_down {
                        dispatch_hook_action(HookAction::BrightnessUp);
                    }
                    return LRESULT(1);
                }
                VK_F20 => {
                    if is_down {
                        dispatch_hook_action(HookAction::MicMute);
                    }
                    return LRESULT(1);
                }
                // Hotkey Alt + N: Sembunyikan / Tampilkan Notch Island (Cinema / Video Mode)
                VK_N if is_down => {
                    let is_alt = (kbd.flags.0 & 0x20) != 0
                        || windows::Win32::UI::Input::KeyboardAndMouse::GetAsyncKeyState(0x12) < 0;
                    let is_ctrl =
                        windows::Win32::UI::Input::KeyboardAndMouse::GetAsyncKeyState(0x11) < 0;
                    let is_shift =
                        windows::Win32::UI::Input::KeyboardAndMouse::GetAsyncKeyState(0x10) < 0;

                    if is_alt && !is_ctrl && !is_shift {
                        dispatch_hook_action(HookAction::ToggleNotch);
                        return LRESULT(1);
                    }
                }
                _ => {}
            }
        }
    }
    CallNextHookEx(HHOOK::default(), code, wparam, lparam)
}

/// Inisialisasi HUD monitoring, keyboard interceptor, & peredam OSD bawaan Windows
pub fn start_hud_monitor(app: AppHandle) {
    let _ = APP_HANDLE.set(app.clone());

    // 0. Worker thread eksekusi aksi tombol (menjaga WH_KEYBOARD_LL tetap 0ms & anti-timeout)
    let (tx, rx) = mpsc::channel::<HookAction>();
    let _ = HOOK_TX.set(Mutex::new(tx));

    std::thread::spawn(move || {
        // Seed kecerahan awal di background
        let initial_bright = crate::brightness::get_brightness();
        LAST_BRIGHTNESS.store(initial_bright, Ordering::Relaxed);

        while let Ok(action) = rx.recv() {
            match action {
                HookAction::VolumeUp => {
                    let (vol, _) = crate::audio::get_master_volume();
                    let new_vol = (vol + 2).min(100);
                    crate::audio::set_master_volume(new_vol);
                    LAST_VOLUME.store(new_vol, Ordering::Relaxed);
                    LAST_MUTED.store(0, Ordering::Relaxed);
                    trigger_hud("volume", new_vol, false);
                }
                HookAction::VolumeDown => {
                    let (vol, _) = crate::audio::get_master_volume();
                    let new_vol = vol.saturating_sub(2);
                    crate::audio::set_master_volume(new_vol);
                    LAST_VOLUME.store(new_vol, Ordering::Relaxed);
                    LAST_MUTED.store(0, Ordering::Relaxed);
                    trigger_hud("volume", new_vol, false);
                }
                HookAction::VolumeMute => {
                    let _ = crate::audio::toggle_master_mute();
                    let (vol, is_muted) = crate::audio::get_master_volume();
                    LAST_VOLUME.store(vol, Ordering::Relaxed);
                    LAST_MUTED.store(if is_muted { 1 } else { 0 }, Ordering::Relaxed);
                    trigger_hud("volume", vol, is_muted);
                }
                HookAction::BrightnessDown => {
                    let cur = crate::brightness::get_cached_brightness();
                    let next = cur.saturating_sub(5);
                    crate::brightness::set_brightness(next);
                    LAST_BRIGHTNESS.store(next, Ordering::Relaxed);
                    trigger_hud("brightness", next, false);
                }
                HookAction::BrightnessUp => {
                    let cur = crate::brightness::get_cached_brightness();
                    let next = (cur + 5).min(100);
                    crate::brightness::set_brightness(next);
                    LAST_BRIGHTNESS.store(next, Ordering::Relaxed);
                    trigger_hud("brightness", next, false);
                }
                HookAction::MicMute => {
                    let is_muted = crate::audio::toggle_microphone_mute();
                    let (vol, _) = crate::audio::get_microphone_volume();
                    LAST_MIC_MUTED.store(if is_muted { 1 } else { 0 }, Ordering::Relaxed);
                    LAST_MIC_VOLUME.store(vol, Ordering::Relaxed);
                    trigger_hud("microphone", vol, is_muted);
                }
                HookAction::ToggleNotch => {
                    toggle_notch_visibility();
                }
            }
        }
    });

    // 1. Thread Message Loop: WH_KEYBOARD_LL + SetWinEventHook peredam OSD bawaan Windows
    std::thread::spawn(|| {
        // Sembunyikan jika OSD sedang tampil saat startup
        hide_all_native_osd_windows();

        unsafe {
            let _kbd_hook = SetWindowsHookExW(
                WH_KEYBOARD_LL,
                Some(low_level_keyboard_proc),
                None,
                0,
            );

            // Tangkap EVENT_OBJECT_CREATE (0x8000) & EVENT_OBJECT_SHOW (0x8002) secara instan
            let _osd_show_hook = SetWinEventHook(
                EVENT_OBJECT_CREATE,
                EVENT_OBJECT_SHOW,
                None,
                Some(win_event_osd_proc),
                0,
                0,
                WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS,
            );

            // Tangkap juga EVENT_OBJECT_LOCATIONCHANGE (0x800B) saat Windows memindahkan & menampilkan ulang OSD
            let _osd_move_hook = SetWinEventHook(
                EVENT_OBJECT_LOCATIONCHANGE,
                EVENT_OBJECT_LOCATIONCHANGE,
                None,
                Some(win_event_osd_proc),
                0,
                0,
                WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS,
            );

            let mut msg = MSG::default();
            while GetMessageW(&mut msg, None, 0, 0).as_bool() {
                DispatchMessageW(&msg);
            }
        }
    });

    // 2. Thread Poller Volume & Mikrofon: Mendeteksi perubahan volume & mute secara real-time (< 80ms)
    std::thread::spawn(move || {
        loop {
            // Master Speaker / Headphone Volume & Mute
            let (vol, is_muted) = crate::audio::get_master_volume();
            let muted_val = if is_muted { 1 } else { 0 };

            let prev_vol = LAST_VOLUME.swap(vol, Ordering::Relaxed);
            let prev_muted = LAST_MUTED.swap(muted_val, Ordering::Relaxed);

            if prev_vol != 999 && (prev_vol != vol || prev_muted != muted_val) {
                trigger_hud("volume", vol, is_muted);
            }

            // Microphone Volume & Mute (Tombol Mic Laptop, Fn+F9, Win+Alt+K, software)
            let (mic_vol, is_mic_muted) = crate::audio::get_microphone_volume();
            let mic_muted_val = if is_mic_muted { 1 } else { 0 };

            let prev_mic_vol = LAST_MIC_VOLUME.swap(mic_vol, Ordering::Relaxed);
            let prev_mic_muted = LAST_MIC_MUTED.swap(mic_muted_val, Ordering::Relaxed);

            if prev_mic_muted != 999
                && (prev_mic_muted != mic_muted_val || (prev_mic_vol != mic_vol && !is_mic_muted))
            {
                trigger_hud("microphone", mic_vol, is_mic_muted);
            }

            std::thread::sleep(std::time::Duration::from_millis(80));
        }
    });

    // 3. Thread Event Listener Kecerahan: Mendengarkan WmiMonitorBrightnessEvent secara native
    std::thread::spawn(move || {
        let child = Command::new("powershell")
            .args([
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Register-CimIndicationEvent -Namespace root/wmi -ClassName WmiMonitorBrightnessEvent -SourceIdentifier 'BEvt'; while ($true) { $e = Wait-Event -SourceIdentifier 'BEvt'; $b = $e.SourceEventArgs.NewEvent.Brightness; [Console]::WriteLine($b); Remove-Event -EventIdentifier $e.EventIdentifier; }",
            ])
            .creation_flags(CREATE_NO_WINDOW)
            .stdout(Stdio::piped())
            .spawn();

        if let Ok(mut c) = child {
            crate::startup::stop_with_app(&c);
            if let Some(stdout) = c.stdout.take() {
                let reader = BufReader::new(stdout);
                for line in reader.lines().flatten() {
                    if let Ok(val) = line.trim().parse::<u32>() {
                        crate::brightness::update_cached_brightness(val);
                        let prev = LAST_BRIGHTNESS.swap(val, Ordering::Relaxed);
                        if prev != 999 && prev != val {
                            trigger_hud("brightness", val, false);
                        }
                    }
                }
            }
        }
    });
}
