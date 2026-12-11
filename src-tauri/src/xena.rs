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

#[tauri::command]
pub fn close_xena_settings(app: tauri::AppHandle) -> Result<(), String> {
    use tauri::Manager;

    if let Some(win) = app.get_webview_window(SETTINGS_LABEL) {
        win.close().map_err(|e| e.to_string())?;
    }
    Ok(())
}
