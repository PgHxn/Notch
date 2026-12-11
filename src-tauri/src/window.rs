use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Mutex, OnceLock};
use std::time::{Duration, Instant};
use tauri::{AppHandle, Emitter, LogicalSize, Manager, PhysicalPosition, WebviewWindow};

pub const IDLE_WIDTH: f64 = 300.0;
pub const IDLE_HEIGHT: f64 = 34.0;

static RESIZE_GEN: AtomicU64 = AtomicU64::new(0);
static LAST_WAS_EXPANDED: AtomicBool = AtomicBool::new(false);
static LAST_TARGET_RECT: Mutex<Option<(i32, i32, i32, i32)>> = Mutex::new(None);
static IS_DODGING: AtomicBool = AtomicBool::new(false);
static LAST_COLLAPSE_MS: AtomicU64 = AtomicU64::new(0);
static WINDOW_EPOCH: OnceLock<Instant> = OnceLock::new();

fn window_monotonic_ms() -> u64 {
    WINDOW_EPOCH
        .get_or_init(Instant::now)
        .elapsed()
        .as_millis() as u64
}


#[cfg(target_os = "windows")]
#[link(name = "dwmapi")]
extern "system" {
    fn DwmSetWindowAttribute(
        hwnd: *mut std::ffi::c_void,
        dw_attribute: u32,
        pv_attribute: *const std::ffi::c_void,
        cb_attribute: u32,
    ) -> i32;
    fn DwmGetWindowAttribute(
        hwnd: *mut std::ffi::c_void,
        dw_attribute: u32,
        pv_attribute: *mut std::ffi::c_void,
        cb_attribute: u32,
    ) -> i32;
    fn DwmFlush() -> i32;
}

#[cfg(target_os = "windows")]
fn disable_dwm_frame_artifacts(win: &WebviewWindow) {
    if let Ok(hwnd) = win.hwnd() {
        const DWMWA_WINDOW_CORNER_PREFERENCE: u32 = 33;
        const DWMWCP_DONOTROUND: u32 = 1;
        const DWMWA_BORDER_COLOR: u32 = 34;
        const DWMWA_COLOR_NONE: u32 = 0xFFFFFFFE;

        unsafe {
            let corner_pref = DWMWCP_DONOTROUND;
            let _ = DwmSetWindowAttribute(
                hwnd.0 as *mut std::ffi::c_void,
                DWMWA_WINDOW_CORNER_PREFERENCE,
                &corner_pref as *const u32 as *const std::ffi::c_void,
                std::mem::size_of::<u32>() as u32,
            );

            let border_color = DWMWA_COLOR_NONE;
            let _ = DwmSetWindowAttribute(
                hwnd.0 as *mut std::ffi::c_void,
                DWMWA_BORDER_COLOR,
                &border_color as *const u32 as *const std::ffi::c_void,
                std::mem::size_of::<u32>() as u32,
            );
        }
    }
}

/// Terapkan posisi + ukuran secara atomik dalam 1 Win32 SetWindowPos agar bebas jitter horizontal
#[cfg(target_os = "windows")]
fn apply_window_rect_atomic(win: &WebviewWindow, x: i32, y: i32, w: i32, h: i32) {
    use windows::Win32::Foundation::HWND;
    use windows::Win32::UI::WindowsAndMessaging::{
        SetWindowPos, SWP_NOACTIVATE, SWP_NOOWNERZORDER, SWP_NOZORDER,
    };

    if let Ok(raw_hwnd) = win.hwnd() {
        unsafe {
            let _ = SetWindowPos(
                HWND(raw_hwnd.0),
                None,
                x,
                y,
                w,
                h,
                SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER,
            );
        }
    }
}

#[cfg(target_os = "windows")]
fn read_current_window_size(win: &WebviewWindow) -> Option<(i32, i32)> {
    use windows::Win32::Foundation::{HWND, RECT};
    use windows::Win32::UI::WindowsAndMessaging::GetWindowRect;

    let raw_hwnd = win.hwnd().ok()?;
    let mut rect = RECT::default();
    unsafe {
        if GetWindowRect(HWND(raw_hwnd.0), &mut rect).is_ok() {
            let w = rect.right - rect.left;
            let h = rect.bottom - rect.top;
            if w > 0 && h > 0 {
                return Some((w, h));
            }
        }
    }
    None
}

/// Animasikan ukuran & posisi tengah window notch secara mulus (120fps, kurva One UI ease-out)
/// Setiap panggilan baru membatalkan animasi lama secara instan dan melanjutkan dari ukuran aktual saat itu.
pub fn animate_island_window(win: &WebviewWindow, target_w: f64, target_h: f64, is_expanded: bool) {
    let Some(monitor) = win.current_monitor().ok().flatten() else {
        return;
    };

    let screen_size = monitor.size();
    let monitor_pos = monitor.position();
    let scale = monitor.scale_factor();

    let target_pw = (target_w * scale).round() as i32;
    let target_ph = (target_h * scale).round() as i32;
    let target_x = monitor_pos.x + (screen_size.width as i32 - target_pw) / 2;
    let target_y = monitor_pos.y;

    let was_expanded = LAST_WAS_EXPANDED.swap(is_expanded, Ordering::AcqRel);
    if is_expanded {
        // Pastikan status minggir (dodge) & click-through dicabut saat notch terbuka
        if IS_DODGING.swap(false, Ordering::AcqRel) {
            let _ = win.emit("notch-dodge-changed", false);
        }
        if !crate::hud::is_notch_hidden() {
            let win_cursor = win.clone();
            let _ = win.run_on_main_thread(move || {
                let _ = win_cursor.set_ignore_cursor_events(false);
            });
        }
    } else if was_expanded {
        LAST_COLLAPSE_MS.store(window_monotonic_ms(), Ordering::Release);
    }

    // Hindari restart animasi bila target fisik identik
    if let Ok(mut last) = LAST_TARGET_RECT.lock() {
        if *last == Some((target_x, target_y, target_pw, target_ph)) {
            return;
        }
        *last = Some((target_x, target_y, target_pw, target_ph));
    }

    let gen = RESIZE_GEN.fetch_add(1, Ordering::AcqRel) + 1;

    #[cfg(target_os = "windows")]
    {
        let (start_pw, start_ph) =
            read_current_window_size(win).unwrap_or((target_pw, target_ph));

        // Jika ukuran sama persis, cukup sinkronkan posisi tengah 1 kali
        if start_pw == target_pw && start_ph == target_ph {
            let win_clone = win.clone();
            let _ = win.run_on_main_thread(move || {
                if RESIZE_GEN.load(Ordering::Acquire) == gen {
                    apply_window_rect_atomic(&win_clone, target_x, target_y, target_pw, target_ph);
                }
            });
            return;
        }

        // Durasi disesuaikan dengan karakter transisi One UI 9
        let duration_ms: u64 = match (was_expanded, is_expanded) {
            (true, true) => 220,   // Pindah tab / buka detail Wi-Fi-BT / perluas notif
            (false, true) => 235,  // Membuka poni dari idle
            (true, false) => 175,  // Menutup poni kembali ke bezel
            (false, false) => 160, // Perubahan idle HUD / lirik
        };

        let win_clone = win.clone();
        let monitor_x = monitor_pos.x;
        let screen_w = screen_size.width as i32;

        std::thread::spawn(move || {
            let start_time = Instant::now();
            let duration = Duration::from_millis(duration_ms);
            let mut last_dispatched = (i32::MIN, i32::MIN, i32::MIN, i32::MIN);
            let in_flight = std::sync::Arc::new(AtomicBool::new(false));

            loop {
                if RESIZE_GEN.load(Ordering::Acquire) != gen {
                    break;
                }

                let elapsed = start_time.elapsed();
                let raw_t = (elapsed.as_secs_f64() / duration.as_secs_f64()).min(1.0);
                // Smooth deceleration ala One UI (setara cubic-bezier(0.22, 1, 0.36, 1))
                let eased = 1.0 - (1.0 - raw_t).powf(3.2);

                let (cur_w, cur_h) = if raw_t >= 1.0 {
                    (target_pw, target_ph)
                } else {
                    let w = (start_pw as f64 + (target_pw - start_pw) as f64 * eased).round() as i32;
                    let h = (start_ph as f64 + (target_ph - start_ph) as f64 * eased).round() as i32;
                    (w, h)
                };

                let cur_x = monitor_x + (screen_w - cur_w) / 2;
                let frame = (cur_x, target_y, cur_w, cur_h);

                // Jangan menumpuk closure SetWindowPos di main thread saat frame sebelumnya masih diproses
                let should_dispatch = frame != last_dispatched
                    && (raw_t >= 1.0 || !in_flight.swap(true, Ordering::AcqRel));

                if should_dispatch {
                    last_dispatched = frame;
                    let win_frame = win_clone.clone();
                    let in_flight_clone = in_flight.clone();
                    let _ = win_clone.run_on_main_thread(move || {
                        if RESIZE_GEN.load(Ordering::Acquire) == gen {
                            apply_window_rect_atomic(&win_frame, frame.0, frame.1, frame.2, frame.3);
                        }
                        in_flight_clone.store(false, Ordering::Release);
                    });
                }

                if raw_t >= 1.0 {
                    break;
                }

                // Sinkronkan langsung ke VSync DWM monitor (60/120/144/165Hz) agar bebas jitter timer 15.6ms
                let wait_start = Instant::now();
                let flushed_ok = unsafe { DwmFlush() } == 0;
                if !flushed_ok || wait_start.elapsed() < Duration::from_millis(2) {
                    std::thread::sleep(Duration::from_millis(7));
                }
            }
        });
    }

    #[cfg(not(target_os = "windows"))]
    {
        let _ = win.set_position(PhysicalPosition::new(target_x, target_y));
        let _ = win.set_size(LogicalSize::new(target_w, target_h));
    }
}

/// Konfigurasi window notch (Poni-style):
/// - Menempel di bagian atas layar (bezel monitor)
/// - Transparan, tanpa frame/titlebar
/// - Always on top
/// - Ukuran idle: 300x34 (notch ringkas dengan jam & mini status)
/// - Ukuran expanded: dinamis per tab
pub fn setup_island_window(win: &WebviewWindow) {
    #[cfg(target_os = "windows")]
    disable_dwm_frame_artifacts(win);

    let win_clone = win.clone();
    std::thread::spawn(move || {
        // Coba posisikan window saat startup, dengan retry beberapa kali
        // agar aman saat Windows baru saja login/booting
        for _ in 0..8 {
            if let Some(monitor) = win_clone.current_monitor().ok().flatten() {
                let screen_size = monitor.size();
                let scale = monitor.scale_factor();
                let phys_w = (IDLE_WIDTH * scale).round() as i32;
                let phys_h = (IDLE_HEIGHT * scale).round() as i32;
                let monitor_pos = monitor.position();

                let x = monitor_pos.x + (screen_size.width as i32 - phys_w) / 2;
                let y = monitor_pos.y;

                let _ = win_clone.set_position(PhysicalPosition::new(x, y));
                let _ = win_clone.set_size(LogicalSize::new(IDLE_WIDTH, IDLE_HEIGHT));
                if let Ok(mut last) = LAST_TARGET_RECT.lock() {
                    *last = Some((x, y, phys_w, phys_h));
                }
                break;
            }
            std::thread::sleep(std::time::Duration::from_millis(150));
        }
    });

    // Always on top
    let _ = win.set_always_on_top(true);

    // Pastikan event kursor diterima
    let _ = win.set_ignore_cursor_events(false);
}

#[cfg(target_os = "windows")]
fn is_window_cloaked(hwnd: windows::Win32::Foundation::HWND) -> bool {
    const DWMWA_CLOAKED: u32 = 14;
    let mut cloaked: u32 = 0;
    let hr = unsafe {
        DwmGetWindowAttribute(
            hwnd.0 as *mut std::ffi::c_void,
            DWMWA_CLOAKED,
            &mut cloaked as *mut u32 as *mut std::ffi::c_void,
            std::mem::size_of::<u32>() as u32,
        )
    };
    hr == 0 && cloaked != 0
}

#[cfg(target_os = "windows")]
fn is_file_drag_active(lbutton_down: bool) -> bool {
    if !lbutton_down {
        return false;
    }
    use windows::core::w;
    use windows::Win32::UI::WindowsAndMessaging::{FindWindowW, IsWindowVisible};

    unsafe {
        if let Ok(h) = FindWindowW(w!("SysDragImage"), None) {
            if !h.0.is_null() && IsWindowVisible(h).as_bool() {
                return true;
            }
        }
        if let Ok(h) = FindWindowW(w!("DragWindow"), None) {
            if !h.0.is_null() && IsWindowVisible(h).as_bool() {
                return true;
            }
        }
    }
    false
}

/// Cek apakah ada jendela aplikasi nyata (Chrome, VS Code, Explorer, dsb.) yang berada di belakang area notch.
/// Mengabaikan Desktop (Progman/WorkerW), Taskbar, jendela minimized/cloaked, dan proses Windows Island sendiri.
#[cfg(target_os = "windows")]
fn has_app_behind_notch(
    notch_hwnd: windows::Win32::Foundation::HWND,
    notch_rect: windows::Win32::Foundation::RECT,
) -> bool {
    use windows::Win32::Foundation::RECT;
    use windows::Win32::System::Threading::GetCurrentProcessId;
    use windows::Win32::UI::WindowsAndMessaging::{
        GetClassNameW, GetTopWindow, GetWindow, GetWindowLongW, GetWindowRect,
        GetWindowThreadProcessId, IsIconic, IsWindowVisible, GWL_EXSTYLE, GW_HWNDNEXT,
        WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TRANSPARENT,
    };

    let own_pid = unsafe { GetCurrentProcessId() };
    let mut curr = unsafe { GetTopWindow(None).ok() };
    let mut steps = 0;

    while let Some(hwnd) = curr {
        if hwnd.0.is_null() || steps > 240 {
            break;
        }
        steps += 1;

        let next = unsafe { GetWindow(hwnd, GW_HWNDNEXT).ok() };

        if hwnd == notch_hwnd {
            curr = next;
            continue;
        }

        unsafe {
            if !IsWindowVisible(hwnd).as_bool() || IsIconic(hwnd).as_bool() {
                curr = next;
                continue;
            }

            let mut pid: u32 = 0;
            GetWindowThreadProcessId(hwnd, Some(&mut pid));
            if pid == own_pid {
                curr = next;
                continue;
            }

            let ex_style = GetWindowLongW(hwnd, GWL_EXSTYLE) as u32;
            if (ex_style & WS_EX_TRANSPARENT.0) != 0
                || ((ex_style & WS_EX_TOOLWINDOW.0) != 0 && (ex_style & WS_EX_NOACTIVATE.0) != 0)
            {
                curr = next;
                continue;
            }

            if is_window_cloaked(hwnd) {
                curr = next;
                continue;
            }

            let mut r = RECT::default();
            if GetWindowRect(hwnd, &mut r).is_err() {
                curr = next;
                continue;
            }

            let w = r.right - r.left;
            let h = r.bottom - r.top;
            if w < 120 || h < 48 {
                curr = next;
                continue;
            }

            // Harus benar-benar tumpang tindih dengan area notch di atas layar
            let overlaps = r.right > notch_rect.left
                && r.left < notch_rect.right
                && r.top <= notch_rect.bottom
                && r.bottom > notch_rect.top + 18;

            if !overlaps {
                curr = next;
                continue;
            }

            let mut cls_buf = [0u16; 96];
            let len = GetClassNameW(hwnd, &mut cls_buf) as usize;
            let cls = String::from_utf16_lossy(&cls_buf[..len]);

            if matches!(
                cls.as_str(),
                "Progman"
                    | "WorkerW"
                    | "Shell_TrayWnd"
                    | "Shell_SecondaryTrayWnd"
                    | "SysDragImage"
                    | "DragWindow"
                    | "tooltips_class32"
                    | "EdgeUiInputTopWndClass"
                    | "ApplicationManager_DesktopShellWindow"
                    | "Windows.UI.Core.CoreWindow"
            ) {
                curr = next;
                continue;
            }

            return true;
        }
    }

    false
}

/// Opsi A — Smart Auto-Minggir (Smart Dodge):
/// - Jika ada jendela aplikasi di belakang notch (Chrome, VS Code, dll.) dan kursor masuk ke badan notch,
///   notch otomatis menyusut naik ke bezel + aktifkan click-through agar tab/tombol di belakangnya bisa diklik.
/// - Dorong kursor mentok tepi paling atas layar (y <= 2px) untuk langsung membuka notch.
/// - Saat di Desktop kosong (tidak ada jendela di belakang), hover biasa langsung membuka notch.
/// - Saat drag & drop file (SysDragImage), auto-minggir otomatis dinonaktifkan agar drop file 100% aman.
pub fn start_smart_dodge_monitor(app: AppHandle) {
    #[cfg(target_os = "windows")]
    std::thread::spawn(move || {
        use windows::Win32::Foundation::{HWND, POINT, RECT};
        use windows::Win32::UI::Input::KeyboardAndMouse::{GetAsyncKeyState, VK_LBUTTON};
        use windows::Win32::UI::WindowsAndMessaging::{GetCursorPos, GetWindowRect};

        let mut last_app_behind = false;
        let mut last_app_check = Instant::now() - Duration::from_secs(1);
        let mut top_edge_since: Option<Instant> = None;
        let mut outside_since: Option<Instant> = None;

        let apply_dodge = |app: &AppHandle, win: &WebviewWindow, dodged: bool| {
            let prev = IS_DODGING.swap(dodged, Ordering::AcqRel);
            if prev != dodged {
                let _ = app.emit("notch-dodge-changed", dodged);
                let win_c = win.clone();
                let _ = win.run_on_main_thread(move || {
                    if dodged {
                        let _ = win_c.set_ignore_cursor_events(true);
                    } else if !crate::hud::is_notch_hidden() {
                        let _ = win_c.set_ignore_cursor_events(false);
                    }
                });
            }
        };

        loop {
            let Some(win) = app.get_webview_window("main") else {
                std::thread::sleep(Duration::from_millis(250));
                continue;
            };

            // Jika sedang disembunyikan manual (Alt+N) atau sedang expanded, jangan ganggu
            if crate::hud::is_notch_hidden() || LAST_WAS_EXPANDED.load(Ordering::Acquire) {
                top_edge_since = None;
                outside_since = None;
                if IS_DODGING.load(Ordering::Acquire) && !crate::hud::is_notch_hidden() {
                    apply_dodge(&app, &win, false);
                }
                std::thread::sleep(Duration::from_millis(60));
                continue;
            }

            let Ok(raw_hwnd) = win.hwnd() else {
                std::thread::sleep(Duration::from_millis(120));
                continue;
            };
            let notch_hwnd = HWND(raw_hwnd.0);

            let mut pt = POINT::default();
            let mut rect = RECT::default();
            let ok = unsafe {
                GetCursorPos(&mut pt).is_ok() && GetWindowRect(notch_hwnd, &mut rect).is_ok()
            };
            if !ok || rect.right <= rect.left || rect.bottom <= rect.top {
                std::thread::sleep(Duration::from_millis(80));
                continue;
            }

            let monitor_top = rect.top;
            let near_top_strip = pt.y <= rect.bottom + 90;

            // Jika kursor jauh di bawah layar & tidak sedang dodge, hemat CPU (sleep 65ms)
            if !near_top_strip && !IS_DODGING.load(Ordering::Acquire) {
                top_edge_since = None;
                outside_since = None;
                std::thread::sleep(Duration::from_millis(65));
                continue;
            }

            let lbutton_down = unsafe { (GetAsyncKeyState(VK_LBUTTON.0 as i32) as u16 & 0x8000) != 0 };
            let file_drag = is_file_drag_active(lbutton_down);

            // Jika sedang drag file dari Explorer/Desktop → batalkan dodge seketika agar drop 100% lancar!
            if file_drag {
                top_edge_since = None;
                outside_since = None;
                apply_dodge(&app, &win, false);
                std::thread::sleep(Duration::from_millis(25));
                continue;
            }

            // Cek apakah ada aplikasi di belakang notch (refresh tiap ~100ms saat kursor dekat atas)
            if last_app_check.elapsed() >= Duration::from_millis(100) {
                let behind = has_app_behind_notch(notch_hwnd, rect);
                last_app_check = Instant::now();
                if behind != last_app_behind {
                    last_app_behind = behind;
                    let _ = app.emit("notch-app-behind-changed", behind);
                }
            }

            let in_x = pt.x >= rect.left - 10 && pt.x <= rect.right + 10;
            let in_x_wide = pt.x >= rect.left - 20 && pt.x <= rect.right + 20;
            let at_top_edge = pt.y <= monitor_top + 2 && pt.x >= rect.left && pt.x <= rect.right;
            let in_approach_zone = in_x && pt.y > monitor_top + 2 && pt.y <= rect.bottom + 10;
            let in_leave_zone = in_x_wide && pt.y <= rect.bottom + 18;
            let recently_collapsed =
                window_monotonic_ms().saturating_sub(LAST_COLLAPSE_MS.load(Ordering::Acquire)) < 220;

            let currently_dodged = IS_DODGING.load(Ordering::Acquire);

            // 1. Jika sedang menekan klik kiri (geser tab Chrome / snap window) dekat area notch → selalu minggir
            if lbutton_down && in_leave_zone {
                top_edge_since = None;
                outside_since = None;
                apply_dodge(&app, &win, true);
                std::thread::sleep(Duration::from_millis(20));
                continue;
            }

            // 2. Kursor mentok tepi paling atas layar (y <= 2px) tanpa menahan klik kiri → buka notch!
            if at_top_edge && !lbutton_down {
                outside_since = None;
                let since = *top_edge_since.get_or_insert_with(Instant::now);
                // Dwell 50ms saat sedang dodge (instan tapi aman dari sentuhan tak sengaja saat klik tab)
                let needed_ms = if currently_dodged { 50 } else { 20 };
                if since.elapsed() >= Duration::from_millis(needed_ms) {
                    apply_dodge(&app, &win, false);
                    let _ = app.emit("notch-edge-expand", true);
                    top_edge_since = None;
                }
                std::thread::sleep(Duration::from_millis(16));
                continue;
            } else {
                top_edge_since = None;
            }

            // 3. Kursor masuk ke badan notch saat ada aplikasi di belakangnya → otomatis minggir!
            if last_app_behind && !recently_collapsed && in_approach_zone {
                outside_since = None;
                apply_dodge(&app, &win, true);
            } else if currently_dodged {
                // Jika sudah keluar dari zona atas, tunggu 220ms hysteresis agar tidak berkedip saat pindah antar tab
                if !in_leave_zone || !last_app_behind {
                    let since = *outside_since.get_or_insert_with(Instant::now);
                    if since.elapsed() >= Duration::from_millis(220) {
                        apply_dodge(&app, &win, false);
                        outside_since = None;
                    }
                } else {
                    outside_since = None;
                }
            }

            std::thread::sleep(Duration::from_millis(20));
        }
    });
}
