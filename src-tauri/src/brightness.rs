use std::os::windows::process::CommandExt;
use std::process::Command;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};

const CREATE_NO_WINDOW: u32 = 0x08000000;
static CACHED_BRIGHTNESS: AtomicU32 = AtomicU32::new(60);
static BRIGHTNESS_SEEDED: AtomicBool = AtomicBool::new(false);

/// Ambil nilai kecerahan dari cache secara instan (tanpa spawn PowerShell)
pub fn get_cached_brightness() -> u32 {
    CACHED_BRIGHTNESS.load(Ordering::Relaxed)
}

/// Sinkronkan cache kecerahan dari event WMI
pub fn update_cached_brightness(val: u32) {
    CACHED_BRIGHTNESS.store(val.min(100), Ordering::Relaxed);
    BRIGHTNESS_SEEDED.store(true, Ordering::Relaxed);
}

/// Ambil kecerahan secara cepat: pakai cache WMI real-time jika sudah tersedia (0ms)
pub fn get_brightness_fast() -> u32 {
    if BRIGHTNESS_SEEDED.load(Ordering::Relaxed) {
        return CACHED_BRIGHTNESS.load(Ordering::Relaxed);
    }
    get_brightness()
}

/// Ambil tingkat kecerahan layar laptop saat ini (0 - 100)
pub fn get_brightness() -> u32 {
    let output = Command::new("powershell")
        .args([
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "(Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness -ErrorAction SilentlyContinue).CurrentBrightness",
        ])
        .creation_flags(CREATE_NO_WINDOW)
        .output();

    if let Ok(out) = output {
        let text = String::from_utf8_lossy(&out.stdout).trim().to_string();
        if let Ok(val) = text.parse::<u32>() {
            CACHED_BRIGHTNESS.store(val, Ordering::Relaxed);
            BRIGHTNESS_SEEDED.store(true, Ordering::Relaxed);
            return val;
        }
    }

    CACHED_BRIGHTNESS.load(Ordering::Relaxed)
}

/// Atur kecerahan layar laptop secara native (0 - 100)
pub fn set_brightness(level: u32) -> bool {
    let clamped = level.min(100);
    CACHED_BRIGHTNESS.store(clamped, Ordering::Relaxed);
    BRIGHTNESS_SEEDED.store(true, Ordering::Relaxed);

    std::thread::spawn(move || {
        let cmd = format!(
            "(Get-WmiObject -Namespace root/wmi -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {})",
            clamped
        );
        let _ = Command::new("powershell")
            .args(["-NoProfile", "-NonInteractive", "-Command", &cmd])
            .creation_flags(CREATE_NO_WINDOW)
            .output();
    });

    true
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_brightness() {
        let b = get_brightness();
        println!("BRIGHTNESS: {}%", b);
        assert!(b <= 100);
    }
}
