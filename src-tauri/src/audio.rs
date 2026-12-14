use windows::core::{Interface, VARIANT};
use windows::Win32::Foundation::{CloseHandle, BOOL, HWND, LPARAM};
use windows::Win32::Media::Audio::Endpoints::IAudioEndpointVolume;
use windows::Win32::Media::Audio::{
    eCapture, eMultimedia, eRender, IMMDeviceEnumerator, MMDeviceEnumerator,
    IAudioSessionControl2, IAudioSessionManager2, ISimpleAudioVolume,
    DEVICE_STATE_ACTIVE,
};
use windows::Win32::System::Com::{
    CoCreateInstance, CoInitializeEx, CLSCTX_ALL, CLSCTX_INPROC_SERVER, COINIT_MULTITHREADED,
};
use windows::Win32::System::ProcessStatus::GetProcessImageFileNameW;
use windows::Win32::System::Threading::{OpenProcess, PROCESS_QUERY_LIMITED_INFORMATION};
use windows::Win32::UI::Accessibility::{
    CUIAutomation, IUIAutomation, IUIAutomationElement, IUIAutomationRangeValuePattern,
    TreeScope_Descendants, UIA_ControlTypePropertyId, UIA_RangeValuePatternId,
    UIA_SliderControlTypeId,
};
use windows::Win32::UI::WindowsAndMessaging::{
    EnumWindows, GetClassNameW, GetWindowTextLengthW, IsWindowVisible, IsIconic,
    GetForegroundWindow, SetForegroundWindow, ShowWindow, SW_RESTORE, SW_MINIMIZE,
};
use windows::Win32::UI::Input::KeyboardAndMouse::{
    keybd_event, KEYBD_EVENT_FLAGS, KEYEVENTF_KEYUP, VK_CONTROL, VK_DOWN, VK_UP, VK_MENU,
};

/// Ambil master volume (0 - 100) dan status mute dari Windows Core Audio
pub fn get_master_volume() -> (u32, bool) {
    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);

        let enumerator: Result<IMMDeviceEnumerator, _> =
            CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL);

        if let Ok(enumerator) = enumerator {
            if let Ok(device) = enumerator.GetDefaultAudioEndpoint(eRender, eMultimedia) {
                if let Ok(volume_endpoint) = device.Activate::<IAudioEndpointVolume>(CLSCTX_ALL, None) {
                    let level = volume_endpoint.GetMasterVolumeLevelScalar().unwrap_or(0.5);
                    let mute = volume_endpoint.GetMute().unwrap_or(false.into());

                    let vol = (level * 100.0).round() as u32;
                    let is_muted = mute.as_bool();
                    return (vol, is_muted);
                }
            }
        }
    }
    (50, false)
}

/// Atur master volume Windows (0 - 100)
pub fn set_master_volume(vol_percent: u32) -> bool {
    let scalar = (vol_percent.min(100) as f32) / 100.0;
    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);

        let enumerator: Result<IMMDeviceEnumerator, _> =
            CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL);

        if let Ok(enumerator) = enumerator {
            if let Ok(device) = enumerator.GetDefaultAudioEndpoint(eRender, eMultimedia) {
                if let Ok(volume_endpoint) = device.Activate::<IAudioEndpointVolume>(CLSCTX_ALL, None) {
                    let res = volume_endpoint.SetMasterVolumeLevelScalar(scalar, std::ptr::null());
                    return res.is_ok();
                }
            }
        }
    }
    false
}

/// Toggle mute master Windows
pub fn toggle_master_mute() -> bool {
    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);

        let enumerator: Result<IMMDeviceEnumerator, _> =
            CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL);

        if let Ok(enumerator) = enumerator {
            if let Ok(device) = enumerator.GetDefaultAudioEndpoint(eRender, eMultimedia) {
                if let Ok(volume_endpoint) = device.Activate::<IAudioEndpointVolume>(CLSCTX_ALL, None) {
                    if let Ok(mute) = volume_endpoint.GetMute() {
                        let new_mute = !mute.as_bool();
                        let _ = volume_endpoint.SetMute(new_mute, std::ptr::null());
                        return new_mute;
                    }
                }
            }
        }
    }
    false
}

// ---------------------------------------------------------
// SPOTIFY UI AUTOMATION VOLUME CONTROL
// (Bekerja secara independen terpisah dari volume laptop,
//  bahkan saat Spotify memutar lagu via Spotify Connect)
// ---------------------------------------------------------

unsafe extern "system" fn enum_spotify_window(hwnd: HWND, lparam: LPARAM) -> BOOL {
    let target = &mut *(lparam.0 as *mut Option<HWND>);
    let is_visible = IsWindowVisible(hwnd).as_bool();
    let len = GetWindowTextLengthW(hwnd);

    if is_visible && len > 0 {
        let mut pid = 0;
        windows::Win32::UI::WindowsAndMessaging::GetWindowThreadProcessId(hwnd, Some(&mut pid));
        if pid > 0 {
            if let Ok(handle) = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid) {
                let mut img_buf = [0u16; 512];
                let img_len = GetProcessImageFileNameW(handle, &mut img_buf);
                let _ = CloseHandle(handle);
                let img = String::from_utf16_lossy(&img_buf[..img_len as usize]);
                if img.to_lowercase().contains("spotify") {
                    let mut class_buf = [0u16; 256];
                    let class_len = GetClassNameW(hwnd, &mut class_buf);
                    let class_name = String::from_utf16_lossy(&class_buf[..class_len as usize]);
                    if class_name.starts_with("Chrome_WidgetWin_") {
                        *target = Some(hwnd);
                        return BOOL(0);
                    }
                }
            }
        }
    }
    BOOL(1)
}

fn find_spotify_window() -> Option<HWND> {
    unsafe {
        let mut result: Option<HWND> = None;
        let _ = EnumWindows(Some(enum_spotify_window), LPARAM(&mut result as *mut _ as isize));
        result
    }
}

fn get_spotify_ui_volume() -> Option<u32> {
    let hwnd = find_spotify_window()?;
    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);
        let automation: IUIAutomation = CoCreateInstance(&CUIAutomation, None, CLSCTX_INPROC_SERVER).ok()?;
        let elem: IUIAutomationElement = automation.ElementFromHandle(hwnd).ok()?;
        let cond = automation
            .CreatePropertyCondition(
                UIA_ControlTypePropertyId,
                &VARIANT::from(UIA_SliderControlTypeId.0 as i32),
            )
            .ok()?;
        let array = elem.FindAll(TreeScope_Descendants, &cond).ok()?;
        let count = array.Length().unwrap_or(0);
        for i in 0..count {
            if let Ok(item) = array.GetElement(i) {
                let name = item.CurrentName().unwrap_or_default().to_string();
                if name.to_lowercase().contains("volum") {
                    let pattern: IUIAutomationRangeValuePattern =
                        item.GetCurrentPatternAs(UIA_RangeValuePatternId).ok()?;
                    let val = pattern.CurrentValue().unwrap_or(0.0);
                    return Some((val * 100.0).round() as u32);
                }
            }
        }
    }
    None
}

fn force_set_foreground(hwnd: HWND) -> bool {
    unsafe {
        keybd_event(VK_MENU.0 as u8, 0, KEYBD_EVENT_FLAGS(0), 0);
        keybd_event(VK_MENU.0 as u8, 0, KEYEVENTF_KEYUP, 0);
        SetForegroundWindow(hwnd).as_bool()
    }
}

fn set_spotify_ui_volume(percent: u32) -> bool {
    let hwnd = match find_spotify_window() {
        Some(h) => h,
        None => return false,
    };

    let target_norm = (percent.min(100) as f64) / 100.0;

    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);
        let cur_vol = get_spotify_ui_volume().map(|v| (v as f64) / 100.0).unwrap_or(target_norm);
        let diff = target_norm - cur_vol;
        if diff.abs() < 0.05 {
            return true;
        }

        let is_up = diff > 0.0;
        let vk_key = if is_up { VK_UP } else { VK_DOWN };
        let steps = (diff.abs() / 0.10).round().max(1.0) as i32;

        let fg = GetForegroundWindow();
        let was_iconic = IsIconic(hwnd).as_bool();
        if was_iconic {
            let _ = ShowWindow(hwnd, SW_RESTORE);
        }

        force_set_foreground(hwnd);
        std::thread::sleep(std::time::Duration::from_millis(50));

        for _ in 0..steps {
            keybd_event(VK_CONTROL.0 as u8, 0, KEYBD_EVENT_FLAGS(0), 0);
            std::thread::sleep(std::time::Duration::from_millis(20));
            keybd_event(vk_key.0 as u8, 0, KEYBD_EVENT_FLAGS(0), 0);
            std::thread::sleep(std::time::Duration::from_millis(25));
            keybd_event(vk_key.0 as u8, 0, KEYEVENTF_KEYUP, 0);
            std::thread::sleep(std::time::Duration::from_millis(20));
            keybd_event(VK_CONTROL.0 as u8, 0, KEYEVENTF_KEYUP, 0);
            std::thread::sleep(std::time::Duration::from_millis(30));
        }

        if was_iconic {
            let _ = ShowWindow(hwnd, SW_MINIMIZE);
        }
        if fg.0 != std::ptr::null_mut() {
            let _ = force_set_foreground(fg);
        }

        true
    }
}

// ---------------------------------------------------------
// WASAPI AUDIO SESSION VOLUME (EDGE, CHROME, VLC, ETC.)
// ---------------------------------------------------------

pub fn get_process_name(pid: u32) -> String {
    if pid == 0 {
        return "System".to_string();
    }
    unsafe {
        if let Ok(handle) = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid) {
            let mut buf = [0u16; 512];
            let len = GetProcessImageFileNameW(handle, &mut buf);
            let _ = CloseHandle(handle);
            if len > 0 {
                let s = String::from_utf16_lossy(&buf[..len as usize]);
                return s.split('\\').last().unwrap_or("unknown").to_string();
            }
        }
    }
    "unknown".to_string()
}

fn matches_session_app(id_str: &str, proc_name: &str, disp_name: &str, filter: &str) -> bool {
    let filter_lower = filter.to_lowercase();
    if filter_lower.is_empty() {
        return false;
    }
    let id_lower = id_str.to_lowercase();
    let proc_lower = proc_name.to_lowercase();
    let disp_lower = disp_name.to_lowercase();

    if id_lower.contains(&filter_lower) || proc_lower.contains(&filter_lower) || disp_lower.contains(&filter_lower) {
        return true;
    }
    if filter_lower == "spotify" && (proc_lower.contains("spotify") || id_lower.contains("spotify")) {
        return true;
    }
    if (filter_lower == "msedge" || filter_lower == "edge") && (proc_lower.contains("msedge") || id_lower.contains("msedge")) {
        return true;
    }
    if filter_lower == "chrome" && (proc_lower.contains("chrome") || id_lower.contains("chrome")) {
        return true;
    }
    if filter_lower == "firefox" && (proc_lower.contains("firefox") || id_lower.contains("firefox")) {
        return true;
    }
    if filter_lower == "brave" && (proc_lower.contains("brave") || id_lower.contains("brave")) {
        return true;
    }
    if filter_lower == "vlc" && (proc_lower.contains("vlc") || id_lower.contains("vlc")) {
        return true;
    }
    false
}

/// Ambil volume khusus aplikasi media (Spotify / Edge / Chrome / Web) tanpa mengubah master volume laptop
pub fn get_app_volume(app_filter: Option<&str>) -> u32 {
    let target = app_filter.unwrap_or("").trim();
    let is_spotify = target.is_empty() || target.to_lowercase().contains("spotify");

    // 1. Jika Spotify, coba ambil dari UI Automation slider terlebih dahulu
    if is_spotify {
        if let Some(vol) = get_spotify_ui_volume() {
            return vol;
        }
    }

    // 2. Ambil dari WASAPI session (aktif di endpoint manapun)
    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);
        if let Ok(enumerator) = CoCreateInstance::<_, IMMDeviceEnumerator>(&MMDeviceEnumerator, None, CLSCTX_ALL) {
            if let Ok(endpoints) = enumerator.EnumAudioEndpoints(eRender, DEVICE_STATE_ACTIVE) {
                let dev_count = endpoints.GetCount().unwrap_or(0);
                let mut first_valid_vol = None;

                for d in 0..dev_count {
                    if let Ok(device) = endpoints.Item(d) {
                        if let Ok(session_manager) = device.Activate::<IAudioSessionManager2>(CLSCTX_ALL, None) {
                            if let Ok(session_enum) = session_manager.GetSessionEnumerator() {
                                let count = session_enum.GetCount().unwrap_or(0);

                                for i in 0..count {
                                    if let Ok(session) = session_enum.GetSession(i) {
                                        if let Ok(ctrl2) = session.cast::<IAudioSessionControl2>() {
                                            let id_str = ctrl2
                                                .GetSessionIdentifier()
                                                .ok()
                                                .and_then(|pwstr| pwstr.to_string().ok())
                                                .unwrap_or_default();
                                            let disp_name = ctrl2
                                                .GetDisplayName()
                                                .ok()
                                                .and_then(|pwstr| pwstr.to_string().ok())
                                                .unwrap_or_default();
                                            let pid = ctrl2.GetProcessId().unwrap_or(0);
                                            let proc_name = get_process_name(pid);

                                            if let Ok(vol_ctl) = session.cast::<ISimpleAudioVolume>() {
                                                let level = vol_ctl.GetMasterVolume().unwrap_or(1.0);
                                                let vol_percent = (level * 100.0).round() as u32;

                                                if !target.is_empty() && matches_session_app(&id_str, &proc_name, &disp_name, target) {
                                                    return vol_percent;
                                                }

                                                if first_valid_vol.is_none() && pid > 0 && !id_str.contains("audiodg") {
                                                    first_valid_vol = Some(vol_percent);
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                if let Some(vol) = first_valid_vol {
                    return vol;
                }
            }
        }
    }

    80
}

/// Atur volume khusus aplikasi media (Spotify / Edge / Chrome / Web) tanpa mengubah master volume laptop
pub fn set_app_volume(app_filter: Option<&str>, vol_percent: u32) -> bool {
    let target = app_filter.unwrap_or("").trim();
    let is_spotify = target.is_empty() || target.to_lowercase().contains("spotify");
    let mut any_set = false;

    // 1. Jika Spotify, set langsung ke UI Automation slider Spotify
    if is_spotify {
        if set_spotify_ui_volume(vol_percent) {
            any_set = true;
        }
    }

    // 2. Set ke WASAPI session (aktif di endpoint manapun)
    let scalar = (vol_percent.min(100) as f32) / 100.0;
    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);
        if let Ok(enumerator) = CoCreateInstance::<_, IMMDeviceEnumerator>(&MMDeviceEnumerator, None, CLSCTX_ALL) {
            if let Ok(endpoints) = enumerator.EnumAudioEndpoints(eRender, DEVICE_STATE_ACTIVE) {
                let dev_count = endpoints.GetCount().unwrap_or(0);

                for d in 0..dev_count {
                    if let Ok(device) = endpoints.Item(d) {
                        if let Ok(session_manager) = device.Activate::<IAudioSessionManager2>(CLSCTX_ALL, None) {
                            if let Ok(session_enum) = session_manager.GetSessionEnumerator() {
                                let count = session_enum.GetCount().unwrap_or(0);

                                for i in 0..count {
                                    if let Ok(session) = session_enum.GetSession(i) {
                                        if let Ok(ctrl2) = session.cast::<IAudioSessionControl2>() {
                                            let id_str = ctrl2
                                                .GetSessionIdentifier()
                                                .ok()
                                                .and_then(|pwstr| pwstr.to_string().ok())
                                                .unwrap_or_default();
                                            let disp_name = ctrl2
                                                .GetDisplayName()
                                                .ok()
                                                .and_then(|pwstr| pwstr.to_string().ok())
                                                .unwrap_or_default();
                                            let pid = ctrl2.GetProcessId().unwrap_or(0);
                                            let proc_name = get_process_name(pid);

                                            let is_target = if !target.is_empty() {
                                                matches_session_app(&id_str, &proc_name, &disp_name, target)
                                            } else {
                                                pid > 0 && !id_str.contains("audiodg")
                                            };

                                            if is_target {
                                                if let Ok(vol_ctl) = session.cast::<ISimpleAudioVolume>() {
                                                    let _ = vol_ctl.SetMasterVolume(scalar, std::ptr::null());
                                                    any_set = true;
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    any_set
}

/// Ambil status mute mikrofon laptop secara native
pub fn get_microphone_mute() -> bool {
    let (_, is_muted) = get_microphone_volume();
    is_muted
}

/// Ambil volume mikrofon default (0 - 100) dan status mute dari Windows Core Audio (eCapture)
pub fn get_microphone_volume() -> (u32, bool) {
    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);

        let enumerator: Result<IMMDeviceEnumerator, _> =
            CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL);

        if let Ok(enumerator) = enumerator {
            if let Ok(device) = enumerator.GetDefaultAudioEndpoint(eCapture, eMultimedia) {
                if let Ok(volume_endpoint) = device.Activate::<IAudioEndpointVolume>(CLSCTX_ALL, None) {
                    let level = volume_endpoint.GetMasterVolumeLevelScalar().unwrap_or(0.5);
                    let mute = volume_endpoint.GetMute().unwrap_or(false.into());
                    return ((level * 100.0).round() as u32, mute.as_bool());
                }
            }
        }
    }
    (50, false)
}

/// Atur volume mikrofon laptop (0 - 100)
pub fn set_microphone_volume(vol_percent: u32) -> bool {
    let scalar = (vol_percent.min(100) as f32) / 100.0;
    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);

        let enumerator: Result<IMMDeviceEnumerator, _> =
            CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL);

        if let Ok(enumerator) = enumerator {
            if let Ok(device) = enumerator.GetDefaultAudioEndpoint(eCapture, eMultimedia) {
                if let Ok(volume_endpoint) = device.Activate::<IAudioEndpointVolume>(CLSCTX_ALL, None) {
                    if vol_percent > 0 {
                        let _ = volume_endpoint.SetMute(false, std::ptr::null());
                    }
                    let res = volume_endpoint.SetMasterVolumeLevelScalar(scalar, std::ptr::null());
                    return res.is_ok();
                }
            }
        }
    }
    false
}

/// Toggle mute mikrofon laptop secara native
pub fn toggle_microphone_mute() -> bool {
    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);

        let enumerator: Result<IMMDeviceEnumerator, _> =
            CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL);

        if let Ok(enumerator) = enumerator {
            if let Ok(device) = enumerator.GetDefaultAudioEndpoint(eCapture, eMultimedia) {
                if let Ok(volume_endpoint) = device.Activate::<IAudioEndpointVolume>(CLSCTX_ALL, None) {
                    if let Ok(mute) = volume_endpoint.GetMute() {
                        let new_mute = !mute.as_bool();
                        let _ = volume_endpoint.SetMute(new_mute, std::ptr::null());
                        return new_mute;
                    }
                }
            }
        }
    }
    false
}
