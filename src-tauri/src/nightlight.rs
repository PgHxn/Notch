use std::sync::atomic::{AtomicBool, Ordering};

static NIGHT_LIGHT_ACTIVE: AtomicBool = AtomicBool::new(false);

#[repr(C)]
struct Ramp {
    red: [u16; 256],
    green: [u16; 256],
    blue: [u16; 256],
}

/// Status apakah Pelindung Mata (Filter Cahaya Biru / Layar Kuning) sedang aktif
pub fn get_night_light_state() -> bool {
    NIGHT_LIGHT_ACTIVE.load(Ordering::SeqCst)
}

/// Atur Pelindung Mata: mereduksi emisi cahaya biru dan membuat layar berwarna hangat/kuning nyaman
pub fn set_night_light(enabled: bool) -> bool {
    #[cfg(target_os = "windows")]
    unsafe {
        #[link(name = "user32")]
        extern "system" {
            fn GetDC(hWnd: *mut std::ffi::c_void) -> *mut std::ffi::c_void;
            fn ReleaseDC(hWnd: *mut std::ffi::c_void, hDC: *mut std::ffi::c_void) -> i32;
        }

        #[link(name = "gdi32")]
        extern "system" {
            fn SetDeviceGammaRamp(hDC: *mut std::ffi::c_void, lpRamp: *const Ramp) -> i32;
        }

        let hdc = GetDC(std::ptr::null_mut());
        if !hdc.is_null() {
            let mut ramp = Ramp {
                red: [0; 256],
                green: [0; 256],
                blue: [0; 256],
            };

            for i in 0..256 {
                let base = (i as u32 * 257) as u32;
                if enabled {
                    // Filter spektrum cahaya biru:
                    // Merah 100%, Hijau 88%, Biru 56% -> tampilan hangat/kekuningan lembut (Eye Comfort)
                    ramp.red[i] = base.min(65535) as u16;
                    ramp.green[i] = ((base * 88) / 100).min(65535) as u16;
                    ramp.blue[i] = ((base * 56) / 100).min(65535) as u16;
                } else {
                    // Normal standar (6500K)
                    ramp.red[i] = base.min(65535) as u16;
                    ramp.green[i] = base.min(65535) as u16;
                    ramp.blue[i] = base.min(65535) as u16;
                }
            }

            let ok = SetDeviceGammaRamp(hdc, &ramp) != 0;
            ReleaseDC(std::ptr::null_mut(), hdc);
            NIGHT_LIGHT_ACTIVE.store(enabled, Ordering::SeqCst);
            return ok;
        }
    }
    false
}

/// Toggle Pelindung Mata (Eye Comfort Shield)
pub fn toggle_night_light() -> bool {
    let next = !get_night_light_state();
    let _ = set_night_light(next);
    next
}
