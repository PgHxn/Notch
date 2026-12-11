use std::collections::HashMap;
use std::os::windows::process::CommandExt;
use std::process::Command;
use std::time::{Duration, SystemTime, UNIX_EPOCH};
use serde::{Deserialize, Serialize};

const CREATE_NO_WINDOW: u32 = 0x08000000;

#[derive(Serialize, Deserialize, Debug, Clone)]
#[serde(rename_all = "camelCase")]
pub struct WifiInfo {
    pub enabled: bool,
    pub connected: bool,
    pub ssid: String,
    pub signal: u8,
}

#[derive(Serialize, Deserialize, Debug, Clone)]
#[serde(rename_all = "camelCase")]
pub struct WifiNetworkItem {
    pub ssid: String,
    pub signal: u8,
    pub auth: String,
    pub is_connected: bool,
    pub is_saved: bool,
    #[serde(default)]
    pub is_available: bool,
}

#[derive(Serialize, Deserialize, Debug, Clone)]
#[serde(rename_all = "camelCase")]
pub struct BluetoothDeviceItem {
    pub name: String,
    pub id: String,
    pub connected: bool,
    #[serde(default)]
    pub available: bool,
    #[serde(default = "default_true")]
    pub paired: bool,
}

fn default_true() -> bool {
    true
}

#[derive(Serialize, Deserialize, Debug, Clone)]
#[serde(rename_all = "camelCase")]
pub struct BluetoothInfo {
    pub enabled: bool,
    pub connected_device: Option<String>,
    #[serde(default)]
    pub devices: Vec<BluetoothDeviceItem>,
}

/// Trigger scan Wi-Fi native via Win32 WLAN API agar daftar jaringan sekitar segar (bukan cache lama)
#[cfg(target_os = "windows")]
fn trigger_wlan_scan() {
    use windows::Win32::Foundation::HANDLE;
    use windows::Win32::NetworkManagement::WiFi::{
        WlanCloseHandle, WlanEnumInterfaces, WlanFreeMemory, WlanOpenHandle, WlanScan,
        WLAN_INTERFACE_INFO_LIST,
    };

    unsafe {
        let mut negotiated_version = 0u32;
        let mut client_handle = HANDLE::default();
        if WlanOpenHandle(2, None, &mut negotiated_version, &mut client_handle) != 0 {
            return;
        }

        let mut list_ptr: *mut WLAN_INTERFACE_INFO_LIST = std::ptr::null_mut();
        if WlanEnumInterfaces(client_handle, None, &mut list_ptr) == 0 && !list_ptr.is_null() {
            let count = (*list_ptr).dwNumberOfItems as usize;
            let first_ptr = (*list_ptr).InterfaceInfo.as_ptr();
            let mut scanned = false;
            for i in 0..count {
                let info = &*first_ptr.add(i);
                if WlanScan(client_handle, &info.InterfaceGuid, None, None, None) == 0 {
                    scanned = true;
                }
            }
            WlanFreeMemory(list_ptr as *const std::ffi::c_void);
            let _ = WlanCloseHandle(client_handle, None);
            if scanned {
                std::thread::sleep(Duration::from_millis(950));
            }
            return;
        }

        let _ = WlanCloseHandle(client_handle, None);
    }
}

#[cfg(not(target_os = "windows"))]
fn trigger_wlan_scan() {}

/// Ambil status koneksi Wi-Fi saat ini (SSID, Signal, Connected)
pub fn get_wifi_info() -> WifiInfo {
    let output = Command::new("netsh")
        .args(["wlan", "show", "interfaces"])
        .creation_flags(CREATE_NO_WINDOW)
        .output();

    let mut connected = false;
    let mut ssid = String::new();
    let mut signal: u8 = 0;
    let mut enabled = false;

    if let Ok(out) = output {
        let text = String::from_utf8_lossy(&out.stdout);
        for line in text.lines() {
            let trimmed = line.trim();
            if trimmed.starts_with("State") {
                let parts: Vec<&str> = trimmed.split(':').collect();
                if parts.len() >= 2 {
                    let st = parts[1].trim().to_lowercase();
                    if st.contains("connected") {
                        connected = true;
                        enabled = true;
                    } else if st.contains("disconnected") {
                        enabled = true;
                    }
                }
            } else if trimmed.starts_with("SSID") && !trimmed.starts_with("SSID 1") {
                let parts: Vec<&str> = trimmed.split(':').collect();
                if parts.len() >= 2 {
                    ssid = parts[1..].join(":").trim().to_string();
                }
            } else if trimmed.starts_with("Signal") {
                let parts: Vec<&str> = trimmed.split(':').collect();
                if parts.len() >= 2 {
                    let sig_str = parts[1].trim().trim_end_matches('%').trim();
                    signal = sig_str.parse::<u8>().unwrap_or(0);
                }
            }
        }
    }

    // Jika interface tidak ada atau disable, cek via WinRT Radio
    if ssid.is_empty() && !connected {
        let radio_check = Command::new("powershell")
            .args([
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Add-Type -AssemblyName System.Runtime.WindowsRuntime; $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]; Function Await($WinRtTask, $ResultType) { $asTask = $asTaskGeneric.MakeGenericMethod($ResultType); $netTask = $asTask.Invoke($null, @($WinRtTask)); $netTask.Wait(1500) | Out-Null; $netTask.Result }; [Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null; $radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]); ($radios | Where-Object { $_.Kind -eq 'WiFi' }).State -eq 'On'",
            ])
            .creation_flags(CREATE_NO_WINDOW)
            .output();

        if let Ok(rc) = radio_check {
            let res = String::from_utf8_lossy(&rc.stdout).trim().to_string();
            enabled = res.eq_ignore_ascii_case("true");
        }
    }

    WifiInfo {
        enabled,
        connected,
        ssid,
        signal,
    }
}

/// Ambil daftar jaringan Wi-Fi sekitar yang tersedia sekarang (isAvailable=true)
/// serta profil tersimpan di luar jangkauan (isAvailable=false, isSaved=true)
pub fn get_wifi_networks(trigger_scan: bool) -> Vec<WifiNetworkItem> {
    if trigger_scan {
        trigger_wlan_scan();
    }

    let current_info = get_wifi_info();

    // 1. Ambil profil tersimpan
    let mut saved_profiles: Vec<String> = Vec::new();
    if let Ok(out) = Command::new("netsh")
        .args(["wlan", "show", "profiles"])
        .creation_flags(CREATE_NO_WINDOW)
        .output()
    {
        let text = String::from_utf8_lossy(&out.stdout);
        for line in text.lines() {
            let trimmed = line.trim();
            if trimmed.contains("All User Profile") {
                let parts: Vec<&str> = trimmed.split(':').collect();
                if parts.len() >= 2 {
                    let p = parts[1..].join(":").trim().to_string();
                    if !p.is_empty() && !saved_profiles.contains(&p) {
                        saved_profiles.push(p);
                    }
                }
            }
        }
    }

    // 2. Ambil jaringan yang sedang terdeteksi / tersedia sekarang (dedup & ambil sinyal terkuat per SSID)
    let mut available_map: HashMap<String, WifiNetworkItem> = HashMap::new();
    if let Ok(out) = Command::new("netsh")
        .args(["wlan", "show", "networks", "mode=bssid"])
        .creation_flags(CREATE_NO_WINDOW)
        .output()
    {
        let text = String::from_utf8_lossy(&out.stdout);
        let mut cur_ssid = String::new();
        let mut cur_auth = "WPA2".to_string();
        let mut cur_signal: u8 = 0;

        let commit_entry = |map: &mut HashMap<String, WifiNetworkItem>,
                            ssid: &str,
                            auth: &str,
                            sig: u8| {
            if ssid.is_empty() {
                return;
            }
            let effective_sig = if sig > 0 { sig } else { 60 };
            let is_conn = current_info.connected && current_info.ssid == ssid;
            let is_saved = saved_profiles.iter().any(|p| p == ssid);

            map.entry(ssid.to_string())
                .and_modify(|existing| {
                    if effective_sig > existing.signal {
                        existing.signal = effective_sig;
                    }
                    existing.is_connected = existing.is_connected || is_conn;
                    existing.is_saved = existing.is_saved || is_saved;
                    existing.is_available = true;
                })
                .or_insert_with(|| WifiNetworkItem {
                    ssid: ssid.to_string(),
                    signal: effective_sig,
                    auth: auth.to_string(),
                    is_connected: is_conn,
                    is_saved,
                    is_available: true,
                });
        };

        for line in text.lines() {
            let trimmed = line.trim();
            if trimmed.starts_with("SSID ") && trimmed.contains(':') {
                commit_entry(&mut available_map, &cur_ssid, &cur_auth, cur_signal);
                let parts: Vec<&str> = trimmed.split(':').collect();
                cur_ssid = if parts.len() >= 2 {
                    parts[1..].join(":").trim().to_string()
                } else {
                    String::new()
                };
                cur_signal = 0;
                cur_auth = "WPA2".to_string();
            } else if trimmed.starts_with("Authentication") {
                let parts: Vec<&str> = trimmed.split(':').collect();
                if parts.len() >= 2 {
                    cur_auth = parts[1].trim().to_string();
                }
            } else if trimmed.starts_with("Signal") {
                let parts: Vec<&str> = trimmed.split(':').collect();
                if parts.len() >= 2 {
                    let s_str = parts[1].trim().trim_end_matches('%').trim();
                    if let Ok(s) = s_str.parse::<u8>() {
                        if s > cur_signal {
                            cur_signal = s;
                        }
                    }
                }
            }
        }

        commit_entry(&mut available_map, &cur_ssid, &cur_auth, cur_signal);
    }

    // Pastikan jaringan yang sedang terhubung selalu tercatat sebagai available
    if current_info.connected && !current_info.ssid.is_empty() {
        available_map
            .entry(current_info.ssid.clone())
            .and_modify(|n| {
                n.is_connected = true;
                n.is_available = true;
                n.is_saved = true;
                if current_info.signal > 0 {
                    n.signal = current_info.signal;
                }
            })
            .or_insert_with(|| WifiNetworkItem {
                ssid: current_info.ssid.clone(),
                signal: current_info.signal,
                auth: "WPA2".to_string(),
                is_connected: true,
                is_saved: true,
                is_available: true,
            });
    }

    // Urutkan jaringan tersedia: terhubung paling atas -> tersimpan dulu -> sinyal terkuat
    let mut networks: Vec<WifiNetworkItem> = available_map.into_values().collect();
    networks.sort_by(|a, b| {
        b.is_connected
            .cmp(&a.is_connected)
            .then_with(|| b.is_saved.cmp(&a.is_saved))
            .then_with(|| b.signal.cmp(&a.signal))
            .then_with(|| a.ssid.to_lowercase().cmp(&b.ssid.to_lowercase()))
    });

    // 3. Tambahkan profil tersimpan yang sedang di luar jangkauan (is_available = false)
    for profile in saved_profiles {
        if !networks.iter().any(|n| n.ssid == profile) {
            networks.push(WifiNetworkItem {
                ssid: profile,
                signal: 0,
                auth: "Tersimpan".to_string(),
                is_connected: false,
                is_saved: true,
                is_available: false,
            });
        }
    }

    networks
}

/// Atur hidup/mati Wi-Fi
pub fn set_wifi_enabled(enabled: bool) -> bool {
    let script = format!(
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime;\
         $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{ $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' }})[0];\
         Function Await($WinRtTask, $ResultType) {{ $asTask = $asTaskGeneric.MakeGenericMethod($ResultType); $netTask = $asTask.Invoke($null, @($WinRtTask)); $netTask.Wait(3000) | Out-Null; $netTask.Result }};\
         [Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null;\
         $radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]);\
         $wifi = $radios | Where-Object {{ $_.Kind -eq 'WiFi' }};\
         if ($wifi) {{\
             $target = if ({}) {{ [Windows.Devices.Radios.RadioState]::On }} else {{ [Windows.Devices.Radios.RadioState]::Off }};\
             Await ($wifi.SetStateAsync($target)) ([Windows.Devices.Radios.RadioAccessStatus]);\
         }}",
        if enabled { "$true" } else { "$false" }
    );

    let _ = Command::new("powershell")
        .args(["-NoProfile", "-NonInteractive", "-Command", &script])
        .creation_flags(CREATE_NO_WINDOW)
        .spawn();

    true
}

/// Hubungkan ke jaringan Wi-Fi (dari profil tersimpan)
pub fn connect_wifi(ssid: &str) -> bool {
    let out = Command::new("netsh")
        .args(["wlan", "connect", &format!("name={}", ssid)])
        .creation_flags(CREATE_NO_WINDOW)
        .output();

    out.map(|o| o.status.success()).unwrap_or(false)
}

/// Putuskan koneksi Wi-Fi saat ini
pub fn disconnect_wifi() -> bool {
    let out = Command::new("netsh")
        .args(["wlan", "disconnect"])
        .creation_flags(CREATE_NO_WINDOW)
        .output();

    out.map(|o| o.status.success()).unwrap_or(false)
}

/// Konversi UTC calendar date/time ke Unix timestamp detik (Hinnant civil-to-days)
fn utc_to_unix_secs(year: i64, month: i64, day: i64, hour: i64, min: i64, sec: i64) -> Option<i64> {
    if year < 1970 || !(1..=12).contains(&month) || !(1..=31).contains(&day) {
        return None;
    }
    let y = year - if month <= 2 { 1 } else { 0 };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = y - era * 400;
    let mp = month + if month > 2 { -3 } else { 9 };
    let doy = (153 * mp + 2) / 5 + day - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    let days = era * 146097 + doe - 719468;
    Some(days * 86400 + hour * 3600 + min * 60 + sec)
}

/// Pindai perangkat Bluetooth sekitar secara native via Win32 Bluetooth Inquiry (~2.5s)
/// Mengembalikan perangkat yang aktif/merespons di sekitar (baik yang sudah dipairing maupun baru ditemukan)
#[cfg(target_os = "windows")]
fn scan_bluetooth_nearby_win32() -> Vec<BluetoothDeviceItem> {
    use windows::Win32::Devices::Bluetooth::{
        BluetoothFindDeviceClose, BluetoothFindFirstDevice, BluetoothFindFirstRadio,
        BluetoothFindNextDevice, BluetoothFindRadioClose, BLUETOOTH_DEVICE_INFO,
        BLUETOOTH_DEVICE_SEARCH_PARAMS, BLUETOOTH_FIND_RADIO_PARAMS,
    };
    use windows::Win32::Foundation::{CloseHandle, BOOL, HANDLE};

    let mut found: Vec<BluetoothDeviceItem> = Vec::new();
    let now_secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0);

    unsafe {
        let radio_params = BLUETOOTH_FIND_RADIO_PARAMS {
            dwSize: std::mem::size_of::<BLUETOOTH_FIND_RADIO_PARAMS>() as u32,
        };
        let mut h_radio = HANDLE::default();
        let Ok(h_radio_find) = BluetoothFindFirstRadio(&radio_params, &mut h_radio) else {
            return found;
        };

        let search_params = BLUETOOTH_DEVICE_SEARCH_PARAMS {
            dwSize: std::mem::size_of::<BLUETOOTH_DEVICE_SEARCH_PARAMS>() as u32,
            fReturnAuthenticated: BOOL::from(true),
            fReturnRemembered: BOOL::from(true),
            fReturnUnknown: BOOL::from(true),
            fReturnConnected: BOOL::from(true),
            fIssueInquiry: BOOL::from(true),
            cTimeoutMultiplier: 2, // ~2.56 detik inquiry
            hRadio: h_radio,
        };

        let mut dev_info = BLUETOOTH_DEVICE_INFO {
            dwSize: std::mem::size_of::<BLUETOOTH_DEVICE_INFO>() as u32,
            ..Default::default()
        };

        if let Ok(h_dev_find) = BluetoothFindFirstDevice(&search_params, &mut dev_info) {
            loop {
                let name_end = dev_info
                    .szName
                    .iter()
                    .position(|&c| c == 0)
                    .unwrap_or(dev_info.szName.len());
                let name = String::from_utf16_lossy(&dev_info.szName[..name_end])
                    .trim()
                    .to_string();

                if !name.is_empty() {
                    let connected = dev_info.fConnected.as_bool();
                    let remembered = dev_info.fRemembered.as_bool() || dev_info.fAuthenticated.as_bool();
                    let seen_secs = utc_to_unix_secs(
                        dev_info.stLastSeen.wYear as i64,
                        dev_info.stLastSeen.wMonth as i64,
                        dev_info.stLastSeen.wDay as i64,
                        dev_info.stLastSeen.wHour as i64,
                        dev_info.stLastSeen.wMinute as i64,
                        dev_info.stLastSeen.wSecond as i64,
                    );
                    let seen_recently = seen_secs
                        .map(|s| (now_secs - s).abs() <= 25)
                        .unwrap_or(false);

                    // Perangkat dianggap "available sekarang" jika terhubung, belum pernah dipairing (baru merespons inquiry),
                    // atau perangkat terpasang yang baru saja merespons inquiry
                    let is_available = connected || !remembered || seen_recently;
                    let addr = dev_info.Address.Anonymous.ullLong;

                    found.push(BluetoothDeviceItem {
                        name,
                        id: format!("bt-addr:{:012x}", addr),
                        connected,
                        available: is_available,
                        paired: remembered,
                    });
                }

                dev_info = BLUETOOTH_DEVICE_INFO {
                    dwSize: std::mem::size_of::<BLUETOOTH_DEVICE_INFO>() as u32,
                    ..Default::default()
                };
                if BluetoothFindNextDevice(h_dev_find, &mut dev_info).is_err() {
                    break;
                }
            }
            let _ = BluetoothFindDeviceClose(h_dev_find);
        }

        let _ = BluetoothFindRadioClose(h_radio_find);
        if !h_radio.is_invalid() {
            let _ = CloseHandle(h_radio);
        }
    }

    found
}

#[cfg(not(target_os = "windows"))]
fn scan_bluetooth_nearby_win32() -> Vec<BluetoothDeviceItem> {
    Vec::new()
}

/// Ambil status Bluetooth dan daftar perangkat:
/// - `available = true`: terhubung / sedang aktif di sekitar (bisa disambung sekarang)
/// - `available = false, paired = true`: hanya tersimpan / terpasang (tidak terdeteksi aktif sekarang)
pub fn get_bluetooth_info(scan_nearby: bool) -> BluetoothInfo {
    let script = r#"
        Add-Type -AssemblyName System.Runtime.WindowsRuntime;
        $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0];
        Function Await($WinRtTask, $ResultType) { $asTask = $asTaskGeneric.MakeGenericMethod($ResultType); $netTask = $asTask.Invoke($null, @($WinRtTask)); $netTask.Wait(3000) | Out-Null; $netTask.Result };
        [Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null;
        [Windows.Devices.Enumeration.DeviceInformation,Windows.Devices.Enumeration,ContentType=WindowsRuntime] | Out-Null;
        [Windows.Devices.Enumeration.DeviceInformationKind,Windows.Devices.Enumeration,ContentType=WindowsRuntime] | Out-Null;
        [Windows.Devices.Bluetooth.BluetoothDevice,Windows.Devices.Bluetooth,ContentType=WindowsRuntime] | Out-Null;

        $radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]);
        $btRadio = $radios | Where-Object { $_.Kind -eq 'Bluetooth' };
        $btEnabled = if ($btRadio) { $btRadio.State -eq 'On' } else { $false };

        # Cek status IsPresent / IsConnected via AssociationEndpoint untuk mendeteksi perangkat aktif (Classic + BLE)
        $presentNames = @{};
        try {
            $props = [System.Collections.Generic.List[string]]::new();
            $props.Add('System.Devices.Aep.IsConnected');
            $props.Add('System.Devices.Aep.IsPresent');
            $aqs = 'System.Devices.Aep.ProtocolId:={e0cbf06c-cd8b-4647-bb8a-263b43f0f974} OR System.Devices.Aep.ProtocolId:={bb7bb05e-5972-42b5-94fc-76eaa7084d49}';
            $aeps = Await ([Windows.Devices.Enumeration.DeviceInformation]::FindAllAsync($aqs, $props, [Windows.Devices.Enumeration.DeviceInformationKind]::AssociationEndpoint)) ([Windows.Devices.Enumeration.DeviceInformationCollection]);
            foreach ($a in $aeps) {
                if ([string]::IsNullOrWhiteSpace($a.Name)) { continue; }
                $h = @{};
                foreach ($kv in $a.Properties) { $h[$kv.Key] = $kv.Value }
                if (($h['System.Devices.Aep.IsPresent'] -eq $true) -or ($h['System.Devices.Aep.IsConnected'] -eq $true)) {
                    $presentNames[$a.Name.ToLower()] = $true;
                }
            }
        } catch {}

        $selector = [Windows.Devices.Bluetooth.BluetoothDevice]::GetDeviceSelector();
        $devices = Await ([Windows.Devices.Enumeration.DeviceInformation]::FindAllAsync($selector)) ([Windows.Devices.Enumeration.DeviceInformationCollection]);
        $devList = @();
        $connectedName = $null;

        foreach ($d in $devices) {
            if ([string]::IsNullOrWhiteSpace($d.Name)) { continue; }
            try {
                $dev = Await ([Windows.Devices.Bluetooth.BluetoothDevice]::FromIdAsync($d.Id)) ([Windows.Devices.Bluetooth.BluetoothDevice]);
                $isConnected = ($dev.ConnectionStatus -eq 'Connected');
                if ($isConnected -and -not $connectedName) { $connectedName = $d.Name; }
                $isPresent = $presentNames.ContainsKey($d.Name.ToLower());
                $devList += [PSCustomObject]@{
                    name = $d.Name;
                    id = $d.Id;
                    connected = $isConnected;
                    available = ($isConnected -or $isPresent);
                    paired = $true
                };
            } catch {}
        }

        [PSCustomObject]@{ enabled = $btEnabled; connectedDevice = $connectedName; devices = @($devList) } | ConvertTo-Json -Compress
    "#;

    let mut info = BluetoothInfo {
        enabled: true,
        connected_device: None,
        devices: Vec::new(),
    };

    if let Ok(out) = Command::new("powershell")
        .args(["-NoProfile", "-NonInteractive", "-Command", script])
        .creation_flags(CREATE_NO_WINDOW)
        .output()
    {
        let text = String::from_utf8_lossy(&out.stdout).trim().to_string();
        if let Ok(parsed) = serde_json::from_str::<BluetoothInfo>(&text) {
            info = parsed;
        }
    }

    // Jika Bluetooth menyala & mode pindai aktif (saat lembar rincian dibuka / refresh),
    // gabungkan hasil inquiry Win32 agar perangkat sekitar yang aktif & baru ditemukan ikut tampil di "Tersedia Sekarang"
    if info.enabled && scan_nearby {
        let nearby = scan_bluetooth_nearby_win32();
        for item in nearby {
            let key = item.name.to_lowercase();
            if let Some(existing) = info
                .devices
                .iter_mut()
                .find(|d| d.name.to_lowercase() == key)
            {
                if item.connected {
                    existing.connected = true;
                    if info.connected_device.is_none() {
                        info.connected_device = Some(existing.name.clone());
                    }
                }
                if item.available {
                    existing.available = true;
                }
            } else if item.available {
                if item.connected && info.connected_device.is_none() {
                    info.connected_device = Some(item.name.clone());
                }
                info.devices.push(item);
            }
        }
    }

    // Urutkan: terhubung -> tersedia sekarang -> tersimpan (alfabetis)
    info.devices.sort_by(|a, b| {
        b.connected
            .cmp(&a.connected)
            .then_with(|| b.available.cmp(&a.available))
            .then_with(|| b.paired.cmp(&a.paired))
            .then_with(|| a.name.to_lowercase().cmp(&b.name.to_lowercase()))
    });

    info
}

/// Atur hidup/mati Bluetooth
pub fn set_bluetooth_enabled(enabled: bool) -> bool {
    let script = format!(
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime;\
         $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{ $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' }})[0];\
         Function Await($WinRtTask, $ResultType) {{ $asTask = $asTaskGeneric.MakeGenericMethod($ResultType); $netTask = $asTask.Invoke($null, @($WinRtTask)); $netTask.Wait(3000) | Out-Null; $netTask.Result }};\
         [Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null;\
         $radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]);\
         $bt = $radios | Where-Object {{ $_.Kind -eq 'Bluetooth' }};\
         if ($bt) {{\
             $target = if ({}) {{ [Windows.Devices.Radios.RadioState]::On }} else {{ [Windows.Devices.Radios.RadioState]::Off }};\
             Await ($bt.SetStateAsync($target)) ([Windows.Devices.Radios.RadioAccessStatus]);\
         }}",
        if enabled { "$true" } else { "$false" }
    );

    let _ = Command::new("powershell")
        .args(["-NoProfile", "-NonInteractive", "-Command", &script])
        .creation_flags(CREATE_NO_WINDOW)
        .spawn();

    true
}

/// Hubungkan / trigger komunikasi ke perangkat Bluetooth yang sudah dipairing
pub fn connect_bluetooth(id: &str) -> bool {
    let script = format!(
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime;\
         $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{ $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' }})[0];\
         Function Await($WinRtTask, $ResultType) {{ $asTask = $asTaskGeneric.MakeGenericMethod($ResultType); $netTask = $asTask.Invoke($null, @($WinRtTask)); $netTask.Wait(3000) | Out-Null; $netTask.Result }};\
         [Windows.Devices.Bluetooth.BluetoothDevice,Windows.Devices.Bluetooth,ContentType=WindowsRuntime] | Out-Null;\
         $dev = Await ([Windows.Devices.Bluetooth.BluetoothDevice]::FromIdAsync('{}')) ([Windows.Devices.Bluetooth.BluetoothDevice]);\
         if ($dev) {{ try {{ $rf = Await ($dev.GetRfcommServicesAsync()) ([Windows.Devices.Bluetooth.Rfcomm.RfcommDeviceServicesResult]); Write-Output 'OK' }} catch {{ Write-Output 'ERR' }} }}",
        id
    );

    let output = Command::new("powershell")
        .args(["-NoProfile", "-NonInteractive", "-Command", &script])
        .creation_flags(CREATE_NO_WINDOW)
        .output();

    output.map(|o| o.status.success()).unwrap_or(false)
}
