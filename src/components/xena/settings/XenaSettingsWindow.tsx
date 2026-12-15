import { useCallback, useEffect, useState } from "react";
import { useXena } from "../../../hooks/useXena";
import XenaCat from "../XenaCat";
import GuideTab from "./GuideTab";
import MemoryTab from "./MemoryTab";
import PermissionsTab from "./PermissionsTab";
import ProjectsTab from "./ProjectsTab";
import ProvidersTab from "./ProvidersTab";
import VoiceTab from "./VoiceTab";
import {
  parseMemory,
  parsePermissions,
  parseProjects,
  parseSettings,
  parseTestResult,
  parseVoice,
  parseVoiceModels,
  parseTtsVoices,
  type MemoryPayload,
  type PermissionsPayload,
  type ProjectsPayload,
  type SettingsPayload,
  type TestResult,
  type VoiceModels,
  type TtsVoices,
  type VoicePayload,
} from "./types";

type TabId = "brain" | "voice" | "projects" | "memory" | "permissions" | "guide";

const TABS: { id: TabId; label: string }[] = [
  { id: "brain", label: "Otak AI" },
  { id: "voice", label: "Suara" },
  { id: "projects", label: "Proyek" },
  { id: "memory", label: "Memori" },
  { id: "permissions", label: "Izin" },
];

const GUIDE_SEEN = "xena_guide_seen";

// Jendela Pengaturan Xena (window Tauri terpisah). Tab lain menyusul di step masing-masing.
export default function XenaSettingsWindow() {
  // Pertama kali dibuka: langsung ke Panduan.
  const [tab, setTab] = useState<TabId>(() => (localStorage.getItem(GUIDE_SEEN) ? "brain" : "guide"));
  useEffect(() => localStorage.setItem(GUIDE_SEEN, "1"), []);
  const [settings, setSettings] = useState<SettingsPayload | null>(null);
  const [permissions, setPermissions] = useState<PermissionsPayload | null>(null);
  const [projects, setProjects] = useState<ProjectsPayload | null>(null);
  const [memory, setMemory] = useState<MemoryPayload | null>(null);
  const [voice, setVoice] = useState<VoicePayload | null>(null);
  const [voiceModels, setVoiceModels] = useState<VoiceModels | null>(null);
  const [ttsVoices, setTtsVoices] = useState<TtsVoices | null>(null);
  const [testResult, setTestResult] = useState<TestResult | null>(null);
  const [savedTick, setSavedTick] = useState(0);
  const [error, setError] = useState<{ context: string; message: string } | null>(null);
  const [freedNote, setFreedNote] = useState<string | null>(null);

  const onEvent = useCallback((msg: Record<string, unknown>) => {
    switch (msg.type) {
      case "settings": {
        const parsed = parseSettings(msg);
        if (parsed) {
          setSettings(parsed);
          setError(null);
        }
        if (typeof msg.saved_id === "string") setSavedTick((t) => t + 1);
        break;
      }
      case "permissions": {
        const parsed = parsePermissions(msg);
        if (parsed) setPermissions(parsed);
        break;
      }
      case "projects": {
        const parsed = parseProjects(msg);
        if (parsed) {
          setProjects(parsed);
          setError(null);
        }
        break;
      }
      case "tts_voices":
        setTtsVoices(parseTtsVoices(msg));
        break;
      case "voice_models":
        setVoiceModels(parseVoiceModels(msg));
        break;
      case "voice": {
        const parsed = parseVoice(msg);
        if (parsed) {
          setVoice(parsed);
          setError(null);
        }
        break;
      }
      case "memory": {
        const parsed = parseMemory(msg);
        if (parsed) {
          setMemory(parsed);
          setError(null);
        }
        break;
      }
      case "provider_test_result": {
        const parsed = parseTestResult(msg);
        if (parsed) setTestResult(parsed);
        break;
      }
      case "error":
        if (typeof msg.message === "string") {
          setError({ context: typeof msg.context === "string" ? msg.context : "", message: msg.message });
        }
        break;
      case "ram_freed": {
        const names = Array.isArray(msg.models) ? (msg.models as string[]) : [];
        setFreedNote(names.length ? `RAM dibebaskan: ${names.join(", ")}` : "Tidak ada model yang sedang termuat.");
        break;
      }
    }
  }, []);

  const { status, send } = useXena(onEvent, "settings");
  const connected = status !== "offline";

  useEffect(() => {
    if (!connected) return;
    send({ type: "settings_get" });
    send({ type: "permissions_get" });
    send({ type: "projects_get" });
    send({ type: "memory_get" });
    send({ type: "voice_get" });
  }, [connected, send]);

  useEffect(() => {
    if (!freedNote) return;
    const timer = window.setTimeout(() => setFreedNote(null), 5000);
    return () => window.clearTimeout(timer);
  }, [freedNote]);

  const title = tab === "guide" ? "Panduan" : (TABS.find((t) => t.id === tab)?.label ?? "");

  return (
    <div className="xena-settings-root">
      <aside className="xena-settings-rail">
        <div className="xena-settings-brand">
          <XenaCat status={connected ? "idle" : "offline"} size={32} detail />
          <strong>Xena</strong>
        </div>
        <nav>
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              className={`xena-rail-item${tab === t.id ? " active" : ""}`}
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>
        <button
          type="button"
          className={`xena-rail-help${tab === "guide" ? " active" : ""}`}
          title="Panduan langkah demi langkah"
          aria-label="Panduan"
          onClick={() => setTab("guide")}
        >
          ?
        </button>
        <div className="xena-settings-conn">
          <span className="xena-status-dot" data-status={connected ? "idle" : "offline"} />
          {connected ? "Terhubung" : "Terputus"}
        </div>
      </aside>

      <main className="xena-settings-main">
        <h1>{title}</h1>
        {tab === "brain" &&
          (settings ? (
            <ProvidersTab
              settings={settings}
              send={send}
              testResult={testResult}
              savedTick={savedTick}
              error={error}
              freedNote={freedNote}
              connected={connected}
            />
          ) : (
            <div className="xena-set-empty">
              {connected ? "Memuat pengaturan…" : "Server Xena belum jalan. Jalankan dulu, lalu pengaturan akan terisi."}
            </div>
          ))}
        {tab === "projects" && <ProjectsTab projects={projects} send={send} connected={connected} error={error} />}
        {tab === "voice" && <VoiceTab voice={voice} models={voiceModels} ttsVoices={ttsVoices} send={send} connected={connected} error={error} />}
        {tab === "memory" && <MemoryTab memory={memory} send={send} connected={connected} error={error} />}
        {tab === "guide" && (
          <GuideTab connected={connected} settings={settings} voice={voice} projects={projects} memory={memory} open={setTab} />
        )}
        {tab === "permissions" && <PermissionsTab permissions={permissions} send={send} connected={connected} />}
      </main>
    </div>
  );
}
