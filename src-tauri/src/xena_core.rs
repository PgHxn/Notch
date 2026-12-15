//! Menyiapkan dan menyalakan server Xena pada versi pasangan (folder `xena-core` di samping exe).
//! Di versi pengembangan folder itu tidak ada: server dijalankan sendiri oleh pengembang.

use serde::Serialize;
use std::io::{BufRead, BufReader};
use std::os::windows::process::CommandExt;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Emitter, Manager};

const CREATE_NO_WINDOW: u32 = 0x08000000;
const EVENT: &str = "xena-core";
const MAX_RESTARTS: u32 = 3;

/// state: external | missing | setting_up | starting | running | error
#[derive(Clone, Serialize)]
pub struct CoreStatus {
    state: &'static str,
    step: u8,
    total: u8,
    message: String,
}

impl CoreStatus {
    fn new(state: &'static str, message: impl Into<String>) -> Self {
        Self { state, step: 0, total: 0, message: message.into() }
    }
}

pub struct CoreState(Mutex<CoreStatus>);

impl Default for CoreState {
    fn default() -> Self {
        Self(Mutex::new(CoreStatus::new("external", "")))
    }
}

fn core_dir() -> Option<PathBuf> {
    let dir = std::env::current_exe().ok()?.parent()?.join("xena-core");
    dir.join("app").join("main.py").is_file().then_some(dir)
}

fn runtime_dir() -> Option<PathBuf> {
    Some(PathBuf::from(std::env::var_os("LOCALAPPDATA")?).join("WindowsIsland").join("xena-runtime"))
}

/// Siap = penyiapan pernah selesai dengan daftar paket yang sama persis seperti yang dibawa versi ini.
fn is_ready(core: &PathBuf, runtime: &PathBuf) -> bool {
    let wanted = std::fs::read(core.join("packaging").join("requirements-core.lock")).ok();
    wanted.is_some()
        && wanted == std::fs::read(runtime.join("ready.txt")).ok()
        && runtime.join("venv").join("Scripts").join("python.exe").is_file()
}

/// Sudah ada server yang menjawab (mis. dijalankan manual)? Jangan nyalakan yang kedua.
/// File sesi bisa tertinggal setelah laptop mati mendadak, jadi prosesnya juga harus benar-benar Python yang hidup.
fn server_alive() -> bool {
    let session = std::env::var_os("APPDATA")
        .map(|base| PathBuf::from(base).join("WindowsIsland").join("xena").join("session.json"))
        .and_then(|path| std::fs::read_to_string(path).ok())
        .and_then(|raw| serde_json::from_str::<serde_json::Value>(&raw).ok());
    let number = |key: &str| session.as_ref().and_then(|v| v.get(key)).and_then(|n| n.as_u64());
    let (Some(port), Some(pid)) = (
        number("port").and_then(|p| u16::try_from(p).ok()),
        number("pid").and_then(|p| u32::try_from(p).ok()),
    ) else {
        return false;
    };
    if !crate::audio::get_process_name(pid).to_lowercase().starts_with("python") {
        return false;
    }
    let address = std::net::SocketAddr::from(([127, 0, 0, 1], port));
    std::net::TcpStream::connect_timeout(&address, std::time::Duration::from_millis(400)).is_ok()
}

fn publish(app: &AppHandle, status: CoreStatus) {
    if let Some(state) = app.try_state::<CoreState>() {
        if let Ok(mut current) = state.0.lock() {
            *current = status.clone();
        }
    }
    let _ = app.emit(EVENT, status);
}

/// Nyalakan server dan jaga tetap hidup. Memblokir selama server berjalan: panggil dari thread sendiri.
fn start_server(app: &AppHandle, core: &PathBuf, runtime: &PathBuf) {
    // Hanya satu pengawas: menyalakan lagi menunggu yang lama selesai mematikan servernya.
    static SUPERVISOR: Mutex<()> = Mutex::new(());
    let _only = SUPERVISOR.lock().unwrap_or_else(|e| e.into_inner());
    let mut crashes = 0;
    loop {
        if !crate::xena::enabled() {
            return publish(app, CoreStatus::new("external", ""));
        }
        if server_alive() {
            return publish(app, CoreStatus::new("running", ""));
        }
        publish(app, CoreStatus::new("starting", "Menyalakan Xena…"));
        let started = Instant::now();
        let mut child = match spawn_server(core, runtime) {
            Ok(child) => child,
            Err(message) => return publish(app, CoreStatus::new("error", message)),
        };
        publish(app, CoreStatus::new("running", ""));
        if !wait_while_enabled(&mut child) {
            stop_tree(&mut child);
            return publish(app, CoreStatus::new("external", ""));
        }
        // Berjalan lama sebelum berhenti = kejadian baru, hitungannya diulang.
        crashes = if started.elapsed() > Duration::from_secs(300) { 1 } else { crashes + 1 };
        if crashes > MAX_RESTARTS {
            return publish(app, CoreStatus::new("error", "Server Xena berhenti berulang kali."));
        }
        std::thread::sleep(Duration::from_secs(2 * crashes as u64));
    }
}

/// true = server berhenti sendiri; false = pengguna mematikan Xena.
fn wait_while_enabled(child: &mut Child) -> bool {
    loop {
        if !crate::xena::enabled() {
            return false;
        }
        if !matches!(child.try_wait(), Ok(None)) {
            return true;
        }
        std::thread::sleep(Duration::from_millis(500));
    }
}

/// python.exe milik venv menjalankan Python asli sebagai anak, jadi seluruh pohonnya dihentikan.
fn stop_tree(child: &mut Child) {
    let _ = Command::new("taskkill")
        .args(["/PID", &child.id().to_string(), "/T", "/F"])
        .creation_flags(CREATE_NO_WINDOW)
        .status();
    let _ = child.wait();
}

fn spawn_server(core: &PathBuf, runtime: &PathBuf) -> Result<Child, String> {
    // Log sebelumnya disimpan satu, supaya penyebab crash masih bisa dibaca setelah dinyalakan ulang.
    let log_path = runtime.join("server.log");
    let _ = std::fs::rename(&log_path, runtime.join("server.prev.log"));
    let log = std::fs::File::create(&log_path).map_err(|e| format!("Log tidak bisa dibuat: {e}"))?;
    Command::new(runtime.join("venv").join("Scripts").join("python.exe"))
        .args(["-m", "app.main"])
        .current_dir(core)
        .env("XENA_PARENT_PID", std::process::id().to_string()) // server ikut berhenti saat notch ditutup
        .env("XENA_UV", runtime.join("uv.exe"))
        .env("UV_CACHE_DIR", runtime.join("cache"))
        .env("UV_NO_CONFIG", "1")
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(log)
        .creation_flags(CREATE_NO_WINDOW)
        .spawn()
        .map_err(|e| format!("Server Xena tidak bisa dinyalakan: {e}"))
}

fn run_setup(app: AppHandle, core: PathBuf, runtime: PathBuf) {
    let child = Command::new("powershell.exe")
        .args(["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"])
        .arg(core.join("packaging").join("setup.ps1"))
        .arg("-Runtime")
        .arg(&runtime)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .creation_flags(CREATE_NO_WINDOW)
        .spawn();
    let mut child = match child {
        Ok(child) => child,
        Err(e) => return publish(&app, CoreStatus::new("error", format!("Penyiapan tidak bisa dijalankan: {e}"))),
    };
    let mut failure = None;
    if let Some(out) = child.stdout.take() {
        for line in BufReader::new(out).lines().map_while(Result::ok) {
            let mut parts = line.splitn(4, '|');
            match parts.next() {
                Some("STEP") => {
                    let step = parts.next().and_then(|v| v.parse().ok()).unwrap_or(0);
                    let total = parts.next().and_then(|v| v.parse().ok()).unwrap_or(0);
                    let message = parts.next().unwrap_or("").to_string();
                    publish(&app, CoreStatus { state: "setting_up", step, total, message });
                }
                Some("ERROR") => failure = Some(line[6..].to_string()),
                _ => {}
            }
        }
    }
    let ok = child.wait().map(|s| s.success()).unwrap_or(false);
    if ok && is_ready(&core, &runtime) {
        start_server(&app, &core, &runtime);
    } else {
        let message = failure.unwrap_or_else(|| "Penyiapan berhenti di tengah. Coba lagi.".into());
        publish(&app, CoreStatus::new("error", message));
    }
}

/// Dipanggil saat aplikasi dibuka.
pub fn autostart(app: &AppHandle) {
    if !crate::xena::enabled() {
        return publish(app, CoreStatus::new("external", ""));
    }
    let (Some(core), Some(runtime)) = (core_dir(), runtime_dir()) else { return };
    if is_ready(&core, &runtime) {
        let app = app.clone();
        std::thread::spawn(move || start_server(&app, &core, &runtime));
    } else {
        publish(app, CoreStatus::new("missing", ""));
    }
}

#[tauri::command]
pub fn xena_core_status(state: tauri::State<'_, CoreState>) -> CoreStatus {
    state.0.lock().map(|s| s.clone()).unwrap_or_else(|_| CoreStatus::new("external", ""))
}

/// Siapkan (bila perlu) lalu nyalakan. Tombol "Siapkan" dan "Coba lagi" di panel.
#[tauri::command]
pub fn xena_core_setup(app: AppHandle, state: tauri::State<'_, CoreState>) -> Result<(), String> {
    let (Some(core), Some(runtime)) = (core_dir(), runtime_dir()) else {
        return Err("Versi ini tidak membawa server Xena.".into());
    };
    {
        let mut current = state.0.lock().map_err(|_| "Status tidak bisa dibaca.".to_string())?;
        if current.state == "setting_up" || current.state == "starting" {
            return Ok(()); // sudah berjalan
        }
        *current = CoreStatus::new("setting_up", "Memulai…");
    }
    std::thread::spawn(move || {
        if is_ready(&core, &runtime) {
            start_server(&app, &core, &runtime);
        } else {
            run_setup(app, core, runtime);
        }
    });
    Ok(())
}
