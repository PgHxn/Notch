// Hanya dikompilasi pada build Full (`--features xena`).
use std::path::PathBuf;

fn session_path() -> Result<PathBuf, String> {
    let base = std::env::var("APPDATA").map_err(|e| e.to_string())?;
    Ok(PathBuf::from(base)
        .join("WindowsIsland")
        .join("xena")
        .join("session.json"))
}

/// Port + token sesi Xena Core yang sedang berjalan (ditulis oleh server Python).
#[tauri::command]
pub fn xena_session() -> Result<serde_json::Value, String> {
    let raw = std::fs::read_to_string(session_path()?).map_err(|e| e.to_string())?;
    serde_json::from_str(&raw).map_err(|e| e.to_string())
}

const SETTINGS_LABEL: &str = "xena-settings";

/// Buka jendela Pengaturan Xena (window terpisah). Dibuat saat dibuka, dihancurkan saat ditutup.
/// Harus async: membuat window dari command sinkron di Windows bisa deadlock.
#[tauri::command]
pub async fn open_xena_settings(app: tauri::AppHandle) -> Result<(), String> {
    use tauri::Manager;

    if let Some(win) = app.get_webview_window(SETTINGS_LABEL) {
        let _ = win.unminimize();
        return win.set_focus().map_err(|e| e.to_string());
    }
    tauri::WebviewWindowBuilder::new(&app, SETTINGS_LABEL, tauri::WebviewUrl::App("index.html".into()))
        .title("Pengaturan Xena")
        .inner_size(900.0, 640.0)
        .min_inner_size(720.0, 520.0)
        .center()
        .resizable(true)
        .decorations(true)
        .always_on_top(false)
        .skip_taskbar(false)
        .theme(Some(tauri::Theme::Dark))
        .build()
        .map(|_| ())
        .map_err(|e| e.to_string())
}

/// Sembunyikan jendela pemanggil dari tangkapan layar (yang terfoto adalah isi di belakangnya).
/// Hanya sebentar saat Xena mengambil cuplikan; dipulihkan sendiri kalau perintah pemulihannya tidak datang.
#[tauri::command]
pub fn xena_exclude_from_capture(window: tauri::WebviewWindow, excluded: bool) -> Result<(), String> {
    window.set_content_protected(excluded).map_err(|e| e.to_string())?;
    if excluded {
        std::thread::spawn(move || {
            std::thread::sleep(std::time::Duration::from_secs(5));
            let _ = window.set_content_protected(false);
        });
    }
    Ok(())
}

#[tauri::command]
pub fn close_xena_settings(app: tauri::AppHandle) -> Result<(), String> {
    use tauri::Manager;

    if let Some(win) = app.get_webview_window(SETTINGS_LABEL) {
        win.close().map_err(|e| e.to_string())?;
    }
    Ok(())
}

// ── Push-to-Talk: tombol global tahan-bicara ────────────────
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use tauri::Emitter;
use tauri_plugin_global_shortcut::{GlobalShortcutExt, Shortcut, ShortcutState};

/// Kombinasi PTT yang sedang terpasang dan apakah sedang ditahan.
#[derive(Default)]
pub struct PttState {
    current: Mutex<Option<Shortcut>>,
    held: Arc<AtomicBool>,
}

fn install(app: &tauri::AppHandle, held: Arc<AtomicBool>, shortcut: Shortcut) -> Result<(), tauri_plugin_global_shortcut::Error> {
    let handle = app.clone();
    app.global_shortcut().on_shortcut(shortcut, move |_app, _sc, event| match event.state {
        // Windows mengulang event saat tombol ditahan: hanya yang pertama dihitung.
        ShortcutState::Pressed => {
            if !held.swap(true, Ordering::SeqCst) {
                let _ = handle.emit("xena-ptt", "pressed");
            }
        }
        ShortcutState::Released => {
            if held.swap(false, Ordering::SeqCst) {
                let _ = handle.emit("xena-ptt", "released");
            }
        }
    })
}

/// Pasang (atau ganti) kombinasi tombol PTT, mis. "Ctrl+Alt+Space". Mengirim event `xena-ptt`
/// ("pressed" saat mulai ditahan, "released" saat dilepas) ke frontend, yang meneruskannya ke Xena Core.
/// Bila kombinasi baru gagal dipasang, kombinasi lama dipulihkan.
#[tauri::command]
pub fn xena_set_ptt(app: tauri::AppHandle, state: tauri::State<'_, PttState>, combo: String) -> Result<(), String> {
    let shortcut: Shortcut = combo
        .trim()
        .parse()
        .map_err(|_| format!("Kombinasi tombol \"{}\" tidak dikenali.", combo.trim()))?;
    if shortcut.mods.is_empty() {
        return Err("Tambahkan minimal satu tombol Ctrl, Alt, Shift, atau Win.".into());
    }

    let mut current = state.current.lock().map_err(|e| e.to_string())?;
    let old = current.take();
    if let Some(old) = old {
        let _ = app.global_shortcut().unregister(old);
    }
    state.held.store(false, Ordering::SeqCst);

    match install(&app, state.held.clone(), shortcut) {
        Ok(()) => {
            *current = Some(shortcut);
            Ok(())
        }
        Err(_) => {
            if let Some(old) = old {
                if install(&app, state.held.clone(), old).is_ok() {
                    *current = Some(old);
                }
            }
            Err("Kombinasi itu tidak bisa dipakai (mungkin sudah dipakai aplikasi lain). Coba yang lain.".to_string())
        }
    }
}

// ── Nyala / mati sepenuhnya (tombol di panel Kontrol) ───────
use tauri::Manager;
use windows::core::{w, PCWSTR};
use windows::Win32::System::Registry::{RegGetValueW, RegSetKeyValueW, HKEY_CURRENT_USER, REG_DWORD, RRF_RT_REG_DWORD};

const APP_KEY: PCWSTR = w!("Software\\WindowsIsland");
const DISABLED_NAME: PCWSTR = w!("XenaDisabled");

pub fn enabled() -> bool {
    let mut value = 0u32;
    let mut size = std::mem::size_of::<u32>() as u32;
    let read = unsafe {
        RegGetValueW(
            HKEY_CURRENT_USER,
            APP_KEY,
            DISABLED_NAME,
            RRF_RT_REG_DWORD,
            None,
            Some(&mut value as *mut u32 as *mut _),
            Some(&mut size),
        )
    };
    !(read.is_ok() && value != 0)
}

#[tauri::command]
pub fn xena_get_enabled() -> bool {
    enabled()
}

/// Mati = server dihentikan (oleh pengawasnya di xena_core), tombol bicara dilepas, pengaturan ditutup.
/// Pilihannya diingat setelah laptop dinyalakan ulang.
#[tauri::command]
pub fn xena_set_enabled(app: tauri::AppHandle, state: tauri::State<'_, PttState>, enabled: bool) -> bool {
    let disabled = u32::from(!enabled);
    let saved = unsafe {
        RegSetKeyValueW(HKEY_CURRENT_USER, APP_KEY, DISABLED_NAME, REG_DWORD.0, Some(&disabled as *const u32 as *const _), 4)
    }
    .is_ok();
    if !saved {
        return false;
    }
    if enabled {
        crate::xena_core::autostart(&app);
    } else {
        if let Some(old) = state.current.lock().ok().and_then(|mut current| current.take()) {
            let _ = app.global_shortcut().unregister(old);
        }
        state.held.store(false, Ordering::SeqCst);
        if let Some(win) = app.get_webview_window(SETTINGS_LABEL) {
            let _ = win.destroy();
        }
    }
    true
}
