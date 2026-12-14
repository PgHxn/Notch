import { useState, useEffect, useRef } from "react";
import { invoke } from "@tauri-apps/api/core";
import {
  Wifi,
  WifiOff,
  Bluetooth,
  BluetoothOff,
  Coffee,
  Mic,
  MicOff,
  Eye,
  Camera,
  CloudSun,
  Sun,
  Music,
  Volume2,
  Volume1,
  VolumeX,
  ChevronLeft,
  ChevronDown,
  RotateCw,
  Power,
  Settings,
} from "lucide-react";
import {
  COMMANDS,
  type WifiInfo,
  type WifiNetworkItem,
  type BluetoothInfo,
} from "../../types";

interface ControlWidgetProps {
  onDetailChange?: (isOpen: boolean) => void;
  weatherBgEnabled?: boolean;
  onToggleWeatherBg?: () => void;
}

// Cache ringan lintas mount agar saat notch membuka dari idle ke Control,
// seluruh status & slider langsung tampil akurat di frame 0 tanpa loncatan atau lag IPC.
const controlCache: {
  wifiInfo: WifiInfo;
  btInfo: BluetoothInfo;
  keepAwake: boolean;
  micMuted: boolean;
  micVolume: number;
  nightLight: boolean;
  brightness: number;
  volume: number;
  isMuted: boolean;
} = {
  wifiInfo: { enabled: true, connected: false, ssid: "", signal: 0 },
  btInfo: { enabled: true, connectedDevice: null, devices: [] },
  keepAwake: false,
  micMuted: false,
  micVolume: 80,
  nightLight: false,
  brightness: 60,
  volume: 80,
  isMuted: false,
};

export default function ControlWidget({
  onDetailChange,
  weatherBgEnabled = true,
  onToggleWeatherBg,
}: ControlWidgetProps) {
  // ── Native Wi-Fi & Bluetooth States (seeded instan dari cache) ──
  const [wifiInfo, setWifiInfo] = useState<WifiInfo>(controlCache.wifiInfo);
  const [wifiNetworks, setWifiNetworks] = useState<WifiNetworkItem[]>([]);
  const [isScanningWifi, setIsScanningWifi] = useState(false);
  const [connectingSsid, setConnectingSsid] = useState<string | null>(null);

  const [btInfo, setBtInfo] = useState<BluetoothInfo>(controlCache.btInfo);
  const [isScanningBt, setIsScanningBt] = useState(false);
  const [connectingBtId, setConnectingBtId] = useState<string | null>(null);

  // Detail Sheet Mode: null | "wifi" | "bluetooth"
  const [detailView, setDetailView] = useState<"wifi" | "bluetooth" | null>(null);
  const [returningFromDetail, setReturningFromDetail] = useState(false);
  const [showSavedWifi, setShowSavedWifi] = useState(true);
  const [showSavedBt, setShowSavedBt] = useState(true);

  // Other Quick Toggles
  const [keepAwake, setKeepAwake] = useState(controlCache.keepAwake);
  const [autostart, setAutostart] = useState(true);
  const [micMuted, setMicMuted] = useState(controlCache.micMuted);
  const [micVolume, setMicVolume] = useState(controlCache.micVolume);
  const [nightLight, setNightLight] = useState(controlCache.nightLight);

  // Hardware sliders (Native Windows Laptop)
  const [brightness, setBrightness] = useState(controlCache.brightness);
  const [volume, setVolume] = useState(controlCache.volume);
  const [isMuted, setIsMuted] = useState(controlCache.isMuted);

  // Sinkronkan cache setiap kali state berubah agar buka-tutup berikutnya selalu instan
  useEffect(() => {
    controlCache.wifiInfo = wifiInfo;
    controlCache.btInfo = btInfo;
    controlCache.keepAwake = keepAwake;
    controlCache.micMuted = micMuted;
    controlCache.micVolume = micVolume;
    controlCache.nightLight = nightLight;
    controlCache.brightness = brightness;
    controlCache.volume = volume;
    controlCache.isMuted = isMuted;
  }, [wifiInfo, btInfo, keepAwake, micMuted, micVolume, nightLight, brightness, volume, isMuted]);

  const brightnessTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const volumeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const micVolumeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Toast aksi dinonaktifkan (tidak ada notifikasi saat klik di panel Control)
  const showNotice = (_msg: string) => {
  };

  // ── Sync Native Data on Mount ──
  const refreshWifi = async () => {
    try {
      const info = await invoke<WifiInfo>(COMMANDS.GET_WIFI_INFO);
      if (info) setWifiInfo(info);
    } catch {}
  };

  const refreshWifiNetworks = async () => {
    setIsScanningWifi(true);
    try {
      const [info, list] = await Promise.all([
        invoke<WifiInfo>(COMMANDS.GET_WIFI_INFO),
        invoke<WifiNetworkItem[]>(COMMANDS.GET_WIFI_NETWORKS, { scan: true }),
      ]);
      if (info) setWifiInfo(info);
      if (Array.isArray(list)) setWifiNetworks(list);
    } catch {
    } finally {
      setIsScanningWifi(false);
    }
  };

  const refreshBluetooth = async () => {
    try {
      const info = await invoke<BluetoothInfo>(COMMANDS.GET_BLUETOOTH_INFO, { scan: false });
      if (info) setBtInfo(info);
    } catch {}
  };

  const refreshBluetoothDetails = async () => {
    setIsScanningBt(true);
    try {
      const info = await invoke<BluetoothInfo>(COMMANDS.GET_BLUETOOTH_INFO, { scan: true });
      if (info) setBtInfo(info);
    } catch {
    } finally {
      setIsScanningBt(false);
    }
  };

  useEffect(() => {
    let cancelled = false;

    const syncAllHardware = () => {
      if (cancelled) return;
      refreshWifi();
      refreshBluetooth();

      invoke<{ volume: number; is_muted: boolean }>(COMMANDS.GET_MICROPHONE_VOLUME)
        .then((res) => {
          if (!cancelled && res && typeof res.volume === "number") {
            setMicVolume(res.volume);
            setMicMuted(res.is_muted);
          }
        })
        .catch(() => {});

      invoke<boolean>(COMMANDS.GET_AUTOSTART)
        .then((on) => {
          if (!cancelled) setAutostart(on);
        })
        .catch(() => {});

      invoke<boolean>(COMMANDS.GET_NIGHT_LIGHT)
        .then((active) => {
          if (!cancelled) setNightLight(active);
        })
        .catch(() => {});

      invoke<number>(COMMANDS.GET_LAPTOP_BRIGHTNESS)
        .then((val) => {
          if (!cancelled && typeof val === "number" && val >= 0 && val <= 100) {
            setBrightness(val);
          }
        })
        .catch(() => {});

      invoke<{ volume: number; is_muted: boolean }>(COMMANDS.GET_LAPTOP_VOLUME)
        .then((res) => {
          if (!cancelled && res && typeof res.volume === "number") {
            setVolume(res.volume);
            setIsMuted(res.is_muted);
          }
        })
        .catch(() => {});
    };

    // Tunda sync IPC 260ms agar tidak berebut frame dengan animasi buka poni 120fps (235ms)
    const initialSyncTimer = setTimeout(syncAllHardware, 260);

    // Periodic quick status refresh every 6s
    const pollInterval = setInterval(() => {
      if (cancelled) return;
      refreshWifi();
      refreshBluetooth();
      invoke<{ volume: number; is_muted: boolean }>(COMMANDS.GET_MICROPHONE_VOLUME)
        .then((res) => {
          if (!cancelled && res && typeof res.volume === "number") {
            setMicVolume(res.volume);
            setMicMuted(res.is_muted);
          }
        })
        .catch(() => {});
    }, 6000);

    return () => {
      cancelled = true;
      clearTimeout(initialSyncTimer);
      clearInterval(pollInterval);
    };
  }, []);

  // ── Detail View Trigger ──
  const openDetail = (type: "wifi" | "bluetooth", e?: React.MouseEvent) => {
    e?.stopPropagation();
    setDetailView(type);
    onDetailChange?.(true);
    if (type === "wifi") {
      refreshWifiNetworks();
    } else {
      refreshBluetoothDetails();
    }
  };

  const closeDetail = (e?: React.MouseEvent) => {
    e?.stopPropagation();
    setReturningFromDetail(true);
    setDetailView(null);
    onDetailChange?.(false);
  };

  // ── Wi-Fi Actions ──
  const handleToggleWifi = async (e?: React.MouseEvent) => {
    e?.stopPropagation();
    const nextState = !wifiInfo.enabled;
    setWifiInfo((prev) => ({
      ...prev,
      enabled: nextState,
      connected: nextState ? prev.connected : false,
      ssid: nextState ? prev.ssid : "",
    }));

    try {
      await invoke(COMMANDS.SET_WIFI_ENABLED, { enabled: nextState });
      showNotice(nextState ? "Wi-Fi Dihidupkan" : "Wi-Fi Dinonaktifkan");
      setTimeout(refreshWifi, 1200);
    } catch {
      showNotice("Gagal mengubah status Wi-Fi");
    }
  };

  const handleConnectWifi = async (ssid: string, isSaved: boolean) => {
    setConnectingSsid(ssid);
    try {
      if (isSaved) {
        await invoke(COMMANDS.CONNECT_WIFI, { ssid });
        showNotice(`Menghubungkan ke ${ssid}...`);
      } else {
        // Jika belum ada profil tersimpan, buka flyout Windows untuk input password
        await invoke(COMMANDS.OPEN_WINDOWS_SETTINGS, { target: "wifi" });
        showNotice(`Pilih ${ssid} di panel jaringan Windows`);
      }
      setTimeout(refreshWifiNetworks, 2500);
    } catch {
      showNotice(`Gagal menghubungkan ke ${ssid}`);
    } finally {
      setConnectingSsid(null);
    }
  };

  const handleDisconnectWifi = async () => {
    try {
      await invoke(COMMANDS.DISCONNECT_WIFI);
      showNotice("Koneksi Wi-Fi diputus");
      setTimeout(refreshWifiNetworks, 1000);
    } catch {
      showNotice("Gagal memutus koneksi Wi-Fi");
    }
  };

  // ── Bluetooth Actions ──
  const handleToggleBluetooth = async (e?: React.MouseEvent) => {
    e?.stopPropagation();
    const nextState = !btInfo.enabled;
    setBtInfo((prev) => ({
      ...prev,
      enabled: nextState,
      connectedDevice: nextState ? prev.connectedDevice : null,
    }));

    try {
      await invoke(COMMANDS.SET_BLUETOOTH_ENABLED, { enabled: nextState });
      showNotice(nextState ? "Bluetooth Dihidupkan" : "Bluetooth Dinonaktifkan");
      setTimeout(refreshBluetooth, 1200);
    } catch {
      showNotice("Gagal mengubah status Bluetooth");
    }
  };

  const handleConnectBluetooth = async (id: string, name: string) => {
    setConnectingBtId(id);
    try {
      await invoke(COMMANDS.CONNECT_BLUETOOTH_DEVICE, { id, name });
      showNotice(`Menyambungkan ke ${name}...`);
      setTimeout(refreshBluetoothDetails, 2000);
    } catch {
      showNotice(`Gagal menghubungkan ${name}`);
    } finally {
      setConnectingBtId(null);
    }
  };

  // ── Hardware Sliders Handlers ──
  const handleBrightnessChange = (val: number) => {
    const clamped = Math.min(100, Math.max(0, val));
    setBrightness(clamped);
    if (brightnessTimerRef.current) clearTimeout(brightnessTimerRef.current);
    brightnessTimerRef.current = setTimeout(() => {
      invoke(COMMANDS.SET_LAPTOP_BRIGHTNESS, { level: clamped }).catch(() => {});
    }, 30);
  };

  const handleVolumeChange = (val: number) => {
    const clamped = Math.min(100, Math.max(0, val));
    setVolume(clamped);
    if (isMuted && clamped > 0) setIsMuted(false);
    if (volumeTimerRef.current) clearTimeout(volumeTimerRef.current);
    volumeTimerRef.current = setTimeout(() => {
      invoke(COMMANDS.SET_LAPTOP_VOLUME, { level: clamped }).catch(() => {});
    }, 20);
  };

  const handleToggleMute = () => {
    const nextMute = !isMuted;
    setIsMuted(nextMute);
    invoke(COMMANDS.TOGGLE_LAPTOP_MUTE).catch(() => {});
    showNotice(nextMute ? "Audio laptop dibisukan" : "Audio laptop aktif");
  };

  const handleToggleKeepAwake = () => {
    const next = !keepAwake;
    setKeepAwake(next);
    invoke(COMMANDS.SET_KEEP_AWAKE, { enabled: next }).catch(() => {});
    showNotice(next ? "Keep Awake: Layar Tetap Menyala" : "Keep Awake: Standby Normal");
  };

  const handleToggleAutostart = async () => {
    const next = !autostart;
    const ok = await invoke<boolean>(COMMANDS.SET_AUTOSTART, { enabled: next }).catch(() => false);
    if (ok) setAutostart(next);
    showNotice(
      !ok
        ? "Auto-start tidak bisa diubah"
        : next
        ? "Notch menyala otomatis bersama Windows"
        : "Notch tidak lagi menyala otomatis"
    );
  };

  const handleTakeScreenshot = () => {
    invoke(COMMANDS.OPEN_WINDOWS_SETTINGS, { target: "screenshot" }).catch(() => {});
    showNotice("Screenshot: Siap Menangkap Layar");
  };

  const handleToggleWeatherBgClick = () => {
    const next = !weatherBgEnabled;
    onToggleWeatherBg?.();
    showNotice(
      next
        ? "Latar Cuaca One UI: Aktif"
        : "Latar Cuaca: Nonaktif (Mode Gelombang)"
    );
  };

  const handleToggleMic = async (e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    try {
      const isNowMuted = await invoke<boolean>(COMMANDS.TOGGLE_MICROPHONE_MUTE);
      setMicMuted(isNowMuted);
      showNotice(isNowMuted ? "Mikrofon Dibisukan (Mute)" : `Mikrofon: ${micVolume}%`);
    } catch {
      showNotice("Gagal mengatur mikrofon");
    }
  };

  const handleMicVolumeChange = (val: number) => {
    const clamped = Math.min(100, Math.max(0, val));
    setMicVolume(clamped);
    if (micMuted && clamped > 0) setMicMuted(false);
    if (micVolumeTimerRef.current) clearTimeout(micVolumeTimerRef.current);
    micVolumeTimerRef.current = setTimeout(() => {
      invoke(COMMANDS.SET_MICROPHONE_VOLUME, { volume: clamped }).catch(() => {});
    }, 20);
  };

  const handleToggleNightLight = async () => {
    try {
      const isNowActive = await invoke<boolean>(COMMANDS.TOGGLE_NIGHT_LIGHT);
      setNightLight(isNowActive);
      showNotice(
        isNowActive
          ? "Pelindung Mata: Filter Cahaya Biru Aktif"
          : "Pelindung Mata: Warna Standar"
      );
    } catch {
      showNotice("Gagal mengatur pelindung mata");
    }
  };

  // ════════════════════════════════════════════════════════════
  // DETAIL VIEW 1: LEMBAR RINCIAN WI-FI
  // ════════════════════════════════════════════════════════════
  if (detailView === "wifi") {
    const availableWifi = wifiNetworks.filter(
      (net) => net.isAvailable && !(wifiInfo.connected && wifiInfo.ssid === net.ssid)
    );
    const savedOnlyWifi = wifiNetworks.filter((net) => !net.isAvailable && net.isSaved);

    return (
      <div
        className="poni-control-detail-view wifi-theme"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Detail Header */}
        <div className="detail-view-header">
          <button
            className="detail-back-btn"
            onClick={(e) => closeDetail(e)}
            title="Kembali ke Kontrol"
          >
            <ChevronLeft size={15} />
            <span>Kembali</span>
          </button>

          <div className="detail-title-wrap">
            <span className="detail-icon" style={{ display: "inline-flex", alignItems: "center" }}>
              <Wifi size={16} />
            </span>
            <span className="detail-heading">Jaringan Wi-Fi</span>
          </div>

          <div className="detail-header-actions">
            <button
              className={`detail-icon-btn ${isScanningWifi ? "spinning" : ""}`}
              onClick={refreshWifiNetworks}
              title="Pindai Ulang Jaringan"
            >
              <RotateCw size={14} />
            </button>
            <button
              className="detail-icon-btn"
              onClick={() => invoke(COMMANDS.OPEN_WINDOWS_SETTINGS, { target: "wifi" })}
              title="Buka Pengaturan Wi-Fi Windows"
            >
              <Settings size={14} />
            </button>
            {/* Master Toggle Switch */}
            <div
              className={`oneui-switch ${wifiInfo.enabled ? "checked" : ""}`}
              onClick={(e) => handleToggleWifi(e)}
              title={wifiInfo.enabled ? "Nonaktifkan Wi-Fi" : "Aktifkan Wi-Fi"}
            >
              <div className="oneui-switch-thumb" />
            </div>
          </div>
        </div>

        {/* Detail Content Body */}
        <div className="detail-scroll-area">
          {!wifiInfo.enabled ? (
            <div className="detail-empty-state">
              <span className="empty-state-icon" style={{ display: "inline-flex", justifyContent: "center" }}>
                <WifiOff size={28} />
              </span>
              <p className="empty-state-text">Wi-Fi sedang dinonaktifkan</p>
              <button className="empty-state-action" onClick={(e) => handleToggleWifi(e)}>
                Nyalakan Wi-Fi
              </button>
            </div>
          ) : (
            <>
              {/* Active Connection Card */}
              {wifiInfo.connected && wifiInfo.ssid && (
                <div className="active-network-card">
                  <div className="active-net-icon">
                    <Wifi size={17} strokeWidth={2.2} />
                  </div>
                  <div className="active-net-info">
                    <div className="active-net-header">
                      <span className="active-net-ssid">{wifiInfo.ssid}</span>
                      <span className="badge-connected">Terhubung</span>
                    </div>
                    <span className="active-net-sub">
                      Sinyal {wifiInfo.signal}% • Terproteksi
                    </span>
                  </div>
                  <button className="active-net-disconnect" onClick={handleDisconnectWifi}>
                    Putuskan
                  </button>
                </div>
              )}

              {/* ── BAGIAN 1: TERSEDIA SEKARANG (BISA DISAMBUNG) ── */}
              <div className="network-list-header">
                <span className="network-section-title">
                  <span className="section-live-dot" />
                  <span>Tersedia Sekarang ({availableWifi.length})</span>
                </span>
                {isScanningWifi && <span className="scanning-pill">Memindai...</span>}
              </div>

              <div className="network-items-container">
                {availableWifi.length === 0 ? (
                  <div className="no-items-pill">
                    {isScanningWifi
                      ? "Memindai jaringan Wi-Fi di sekitar..."
                      : "Tidak ada jaringan Wi-Fi lain di sekitar"}
                  </div>
                ) : (
                  availableWifi.map((net) => {
                    const isConnecting = connectingSsid === net.ssid;

                    return (
                      <div key={`avail-${net.ssid}`} className="network-list-item">
                        <div className="net-item-left">
                          <div className="net-item-icon is-available">
                            <Wifi size={15} strokeWidth={2.1} />
                          </div>
                          <div className="net-item-info">
                            <span className="net-item-name">{net.ssid}</span>
                            <div className="net-item-badges">
                              {net.signal > 0 && <span className="net-badge signal">{net.signal}%</span>}
                              {net.isSaved && <span className="net-badge saved">Tersimpan</span>}
                            </div>
                          </div>
                        </div>

                        <div className="net-item-right">
                          <button
                            className="net-connect-btn"
                            disabled={isConnecting}
                            onClick={() => handleConnectWifi(net.ssid, net.isSaved)}
                          >
                            {isConnecting ? "Menghubungkan..." : "Hubungkan"}
                          </button>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>

              {/* ── BAGIAN 2: TERSIMPAN (DI LUAR JANGKAUAN) ── */}
              {savedOnlyWifi.length > 0 && (
                <>
                  <button
                    type="button"
                    className="network-list-header collapsible"
                    onClick={() => setShowSavedWifi((v) => !v)}
                  >
                    <span className="network-section-title">
                      <span>Tersimpan ({savedOnlyWifi.length})</span>
                      <span className="section-hint">Di luar jangkauan</span>
                    </span>
                    <ChevronDown
                      size={13}
                      className={`section-chevron ${showSavedWifi ? "open" : ""}`}
                    />
                  </button>

                  {showSavedWifi && (
                    <div className="network-items-container">
                      {savedOnlyWifi.map((net) => (
                        <div key={`saved-${net.ssid}`} className="network-list-item is-saved-only">
                          <div className="net-item-left">
                            <div className="net-item-icon is-muted">
                              <WifiOff size={14} strokeWidth={1.9} />
                            </div>
                            <div className="net-item-info">
                              <span className="net-item-name">{net.ssid}</span>
                              <div className="net-item-badges">
                                <span className="net-badge status">Hanya tersimpan</span>
                              </div>
                            </div>
                          </div>

                          <div className="net-item-right">
                            <span className="net-offline-tag">Di luar jangkauan</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}
            </>
          )}
        </div>
      </div>
    );
  }

  // ════════════════════════════════════════════════════════════
  // DETAIL VIEW 2: LEMBAR RINCIAN BLUETOOTH
  // ════════════════════════════════════════════════════════════
  if (detailView === "bluetooth") {
    const availableBt = btInfo.devices.filter((dev) => dev.available && !dev.connected);
    const savedOnlyBt = btInfo.devices.filter((dev) => !dev.available && !dev.connected && dev.paired);

    return (
      <div
        className="poni-control-detail-view bluetooth-theme"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Detail Header */}
        <div className="detail-view-header">
          <button
            className="detail-back-btn"
            onClick={(e) => closeDetail(e)}
            title="Kembali ke Kontrol"
          >
            <ChevronLeft size={15} />
            <span>Kembali</span>
          </button>

          <div className="detail-title-wrap">
            <span className="detail-icon" style={{ display: "inline-flex", alignItems: "center" }}>
              <Bluetooth size={16} />
            </span>
            <span className="detail-heading">Perangkat Bluetooth</span>
          </div>

          <div className="detail-header-actions">
            <button
              className={`detail-icon-btn ${isScanningBt ? "spinning" : ""}`}
              onClick={refreshBluetoothDetails}
              title="Pindai Ulang Perangkat Sekitar"
            >
              <RotateCw size={14} />
            </button>
            <button
              className="detail-icon-btn"
              onClick={() => invoke(COMMANDS.OPEN_WINDOWS_SETTINGS, { target: "bluetooth" })}
              title="Buka Pengaturan Bluetooth Windows"
            >
              <Settings size={14} />
            </button>
            {/* Master Toggle Switch */}
            <div
              className={`oneui-switch ${btInfo.enabled ? "checked" : ""}`}
              onClick={(e) => handleToggleBluetooth(e)}
              title={btInfo.enabled ? "Nonaktifkan Bluetooth" : "Aktifkan Bluetooth"}
            >
              <div className="oneui-switch-thumb" />
            </div>
          </div>
        </div>

        {/* Detail Content Body */}
        <div className="detail-scroll-area">
          {!btInfo.enabled ? (
            <div className="detail-empty-state">
              <span className="empty-state-icon" style={{ display: "inline-flex", justifyContent: "center" }}>
                <BluetoothOff size={28} />
              </span>
              <p className="empty-state-text">Bluetooth sedang dinonaktifkan</p>
              <button className="empty-state-action" onClick={(e) => handleToggleBluetooth(e)}>
                Nyalakan Bluetooth
              </button>
            </div>
          ) : (
            <>
              {/* Connected Device Pill */}
              {btInfo.connectedDevice && (
                <div className="active-network-card bt">
                  <div className="active-net-icon bt">
                    <Bluetooth size={17} />
                  </div>
                  <div className="active-net-info">
                    <div className="active-net-header">
                      <span className="active-net-ssid">{btInfo.connectedDevice}</span>
                      <span className="badge-connected">Tersambung</span>
                    </div>
                    <span className="active-net-sub">Perangkat aktif terhubung</span>
                  </div>
                </div>
              )}

              {/* ── BAGIAN 1: TERSEDIA SEKARANG ── */}
              <div className="network-list-header">
                <span className="network-section-title">
                  <span className="section-live-dot" />
                  <span>Tersedia Sekarang ({availableBt.length})</span>
                </span>
                {isScanningBt ? (
                  <span className="scanning-pill">Memindai...</span>
                ) : (
                  <button
                    className="add-device-link"
                    onClick={() => invoke(COMMANDS.OPEN_WINDOWS_SETTINGS, { target: "bluetooth" })}
                  >
                    + Tambah
                  </button>
                )}
              </div>

              <div className="network-items-container">
                {availableBt.length === 0 ? (
                  <div className="no-items-pill">
                    {isScanningBt
                      ? "Memindai perangkat Bluetooth di sekitar..."
                      : "Tidak ada perangkat aktif terdeteksi di sekitar"}
                  </div>
                ) : (
                  availableBt.map((dev) => {
                    const isConnecting = connectingBtId === dev.id;

                    return (
                      <div key={`bt-avail-${dev.id}`} className="network-list-item">
                        <div className="net-item-left">
                          <div className="net-item-icon bt">
                            <Bluetooth size={15} />
                          </div>
                          <div className="net-item-info">
                            <span className="net-item-name">{dev.name}</span>
                            <div className="net-item-badges">
                              <span className={`net-badge ${dev.paired ? "saved" : "signal"}`}>
                                {dev.paired ? "Tersimpan • Siap" : "Terdeteksi di sekitar"}
                              </span>
                            </div>
                          </div>
                        </div>

                        <div className="net-item-right">
                          {dev.paired ? (
                            <button
                              className="net-connect-btn"
                              disabled={isConnecting}
                              onClick={() => handleConnectBluetooth(dev.id, dev.name)}
                            >
                              {isConnecting ? "Menyambung..." : "Hubungkan"}
                            </button>
                          ) : (
                            <button
                              className="net-connect-btn"
                              onClick={() => invoke(COMMANDS.OPEN_WINDOWS_SETTINGS, { target: "bluetooth" })}
                            >
                              Pasangkan
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })
                )}
              </div>

              {/* ── BAGIAN 2: TERSIMPAN (TERPASANG / STANDBY) ── */}
              {savedOnlyBt.length > 0 && (
                <>
                  <button
                    type="button"
                    className="network-list-header collapsible"
                    onClick={() => setShowSavedBt((v) => !v)}
                  >
                    <span className="network-section-title">
                      <span>Tersimpan ({savedOnlyBt.length})</span>
                      <span className="section-hint">Terpasang / Offline</span>
                    </span>
                    <ChevronDown
                      size={13}
                      className={`section-chevron ${showSavedBt ? "open" : ""}`}
                    />
                  </button>

                  {showSavedBt && (
                    <div className="network-items-container">
                      {savedOnlyBt.map((dev) => {
                        const isConnecting = connectingBtId === dev.id;

                        return (
                          <div key={`bt-saved-${dev.id}`} className="network-list-item is-saved-only">
                            <div className="net-item-left">
                              <div className="net-item-icon is-muted">
                                <Bluetooth size={14} />
                              </div>
                              <div className="net-item-info">
                                <span className="net-item-name">{dev.name}</span>
                                <div className="net-item-badges">
                                  <span className="net-badge status">Tersimpan</span>
                                </div>
                              </div>
                            </div>

                            <div className="net-item-right">
                              <button
                                className="net-connect-btn subtle"
                                disabled={isConnecting}
                                onClick={() => handleConnectBluetooth(dev.id, dev.name)}
                              >
                                {isConnecting ? "Menyambung..." : "Sambungkan"}
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </>
              )}
            </>
          )}
        </div>
      </div>
    );
  }

  // ════════════════════════════════════════════════════════════
  // DEFAULT VIEW: ONE UI 9 FROSTED QUICK PANEL
  // ════════════════════════════════════════════════════════════
  const wifiSubtitle = !wifiInfo.enabled
    ? "Nonaktif"
    : wifiInfo.connected
    ? wifiInfo.ssid || "Terhubung"
    : "Tidak terhubung";

  const btSubtitle = !btInfo.enabled
    ? "Nonaktif"
    : btInfo.connectedDevice
    ? btInfo.connectedDevice
    : "Siap terhubung";

  const effectiveVol = isMuted ? 0 : volume;
  const effectiveMic = micMuted ? 0 : micVolume;

  return (
    <div className={`oneui-qp-root ${returningFromDetail ? "is-returning" : ""}`}>
      {/* ── BARIS 1: Wi-Fi & Bluetooth Dual Stadium Pills ── */}
      <div className="oneui-qp-conn-row">
        {/* Wi-Fi: Klik ikon bulat = ON/OFF, klik area teks = Rincian Wi-Fi */}
        <div
          className={`oneui-qp-conn-pill ${wifiInfo.enabled ? "is-on" : ""}`}
          onClick={(e) => openDetail("wifi", e)}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              openDetail("wifi");
            }
          }}
          title="Klik area tulisan untuk memilih jaringan & rincian Wi-Fi"
        >
          <button
            type="button"
            className={`oneui-qp-circle-btn ${wifiInfo.enabled ? "is-active" : ""}`}
            onClick={(e) => handleToggleWifi(e)}
            title={wifiInfo.enabled ? "Klik ikon untuk mematikan Wi-Fi" : "Klik ikon untuk menyalakan Wi-Fi"}
            aria-label={wifiInfo.enabled ? "Matikan Wi-Fi" : "Nyalakan Wi-Fi"}
          >
            {wifiInfo.enabled ? (
              <Wifi size={17} strokeWidth={2.2} />
            ) : (
              <WifiOff size={16} strokeWidth={2.1} />
            )}
          </button>

          <div className="oneui-qp-conn-text">
            <span className="oneui-qp-conn-title">Wi-Fi</span>
            <span className="oneui-qp-conn-sub" title={wifiSubtitle}>
              {wifiSubtitle}
            </span>
          </div>
        </div>

        {/* Bluetooth: Klik ikon bulat = ON/OFF, klik area teks = Rincian Bluetooth */}
        <div
          className={`oneui-qp-conn-pill ${btInfo.enabled ? "is-on" : ""}`}
          onClick={(e) => openDetail("bluetooth", e)}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              openDetail("bluetooth");
            }
          }}
          title="Klik area tulisan untuk melihat perangkat & rincian Bluetooth"
        >
          <button
            type="button"
            className={`oneui-qp-circle-btn ${btInfo.enabled ? "is-active" : ""}`}
            onClick={(e) => handleToggleBluetooth(e)}
            title={btInfo.enabled ? "Klik ikon untuk mematikan Bluetooth" : "Klik ikon untuk menyalakan Bluetooth"}
            aria-label={btInfo.enabled ? "Matikan Bluetooth" : "Nyalakan Bluetooth"}
          >
            {btInfo.enabled ? (
              <Bluetooth size={17} strokeWidth={2.2} />
            ) : (
              <BluetoothOff size={16} strokeWidth={2.1} />
            )}
          </button>

          <div className="oneui-qp-conn-text">
            <span className="oneui-qp-conn-title">Bluetooth</span>
            <span className="oneui-qp-conn-sub" title={btSubtitle}>
              {btSubtitle}
            </span>
          </div>
        </div>
      </div>

      {/* ── BARIS 2: Frosted Quick Toggles Dock (Keep Awake, Screenshot, Mikrofon) ── */}
      <div className="oneui-qp-dock">
        <div className="oneui-qp-dock-actions">
          {/* Keep Awake */}
          <button
            type="button"
            className="oneui-qp-dock-item"
            onClick={handleToggleKeepAwake}
            title={keepAwake ? "Keep Awake Aktif: Layar Tetap Menyala" : "Keep Awake: Standby Normal"}
          >
            <span className={`oneui-qp-circle-btn sm ${keepAwake ? "is-active" : ""}`}>
              <Coffee size={15} strokeWidth={2.1} />
            </span>
            <span className={`oneui-qp-dock-label ${keepAwake ? "is-active" : ""}`}>
              Keep Awake
            </span>
          </button>

          {/* Screenshot */}
          <button
            type="button"
            className="oneui-qp-dock-item"
            onClick={handleTakeScreenshot}
            title="Tangkap Layar / Screenshot Windows (Win+Shift+S)"
          >
            <span className="oneui-qp-circle-btn sm">
              <Camera size={15} strokeWidth={2.1} />
            </span>
            <span className="oneui-qp-dock-label">Screenshot</span>
          </button>

          {/* Latar Cuaca One UI Toggle */}
          <button
            type="button"
            className="oneui-qp-dock-item"
            onClick={handleToggleWeatherBgClick}
            title={
              weatherBgEnabled
                ? "Latar Cuaca Aktif (Klik untuk beralih ke mode Gelombang)"
                : "Mode Gelombang Aktif (Klik untuk menyalakan Latar Cuaca One UI)"
            }
          >
            <span className={`oneui-qp-circle-btn sm ${weatherBgEnabled ? "is-active" : ""}`}>
              <CloudSun size={15} strokeWidth={2.1} />
            </span>
            <span className={`oneui-qp-dock-label ${weatherBgEnabled ? "is-active" : ""}`}>
              Cuaca
            </span>
          </button>

          {/* Nyala otomatis bersama Windows */}
          <button
            type="button"
            className="oneui-qp-dock-item"
            onClick={handleToggleAutostart}
            aria-pressed={autostart}
            title={autostart ? "Notch menyala otomatis saat laptop dinyalakan" : "Notch tidak menyala otomatis"}
          >
            <span className={`oneui-qp-circle-btn sm ${autostart ? "is-active" : ""}`}>
              <Power size={15} strokeWidth={2.1} />
            </span>
            <span className={`oneui-qp-dock-label ${autostart ? "is-active" : ""}`}>
              Auto-start
            </span>
          </button>
        </div>

        <div className="oneui-qp-dock-divider" aria-hidden="true" />

        {/* Mikrofon: Tombol bulat Mute/Unmute + Thick Pill Volume Mikrofon */}
        <div className="oneui-qp-dock-mic">
          <button
            type="button"
            className={`oneui-qp-circle-btn sm ${micMuted ? "is-danger" : "is-active"}`}
            onClick={handleToggleMic}
            title={micMuted ? "Klik untuk Aktifkan Mikrofon" : "Klik untuk Bisukan Mikrofon"}
            aria-label={micMuted ? "Aktifkan Mikrofon" : "Bisukan Mikrofon"}
          >
            {micMuted ? <MicOff size={15} strokeWidth={2.1} /> : <Mic size={15} strokeWidth={2.1} />}
          </button>

          <div
            className={`oneui-qp-mic-pill ${micMuted ? "is-muted" : ""}`}
            title={`Volume Mikrofon: ${micMuted ? "Dibisukan" : `${micVolume}%`}`}
          >
            <div
              className="oneui-qp-mic-fill"
              style={{ width: `${effectiveMic}%` }}
            />
            <span className={`oneui-qp-mic-label ${effectiveMic >= 26 ? "is-dark" : ""}`}>
              Mikrofon
            </span>
            <span className={`oneui-qp-mic-val ${effectiveMic >= 82 ? "is-dark" : ""}`}>
              {micMuted ? "Bisu" : `${micVolume}%`}
            </span>
            <input
              type="range"
              min="0"
              max="100"
              value={effectiveMic}
              onChange={(e) => handleMicVolumeChange(Number(e.target.value))}
              onClick={(e) => e.stopPropagation()}
              className="oneui-qp-range-input"
              aria-label="Volume Mikrofon"
            />
          </div>
        </div>
      </div>

      {/* ── BARIS 3 & 4: Thick Stadium Pill Sliders + Tombol Bulat Samping (ala One UI 9) ── */}
      <div className="oneui-qp-sliders-stack">
        {/* Slider 1: Kecerahan Layar + Tombol Bulat Pelindung Mata */}
        <div className="oneui-qp-slider-row">
          <div className="oneui-qp-pill-slider" title={`Kecerahan Layar: ${brightness}%`}>
            <div
              className="oneui-qp-pill-fill"
              style={{ width: `calc(34px + (100% - 34px) * ${brightness / 100})` }}
            />
            <span className="oneui-qp-pill-icon">
              <Sun size={16} strokeWidth={2.2} />
            </span>
            <span className={`oneui-qp-pill-val ${brightness >= 86 ? "is-dark" : ""}`}>
              {brightness}%
            </span>
            <input
              type="range"
              min="0"
              max="100"
              value={brightness}
              onChange={(e) => handleBrightnessChange(Number(e.target.value))}
              className="oneui-qp-range-input"
              aria-label="Kecerahan Layar"
            />
          </div>

          <button
            type="button"
            className={`oneui-qp-circle-btn side ${nightLight ? "is-active" : ""}`}
            onClick={handleToggleNightLight}
            title={
              nightLight
                ? "Pelindung Mata Aktif (Klik untuk Nonaktifkan)"
                : "Pelindung Mata Nonaktif (Klik untuk Aktifkan Filter Cahaya Biru)"
            }
            aria-label="Pelindung Mata"
          >
            <Eye size={17} strokeWidth={2.1} />
          </button>
        </div>

        {/* Slider 2: Master Volume + Tombol Bulat Speaker Mute/Unmute */}
        <div className="oneui-qp-slider-row">
          <div
            className={`oneui-qp-pill-slider ${isMuted ? "is-muted" : ""}`}
            title={isMuted ? "Volume Dibisukan" : `Master Volume: ${volume}%`}
          >
            <div
              className="oneui-qp-pill-fill"
              style={{ width: `calc(34px + (100% - 34px) * ${effectiveVol / 100})` }}
            />
            <span className={`oneui-qp-pill-icon ${isMuted ? "is-muted" : ""}`}>
              <Music size={15} strokeWidth={2.2} />
            </span>
            <span className={`oneui-qp-pill-val ${effectiveVol >= 86 ? "is-dark" : ""}`}>
              {isMuted ? "Bisu" : `${volume}%`}
            </span>
            <input
              type="range"
              min="0"
              max="100"
              value={effectiveVol}
              onChange={(e) => handleVolumeChange(Number(e.target.value))}
              className="oneui-qp-range-input"
              aria-label="Master Volume"
            />
          </div>

          <button
            type="button"
            className={`oneui-qp-circle-btn side ${!isMuted && volume > 0 ? "is-active" : ""}`}
            onClick={handleToggleMute}
            title={isMuted ? "Klik untuk Aktifkan Suara" : "Klik untuk Bisukan Audio (Mute)"}
            aria-label={isMuted ? "Aktifkan Suara" : "Bisukan Audio"}
          >
            {isMuted || volume === 0 ? (
              <VolumeX size={17} strokeWidth={2.1} />
            ) : volume < 50 ? (
              <Volume1 size={17} strokeWidth={2.1} />
            ) : (
              <Volume2 size={17} strokeWidth={2.1} />
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
