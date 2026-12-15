//! Satu notch pada satu waktu, auto-start, dan proses pembantu yang ikut berhenti bersama notch.

use std::os::windows::io::AsRawHandle;
use std::sync::OnceLock;
use windows::core::{w, HSTRING, PCWSTR};
use windows::Win32::Foundation::{GetLastError, ERROR_ALREADY_EXISTS, HANDLE};
use windows::Win32::System::JobObjects::{
    AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation, SetInformationJobObject,
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
};
use windows::Win32::System::Registry::{RegSetKeyValueW, HKEY_CURRENT_USER, REG_SZ};
use windows::Win32::System::Threading::CreateMutexW;

const RUN_KEY: PCWSTR = w!("Software\\Microsoft\\Windows\\CurrentVersion\\Run");
const RUN_NAME: PCWSTR = w!("Windows Island");

/// true = belum ada notch lain yang berjalan. Versi pengembangan punya kunci sendiri supaya tidak saling menghalangi.
pub fn claim_single_instance() -> bool {
    let name = if cfg!(debug_assertions) { w!("Local\\WindowsIslandNotchDev") } else { w!("Local\\WindowsIslandNotch") };
    unsafe {
        // Handle sengaja tidak ditutup: mutex dilepas Windows saat proses ini berakhir.
        match CreateMutexW(None, false, name) {
            Ok(_) => GetLastError() != ERROR_ALREADY_EXISTS,
            Err(_) => true,
        }
    }
}

fn write_run_entry() -> bool {
    let Ok(exe) = std::env::current_exe() else { return false };
    let value = HSTRING::from(format!("\"{}\"", exe.to_string_lossy()));
    let bytes = (value.len() as u32 + 1) * 2; // termasuk penutup nol
    unsafe { RegSetKeyValueW(HKEY_CURRENT_USER, RUN_KEY, RUN_NAME, REG_SZ.0, Some(value.as_ptr() as *const _), bytes) }
        .is_ok()
}

/// Dipanggil saat notch dibuka: auto-start selalu diarahkan ke exe ini.
/// Exe pengembangan butuh server dev, jadi tidak pernah didaftarkan.
pub fn refresh_autostart() {
    if !cfg!(debug_assertions) {
        write_run_entry();
    }
}

/// Ikat proses pembantu ke notch: Windows menghentikannya saat notch berakhir, termasuk kalau notch crash.
pub fn stop_with_app(child: &std::process::Child) {
    static JOB: OnceLock<Option<isize>> = OnceLock::new();
    let job = JOB.get_or_init(|| unsafe {
        let job = CreateJobObjectW(None, PCWSTR::null()).ok()?;
        let mut info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            &info as *const _ as *const _,
            std::mem::size_of_val(&info) as u32,
        )
        .ok()?;
        Some(job.0 as isize)
    });
    if let Some(job) = job {
        let _ = unsafe { AssignProcessToJobObject(HANDLE(*job as *mut _), HANDLE(child.as_raw_handle())) };
    }
}
