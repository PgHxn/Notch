import { useState, useEffect } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import {
  Flame,
  ArrowDown,
  ArrowUp,
  Cpu,
  Layers,
  Activity,
  HardDrive,
} from "lucide-react";
import { COMMANDS, EVENTS, type SystemStats } from "../../types";

function formatSpeed(kb: number): string {
  if (kb >= 1024) {
    return `${(kb / 1024).toFixed(1)} MB/s`;
  }
  return `${kb} KB/s`;
}

function cleanCpuName(name: string): string {
  return name
    .replace(/\(R\)|\(TM\)/g, "")
    .replace(/13th Gen /g, "")
    .replace(/Intel Core /g, "")
    .replace(/Processor/g, "")
    .trim();
}

// Cache lintas mount agar buka dari idle ke Sistem langsung mulus 120fps di frame 0
let cachedStats: SystemStats = {
  cpuPercent: 12,
  cpuName: "13th Gen Intel Core i7-13650HX",
  threads: 20,
  tempC: null,
  ramUsedGb: 11.2,
  ramTotalGb: 15.7,
  ramPercent: 71,
  downloadKb: 0,
  uploadKb: 0,
  diskC: {
    letter: "C:",
    label: "Windows SSD",
    usedGb: 210.2,
    freeGb: 0.8,
    totalGb: 211.0,
    percent: 99,
    exists: true,
  },
  diskD: {
    letter: "D:",
    label: "Data",
    usedGb: 173.6,
    freeGb: 90.1,
    totalGb: 263.7,
    percent: 66,
    exists: true,
  },
};

export default function SystemWidget() {
  const [stats, setStats] = useState<SystemStats>(cachedStats);

  useEffect(() => {
    let cancelled = false;

    // Tunda fetch awal 240ms agar tidak berebut frame dengan animasi buka poni 120fps
    const syncTimer = setTimeout(() => {
      if (cancelled) return;
      invoke<SystemStats>(COMMANDS.GET_SYSTEM_STATS)
        .then((data) => {
          if (!cancelled && data && typeof data.cpuPercent === "number") {
            cachedStats = data;
            setStats(data);
          }
        })
        .catch(() => {});
    }, 240);

    // Live stream system-update dari background poller Rust
    let unlisten: (() => void) | undefined;
    listen<SystemStats>(EVENTS.SYSTEM_UPDATE, (event) => {
      if (!cancelled && event.payload) {
        cachedStats = event.payload;
        setStats(event.payload);
      }
    }).then((fn) => {
      unlisten = fn;
    });

    return () => {
      cancelled = true;
      clearTimeout(syncTimer);
      if (unlisten) unlisten();
    };
  }, []);

  // Otomatis buka drive di WizTree jika terpasang, atau langsung di File Explorer jika tidak
  const handleOpenDrive = (driveLetter: string) => {
    invoke(COMMANDS.OPEN_WIZTREE, { drive: driveLetter }).catch(() => {});
  };

  const shortCpu = cleanCpuName(stats.cpuName);
  const isNetActive = stats.downloadKb > 0 || stats.uploadKb > 0;
  const cpuCritical = stats.cpuPercent > 85;
  const ramCritical = stats.ramPercent > 90;
  const hasDiskD = Boolean(stats.diskD?.exists);
  const diskCLetter = stats.diskC.letter || "C:";
  const diskDLetter = stats.diskD.letter || "D:";
  const diskCCritical = stats.diskC.percent > 90;

  return (
    <div className="oneui-sys-root">
      <div className="oneui-sys-grid">
        {/* 1. CPU (One UI 9 Device Care Frosted Card) */}
        <div className="oneui-sys-card" title={stats.cpuName}>
          <div className="oneui-sys-top">
            <div className="oneui-sys-id">
              <span className={`oneui-sys-icon cpu ${cpuCritical ? "is-critical" : ""}`}>
                <Cpu size={13} strokeWidth={2.2} />
              </span>
              <span className="oneui-sys-label">CPU</span>
            </div>
            <span className={`oneui-sys-val ${cpuCritical ? "is-critical" : ""}`}>
              {stats.cpuPercent}%
            </span>
          </div>

          <div className="oneui-sys-bar-track">
            <div
              className={`oneui-sys-bar-fill cpu ${cpuCritical ? "is-critical" : ""}`}
              style={{ width: `${Math.max(4, Math.min(stats.cpuPercent, 100))}%` }}
            />
          </div>

          <div className="oneui-sys-meta">
            {stats.tempC !== null && (
              <>
                <span className={`oneui-sys-temp ${stats.tempC >= 80 ? "is-hot" : ""}`}>
                  <Flame size={9.5} strokeWidth={2.2} /> {stats.tempC}°C
                </span>
                <span className="oneui-sys-dot" aria-hidden="true">·</span>
              </>
            )}
            <span className="oneui-sys-meta-text">{stats.threads}T</span>
            <span className="oneui-sys-dot" aria-hidden="true">·</span>
            <span className="oneui-sys-chip">{shortCpu || "i7-13650HX"}</span>
          </div>
        </div>

        {/* 2. Memori / RAM */}
        <div className="oneui-sys-card">
          <div className="oneui-sys-top">
            <div className="oneui-sys-id">
              <span className={`oneui-sys-icon ram ${ramCritical ? "is-critical" : ""}`}>
                <Layers size={13} strokeWidth={2.2} />
              </span>
              <span className="oneui-sys-label">Memori</span>
            </div>
            <span className={`oneui-sys-val ${ramCritical ? "is-critical" : ""}`}>
              {stats.ramPercent}%
            </span>
          </div>

          <div className="oneui-sys-bar-track">
            <div
              className={`oneui-sys-bar-fill ram ${ramCritical ? "is-critical" : ""}`}
              style={{ width: `${Math.max(4, Math.min(stats.ramPercent, 100))}%` }}
            />
          </div>

          <div className="oneui-sys-meta">
            <span className="oneui-sys-meta-strong">{stats.ramUsedGb} GB</span>
            <span className="oneui-sys-meta-text">dari {stats.ramTotalGb} GB dipakai</span>
          </div>
        </div>

        {/* 3. Jaringan / Network */}
        <div className="oneui-sys-card">
          <div className="oneui-sys-top">
            <div className="oneui-sys-id">
              <span className="oneui-sys-icon net">
                <Activity size={13} strokeWidth={2.2} />
              </span>
              <span className="oneui-sys-label">Jaringan</span>
            </div>
            <span className={`oneui-sys-live-pill ${isNetActive ? "is-active" : ""}`}>
              <span className="oneui-sys-live-dot" aria-hidden="true" />
              {isNetActive ? "Aktif" : "Siaga"}
            </span>
          </div>

          <div className="oneui-sys-net-pills">
            <div className="oneui-sys-net-pill" title="Kecepatan Unduh (Download)">
              <ArrowDown size={11} strokeWidth={2.3} className="net-ic down" />
              <span className="oneui-sys-net-val">{formatSpeed(stats.downloadKb)}</span>
            </div>
            <div className="oneui-sys-net-pill" title="Kecepatan Unggah (Upload)">
              <ArrowUp size={11} strokeWidth={2.3} className="net-ic up" />
              <span className="oneui-sys-net-val">{formatSpeed(stats.uploadKb)}</span>
            </div>
          </div>
        </div>

        {/* 4. Penyimpanan / Storage — fleksibel untuk 1 partisi (C:) atau 2 partisi (C: & D:) */}
        {hasDiskD ? (
          <div className="oneui-sys-card storage">
            <div className="oneui-sys-top compact">
              <div className="oneui-sys-id">
                <span className="oneui-sys-icon disk">
                  <HardDrive size={11} strokeWidth={2.2} />
                </span>
                <span className="oneui-sys-label">Penyimpanan</span>
              </div>
            </div>

            <div className="oneui-sys-disk-list">
              {/* Disk C — klik terpisah (WizTree / File Explorer) */}
              <button
                type="button"
                className="oneui-sys-disk-row"
                onClick={() => handleOpenDrive(diskCLetter)}
                title={`Buka Drive ${diskCLetter} (WizTree atau File Explorer)`}
              >
                <div className="oneui-sys-disk-head">
                  <span className="oneui-sys-disk-name">
                    {diskCLetter} {stats.diskC.label || "SSD"}
                  </span>
                  <span className={`oneui-sys-disk-stat ${diskCCritical ? "is-alert" : ""}`}>
                    {stats.diskC.percent}% · {stats.diskC.freeGb} GB
                  </span>
                </div>
                <div className="oneui-sys-bar-track thin">
                  <div
                    className={`oneui-sys-bar-fill disk ${diskCCritical ? "is-critical" : ""}`}
                    style={{ width: `${Math.max(4, Math.min(stats.diskC.percent, 100))}%` }}
                  />
                </div>
              </button>

              {/* Disk D — klik terpisah (WizTree / File Explorer) */}
              <button
                type="button"
                className="oneui-sys-disk-row"
                onClick={() => handleOpenDrive(diskDLetter)}
                title={`Buka Drive ${diskDLetter} (WizTree atau File Explorer)`}
              >
                <div className="oneui-sys-disk-head">
                  <span className="oneui-sys-disk-name">
                    {diskDLetter} {stats.diskD.label || "Data"}
                  </span>
                  <span className={`oneui-sys-disk-stat ${stats.diskD.percent > 90 ? "is-alert" : ""}`}>
                    {stats.diskD.percent}% · {stats.diskD.freeGb} GB
                  </span>
                </div>
                <div className="oneui-sys-bar-track thin">
                  <div
                    className={`oneui-sys-bar-fill disk-d ${stats.diskD.percent > 90 ? "is-critical" : ""}`}
                    style={{ width: `${Math.max(4, Math.min(stats.diskD.percent, 100))}%` }}
                  />
                </div>
              </button>
            </div>
          </div>
        ) : (
          /* Mode Fleksibel 1 Partisi (Laptop hanya punya Drive C:) */
          <button
            type="button"
            className="oneui-sys-card storage-single"
            onClick={() => handleOpenDrive(diskCLetter)}
            title={`Buka Drive ${diskCLetter} (WizTree atau File Explorer)`}
          >
            <div className="oneui-sys-top">
              <div className="oneui-sys-id">
                <span className={`oneui-sys-icon cpu ${diskCCritical ? "is-critical" : ""}`}>
                  <HardDrive size={13} strokeWidth={2.2} />
                </span>
                <span className="oneui-sys-label">
                  {diskCLetter} {stats.diskC.label || "Penyimpanan"}
                </span>
              </div>
              <span className={`oneui-sys-val ${diskCCritical ? "is-critical" : ""}`}>
                {stats.diskC.percent}%
              </span>
            </div>

            <div className="oneui-sys-bar-track">
              <div
                className={`oneui-sys-bar-fill disk ${diskCCritical ? "is-critical" : ""}`}
                style={{ width: `${Math.max(4, Math.min(stats.diskC.percent, 100))}%` }}
              />
            </div>

            <div className="oneui-sys-meta">
              <span className={`oneui-sys-meta-strong ${diskCCritical ? "is-alert" : ""}`}>
                {stats.diskC.freeGb} GB sisa
              </span>
              <span className="oneui-sys-dot" aria-hidden="true">·</span>
              <span className="oneui-sys-meta-text">dari {stats.diskC.totalGb} GB</span>
            </div>
          </button>
        )}
      </div>
    </div>
  );
}
