use std::sync::atomic::{AtomicU32, AtomicU64, Ordering};
use std::sync::{Mutex, OnceLock};
use std::time::Instant;
use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter};

#[derive(Serialize, Deserialize, Debug, Clone)]
#[serde(rename_all = "camelCase")]
pub struct DiskStats {
    pub letter: String,
    pub label: String,
    pub used_gb: f32,
    pub free_gb: f32,
    pub total_gb: f32,
    pub percent: u8,
    pub exists: bool,
}

#[derive(Serialize, Deserialize, Debug, Clone)]
#[serde(rename_all = "camelCase")]
pub struct SystemStats {
    pub cpu_percent: u8,
    pub cpu_name: String,
    pub threads: u32,
    pub temp_c: Option<u32>,
    pub ram_used_gb: f32,
    pub ram_total_gb: f32,
    pub ram_percent: u8,
    pub download_kb: u32,
    pub upload_kb: u32,
    pub disk_c: DiskStats,
    pub disk_d: DiskStats,
}

#[cfg(target_os = "windows")]
#[repr(C)]
#[derive(Default, Copy, Clone)]
struct FileTime {
    dw_low_date_time: u32,
    dw_high_date_time: u32,
}

impl FileTime {
    fn to_u64(&self) -> u64 {
        ((self.dw_high_date_time as u64) << 32) | (self.dw_low_date_time as u64)
    }
}

#[cfg(target_os = "windows")]
#[repr(C)]
struct MemoryStatusEx {
    dw_length: u32,
    dw_memory_load: u32,
    ull_total_phys: u64,
    ull_avail_phys: u64,
    ull_total_page_file: u64,
    ull_avail_page_file: u64,
    ull_total_virtual: u64,
    ull_avail_virtual: u64,
    ull_avail_extended_virtual: u64,
}

#[cfg(target_os = "windows")]
#[link(name = "kernel32")]
extern "system" {
    fn GetSystemTimes(
        lp_idle_time: *mut FileTime,
        lp_kernel_time: *mut FileTime,
        lp_user_time: *mut FileTime,
    ) -> i32;

    fn GlobalMemoryStatusEx(lp_buffer: *mut MemoryStatusEx) -> i32;

    fn GetDiskFreeSpaceExW(
        lp_directory_name: *const u16,
        lp_free_bytes_available_to_caller: *mut u64,
        lp_total_number_of_bytes: *mut u64,
        lp_total_number_of_free_bytes: *mut u64,
    ) -> i32;

    fn GetVolumeInformationW(
        lp_root_path_name: *const u16,
        lp_volume_name_buffer: *mut u16,
        n_volume_name_size: u32,
        lp_volume_serial_number: *mut u32,
        lp_maximum_component_length: *mut u32,
        lp_file_system_flags: *mut u32,
        lp_file_system_name_buffer: *mut u16,
        n_file_system_name_size: u32,
    ) -> i32;
}

#[cfg(target_os = "windows")]
#[link(name = "advapi32")]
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

    fn RegCloseKey(h_key: isize) -> i32;
}

// Global cached states for delta calculations
static MONOTONIC_EPOCH: OnceLock<Instant> = OnceLock::new();

fn monotonic_ms() -> u64 {
    MONOTONIC_EPOCH.get_or_init(Instant::now).elapsed().as_millis() as u64 + 1
}

static PREV_IDLE: AtomicU64 = AtomicU64::new(0);
static PREV_KERNEL: AtomicU64 = AtomicU64::new(0);
static PREV_USER: AtomicU64 = AtomicU64::new(0);
static LAST_CPU_PCT: AtomicU32 = AtomicU32::new(10);

struct NetState {
    prev_in: u64,
    prev_out: u64,
    last_check_ms: u64,
    last_down_kb: u32,
    last_up_kb: u32,
}

static NET_STATE: Mutex<NetState> = Mutex::new(NetState {
    prev_in: 0,
    prev_out: 0,
    last_check_ms: 0,
    last_down_kb: 0,
    last_up_kb: 0,
});

static CACHED_TEMP: AtomicU32 = AtomicU32::new(0);
static LAST_TEMP_CHECK_MS: AtomicU64 = AtomicU64::new(0);

/// Ambil CPU % secara native via GetSystemTimes
pub fn get_cpu_usage() -> u8 {
    #[cfg(target_os = "windows")]
    unsafe {
        let mut idle = FileTime::default();
        let mut kernel = FileTime::default();
        let mut user = FileTime::default();

        if GetSystemTimes(&mut idle, &mut kernel, &mut user) != 0 {
            let cur_idle = idle.to_u64();
            let cur_kernel = kernel.to_u64();
            let cur_user = user.to_u64();

            let prev_idle = PREV_IDLE.swap(cur_idle, Ordering::SeqCst);
            let prev_kernel = PREV_KERNEL.swap(cur_kernel, Ordering::SeqCst);
            let prev_user = PREV_USER.swap(cur_user, Ordering::SeqCst);

            if prev_idle > 0 && prev_kernel > 0 && prev_user > 0 {
                let delta_idle = cur_idle.saturating_sub(prev_idle);
                let delta_kernel = cur_kernel.saturating_sub(prev_kernel);
                let delta_user = cur_user.saturating_sub(prev_user);
                let total_delta = delta_kernel + delta_user;

                if total_delta > 0 && total_delta >= delta_idle {
                    let busy = total_delta - delta_idle;
                    let pct = ((busy as f64 / total_delta as f64) * 100.0).round().clamp(0.0, 100.0) as u8;
                    LAST_CPU_PCT.store(pct as u32, Ordering::SeqCst);
                    return pct;
                }
            }
        }
    }
    LAST_CPU_PCT.load(Ordering::SeqCst) as u8
}

/// Ambil RAM Usage secara native via GlobalMemoryStatusEx
pub fn get_ram_usage() -> (f32, f32, u8) {
    #[cfg(target_os = "windows")]
    unsafe {
        let mut mem: MemoryStatusEx = std::mem::zeroed();
        mem.dw_length = std::mem::size_of::<MemoryStatusEx>() as u32;

        if GlobalMemoryStatusEx(&mut mem) != 0 {
            let total_gb = (mem.ull_total_phys as f64 / (1024.0 * 1024.0 * 1024.0)) as f32;
            let free_gb = (mem.ull_avail_phys as f64 / (1024.0 * 1024.0 * 1024.0)) as f32;
            let used_gb = (total_gb - free_gb).max(0.0);
            let pct = mem.dw_memory_load.min(100) as u8;
            return (used_gb, total_gb, pct);
        }
    }
    (8.0, 16.0, 50)
}

/// Ambil volume label & kapasitas Disk via GetDiskFreeSpaceExW & GetVolumeInformationW
pub fn get_disk_usage(drive: &str) -> DiskStats {
    let wide_path: Vec<u16> = drive.encode_utf16().chain(std::iter::once(0)).collect();
    let mut free_bytes_avail: u64 = 0;
    let mut total_bytes: u64 = 0;
    let mut total_free_bytes: u64 = 0;

    #[cfg(target_os = "windows")]
    unsafe {
        let ok = GetDiskFreeSpaceExW(
            wide_path.as_ptr(),
            &mut free_bytes_avail,
            &mut total_bytes,
            &mut total_free_bytes,
        );

        if ok != 0 && total_bytes > 0 {
            let mut label_buf = [0u16; 261];
            let mut serial = 0u32;
            let mut max_len = 0u32;
            let mut flags = 0u32;
            let mut fs_buf = [0u16; 261];

            let _ = GetVolumeInformationW(
                wide_path.as_ptr(),
                label_buf.as_mut_ptr(),
                label_buf.len() as u32,
                &mut serial,
                &mut max_len,
                &mut flags,
                fs_buf.as_mut_ptr(),
                fs_buf.len() as u32,
            );

            let label_len = label_buf.iter().position(|&c| c == 0).unwrap_or(0);
            let raw_label = String::from_utf16_lossy(&label_buf[..label_len]).trim().to_string();
            let label = if raw_label.is_empty() {
                if drive.starts_with('C') { "Windows SSD".to_string() } else { "Data".to_string() }
            } else {
                raw_label
            };

            let total_gb = (total_bytes as f64 / (1024.0 * 1024.0 * 1024.0)) as f32;
            let free_gb = (total_free_bytes as f64 / (1024.0 * 1024.0 * 1024.0)) as f32;
            let used_gb = (total_gb - free_gb).max(0.0);
            let percent = ((used_gb as f64 / total_gb as f64) * 100.0).round().clamp(0.0, 100.0) as u8;

            return DiskStats {
                letter: drive.trim_end_matches('\\').to_string(),
                label,
                used_gb: (used_gb * 10.0).round() / 10.0,
                free_gb: (free_gb * 10.0).round() / 10.0,
                total_gb: (total_gb * 10.0).round() / 10.0,
                percent,
                exists: true,
            };
        }
    }

    DiskStats {
        letter: drive.trim_end_matches('\\').to_string(),
        label: "".to_string(),
        used_gb: 0.0,
        free_gb: 0.0,
        total_gb: 0.0,
        percent: 0,
        exists: false,
    }
}

/// Ambil total Network In & Out Octets via GetIfTable2 resmi Windows SDK
/// Hanya menghitung adapter jaringan aktif non-filter agar tidak terhitung ganda oleh NDIS filter driver
pub fn get_network_octets() -> (u64, u64) {
    #[cfg(target_os = "windows")]
    unsafe {
        use windows::Win32::NetworkManagement::IpHelper::{GetIfTable2, FreeMibTable, MIB_IF_TABLE2};

        let mut p_table: *mut MIB_IF_TABLE2 = std::ptr::null_mut();
        if GetIfTable2(&mut p_table).is_ok() && !p_table.is_null() {
            let table = &*p_table;
            let num = table.NumEntries as usize;
            let rows_ptr = table.Table.as_ptr();

            let mut hw_in: u64 = 0;
            let mut hw_out: u64 = 0;
            let mut hw_count: usize = 0;

            let mut fallback_in: u64 = 0;
            let mut fallback_out: u64 = 0;

            for i in 0..num {
                let row = &*rows_ptr.add(i);
                // Type 24 = Software Loopback, Type 131 = Tunnel
                if row.Type == 24 || row.Type == 131 {
                    continue;
                }
                // Hanya interface aktif (IfOperStatusUp == 1)
                if row.OperStatus.0 != 1 {
                    continue;
                }

                let flags = row.InterfaceAndOperStatusFlags._bitfield;
                let is_hardware = (flags & 0x01) != 0;
                let is_filter = (flags & 0x02) != 0;

                // Abaikan NDIS Lightweight Filter (QoS, WFP, dll.) yang menduplikasi counter adapter fisik
                if is_filter {
                    continue;
                }

                if is_hardware {
                    hw_in = hw_in.saturating_add(row.InOctets);
                    hw_out = hw_out.saturating_add(row.OutOctets);
                    hw_count += 1;
                } else {
                    fallback_in = fallback_in.saturating_add(row.InOctets);
                    fallback_out = fallback_out.saturating_add(row.OutOctets);
                }
            }

            FreeMibTable(p_table as _);
            if hw_count > 0 {
                return (hw_in, hw_out);
            }
            return (fallback_in, fallback_out);
        }
    }
    (0, 0)
}

/// Hitung kecepatan Download & Upload (KB/s) secara akurat menggunakan monotonic clock
pub fn get_network_speeds() -> (u32, u32) {
    let now_ms = monotonic_ms();
    let mut state = match NET_STATE.lock() {
        Ok(guard) => guard,
        Err(poisoned) => poisoned.into_inner(),
    };

    // Jika dipanggil berdekatan (< 250ms, mis. UI fetch + background poller), kembalikan cache tanpa merusak baseline
    if state.last_check_ms > 0 && now_ms.saturating_sub(state.last_check_ms) < 250 {
        return (state.last_down_kb, state.last_up_kb);
    }

    let (total_in, total_out) = get_network_octets();

    if state.last_check_ms > 0 && now_ms > state.last_check_ms {
        let elapsed_sec = (now_ms - state.last_check_ms) as f64 / 1000.0;
        if elapsed_sec >= 0.25 && elapsed_sec <= 15.0 {
            let delta_in = total_in.saturating_sub(state.prev_in);
            let delta_out = total_out.saturating_sub(state.prev_out);

            let down_kb = ((delta_in as f64 / 1024.0) / elapsed_sec).round() as u32;
            let up_kb = ((delta_out as f64 / 1024.0) / elapsed_sec).round() as u32;

            state.last_down_kb = down_kb;
            state.last_up_kb = up_kb;
        }
    }

    state.prev_in = total_in;
    state.prev_out = total_out;
    state.last_check_ms = now_ms;

    (state.last_down_kb, state.last_up_kb)
}

/// Ambil nama CPU & Threads secara native langsung dari Registry HKLM dalam microsecond
pub fn get_cpu_info() -> (String, u32) {
    let threads = std::thread::available_parallelism()
        .map(|n| n.get() as u32)
        .unwrap_or(20);

    let mut cpu_name = "13th Gen Intel(R) Core(TM) i7-13650HX".to_string();

    #[cfg(target_os = "windows")]
    unsafe {
        let hklm: isize = -2147483646; // HKEY_LOCAL_MACHINE (0x80000002)
        let sub_key: Vec<u16> = "HARDWARE\\DESCRIPTION\\System\\CentralProcessor\\0"
            .encode_utf16()
            .chain(std::iter::once(0))
            .collect();
        let val_name: Vec<u16> = "ProcessorNameString"
            .encode_utf16()
            .chain(std::iter::once(0))
            .collect();

        let mut h_key: isize = 0;
        if RegOpenKeyExW(hklm, sub_key.as_ptr(), 0, 0x20019, &mut h_key) == 0 {
            let mut val_type: u32 = 0;
            let mut buf = [0u8; 256];
            let mut buf_len: u32 = buf.len() as u32;

            if RegQueryValueExW(
                h_key,
                val_name.as_ptr(),
                std::ptr::null_mut(),
                &mut val_type,
                buf.as_mut_ptr(),
                &mut buf_len,
            ) == 0 && buf_len > 1 {
                let u16_slice = std::slice::from_raw_parts(
                    buf.as_ptr() as *const u16,
                    (buf_len / 2) as usize,
                );
                let end = u16_slice.iter().position(|&c| c == 0).unwrap_or(u16_slice.len());
                let parsed = String::from_utf16_lossy(&u16_slice[..end]).trim().to_string();
                if !parsed.is_empty() {
                    cpu_name = parsed;
                }
            }
            let _ = RegCloseKey(h_key);
        }
    }

    (cpu_name, threads)
}

/// Baca suhu zona termal (°C) langsung dari penghitung kinerja Windows, tanpa PowerShell.
/// None = laptop ini tidak memberi angka yang masuk akal untuk CPU (banyak yang hanya mengirim nilai tetap).
fn read_thermal_zone_c() -> Option<u32> {
    use windows::core::w;
    use windows::Win32::System::Performance::{
        PdhAddEnglishCounterW, PdhCloseQuery, PdhCollectQueryData, PdhGetFormattedCounterArrayW, PdhOpenQueryW,
        PDH_FMT_COUNTERVALUE_ITEM_W, PDH_FMT_LONG,
    };

    unsafe {
        let mut query = 0isize;
        if PdhOpenQueryW(None, 0, &mut query) != 0 {
            return None;
        }
        let mut hottest: Option<i32> = None;
        let mut counter = 0isize;
        if PdhAddEnglishCounterW(query, w!("\\Thermal Zone Information(*)\\Temperature"), 0, &mut counter) == 0
            && PdhCollectQueryData(query) == 0
        {
            let (mut size, mut count) = (0u32, 0u32);
            PdhGetFormattedCounterArrayW(counter, PDH_FMT_LONG, &mut size, &mut count, None);
            if size > 0 {
                // Buffer u64 supaya sejajar dengan struct; Windows menaruh nama zona di belakangnya.
                let mut buffer = vec![0u64; (size as usize).div_ceil(8)];
                let items = buffer.as_mut_ptr() as *mut PDH_FMT_COUNTERVALUE_ITEM_W;
                if PdhGetFormattedCounterArrayW(counter, PDH_FMT_LONG, &mut size, &mut count, Some(items)) == 0 {
                    for item in std::slice::from_raw_parts(items, count as usize) {
                        if item.FmtValue.CStatus == 0 {
                            hottest = hottest.max(Some(item.FmtValue.Anonymous.longValue - 273));
                        }
                    }
                }
            }
        }
        PdhCloseQuery(query);
        hottest.filter(|c| (35..=115).contains(c)).map(|c| c as u32)
    }
}

/// Suhu CPU terakhir; sensor dibaca ulang tiap 8 detik. 0 di cache = tidak tersedia.
pub fn get_cpu_temperature() -> Option<u32> {
    let now_ms = monotonic_ms();
    let prev_ms = LAST_TEMP_CHECK_MS.load(Ordering::SeqCst);
    if prev_ms == 0 || now_ms.saturating_sub(prev_ms) > 8000 {
        LAST_TEMP_CHECK_MS.store(now_ms, Ordering::SeqCst);
        CACHED_TEMP.store(read_thermal_zone_c().unwrap_or(0), Ordering::SeqCst);
    }
    Some(CACHED_TEMP.load(Ordering::SeqCst)).filter(|c| *c > 0)
}

static CACHED_CPU_NAME: std::sync::OnceLock<(String, u32)> = std::sync::OnceLock::new();

/// Ambil seluruh statistik sistem laptop secara live dan real-time
pub fn get_live_system_stats() -> SystemStats {
    let cpu_percent = get_cpu_usage();
    let (ram_used_gb, ram_total_gb, ram_percent) = get_ram_usage();
    let (download_kb, upload_kb) = get_network_speeds();
    let temp_c = get_cpu_temperature();

    let (cpu_name, threads) = CACHED_CPU_NAME.get_or_init(|| get_cpu_info()).clone();

    let disk_c = get_disk_usage("C:\\");
    let disk_d = get_disk_usage("D:\\");

    SystemStats {
        cpu_percent,
        cpu_name,
        threads,
        temp_c,
        ram_used_gb: (ram_used_gb * 10.0).round() / 10.0,
        ram_total_gb: (ram_total_gb * 10.0).round() / 10.0,
        ram_percent,
        download_kb,
        upload_kb,
        disk_c,
        disk_d,
    }
}

/// Jalankan background monitor untuk memancarkan event `system-update` berkala
pub fn start_system_monitor(app: AppHandle) {
    std::thread::spawn(move || {
        // Pemanasan awal agar pembacaan delta pertama valid
        let _ = get_live_system_stats();
        loop {
            std::thread::sleep(std::time::Duration::from_millis(1500));
            let stats = get_live_system_stats();
            let _ = app.emit("system-update", &stats);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn suhu_hanya_angka_yang_masuk_akal() {
        let temp = read_thermal_zone_c();
        println!("SUHU: {temp:?}");
        assert!(temp.map_or(true, |c| (35..=115).contains(&c)));
    }
}
