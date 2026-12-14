export interface PresetInfo {
  preset: string;
  kind: string;
  name: string;
  base_url: string;
  default_model: string;
  needs_key: boolean;
  key_url: string | null;
  note: string | null;
}

export interface ProviderInfo {
  id: string;
  kind: string;
  name: string;
  base_url: string;
  model: string;
  needs_key: boolean;
  preset: string | null;
  has_key: boolean;
}

export interface OllamaInfo {
  detected: boolean;
  models: { name: string; size: number }[];
  loaded: string[];
}

export interface SettingsPayload {
  providers: ProviderInfo[];
  active_id: string | null;
  presets: PresetInfo[];
  fallback_to_ollama: boolean;
  ollama_model: string;
  onboarding_dismissed: boolean;
  ollama: OllamaInfo;
}

export interface TestResult {
  request_id: string;
  ok: boolean;
  message: string;
  models: string[];
  model_ok?: boolean;
}

export interface PermissionAction {
  id: string;
  tier: 1 | 2 | 3;
  title: string;
  always: boolean;
}

export interface PermissionsPayload {
  actions: PermissionAction[];
}

export type Send = (payload: object) => void;

export function parsePermissions(msg: Record<string, unknown>): PermissionsPayload | null {
  if (!Array.isArray(msg.actions)) return null;
  const actions: PermissionAction[] = [];
  for (const raw of msg.actions) {
    const a = raw as Partial<PermissionAction> | null;
    if (!a || typeof a.id !== "string" || typeof a.title !== "string") continue;
    const tier = a.tier === 2 || a.tier === 3 ? a.tier : 1;
    actions.push({ id: a.id, tier, title: a.title, always: a.always === true });
  }
  return { actions };
}

export function parseSettings(msg: Record<string, unknown>): SettingsPayload | null {
  if (!Array.isArray(msg.providers) || !Array.isArray(msg.presets) || typeof msg.ollama !== "object" || !msg.ollama) {
    return null;
  }
  return msg as unknown as SettingsPayload;
}

export function parseTestResult(msg: Record<string, unknown>): TestResult | null {
  if (typeof msg.request_id !== "string" || typeof msg.ok !== "boolean" || typeof msg.message !== "string") return null;
  return {
    request_id: msg.request_id,
    ok: msg.ok,
    message: msg.message,
    models: Array.isArray(msg.models) ? msg.models.filter((m): m is string => typeof m === "string") : [],
    model_ok: msg.model_ok !== false,
  };
}

export interface ProjectItem {
  name: string;
  path: string;
  exists: boolean;
}

export interface ProjectsPayload {
  projects: ProjectItem[];
}

export function parseProjects(msg: Record<string, unknown>): ProjectsPayload | null {
  if (!Array.isArray(msg.projects)) return null;
  const projects: ProjectItem[] = [];
  for (const raw of msg.projects) {
    const p = raw as Partial<ProjectItem> | null;
    if (!p || typeof p.name !== "string" || typeof p.path !== "string") continue;
    projects.push({ name: p.name, path: p.path, exists: p.exists !== false });
  }
  return { projects };
}

export interface MemoryItem {
  id: number;
  category: string;
  text: string;
  createdAt: number;
  isNew: boolean;
}

export interface MemoryPayload {
  items: MemoryItem[];
  labels: Record<string, string>;
  maxItems: number;
  noCloud: boolean;
}

export function parseMemory(msg: Record<string, unknown>): MemoryPayload | null {
  if (!Array.isArray(msg.items)) return null;
  const items: MemoryItem[] = [];
  for (const raw of msg.items) {
    const m = raw as Record<string, unknown> | null;
    if (!m || typeof m.id !== "number" || typeof m.category !== "string" || typeof m.text !== "string") continue;
    items.push({
      id: m.id,
      category: m.category,
      text: m.text,
      createdAt: typeof m.created_at === "number" ? m.created_at : 0,
      isNew: m.is_new === true,
    });
  }
  const labels: Record<string, string> = {};
  if (msg.labels && typeof msg.labels === "object") {
    for (const [k, v] of Object.entries(msg.labels as Record<string, unknown>)) if (typeof v === "string") labels[k] = v;
  }
  return { items, labels, maxItems: typeof msg.max_items === "number" ? msg.max_items : 0, noCloud: msg.no_cloud === true };
}

export interface VoicePayload {
  shortcut: string;
  mic: string | null;
  sttModel: string;
  sttModels: string[];
  devices: string[];
  enabled: boolean;
  stt: { state: string; downloaded: boolean; error: string | null };
  pttError: string | null;
  engine: "local" | "api";
  apiProvider: string | null;
  apiProviders: { id: string; name: string }[];
  apiModel: string;
  apiDefaultModel: string;
  apiDailyMinutes: number;
  api: { ready: boolean; provider: string | null; problem: string | null; usedSeconds: number; limitSeconds: number; cooldown: boolean };
  tts: TtsInfo;
  voiceprint: VoiceprintInfo | null;
}

export interface VoiceprintInfo {
  model: { state: string; downloaded: boolean; error: string | null };
  enrolled: boolean;
  enabled: boolean;
  strictness: string;
  pending: number;
  minSamples: number;
  maxSamples: number;
  recording: boolean;
  lastScore: number | null;
  lastOk: boolean | null;
  threshold: number | null;
  message: string | null;
}

export type VendorName = "elevenlabs" | "cartesia";

export interface VendorInfo {
  label: string;
  models: string[];
  model: string;
  voice: string;
  hasKey: boolean;
  problem: string | null;
  cooldown: boolean;
}

export interface TtsVoices {
  vendor: string;
  voices: { id: string; name: string }[];
  message: string | null;
}

export function parseTtsVoices(msg: Record<string, unknown>): TtsVoices {
  const raw = Array.isArray(msg.voices) ? (msg.voices as Record<string, unknown>[]) : [];
  return {
    vendor: typeof msg.vendor === "string" ? msg.vendor : "",
    voices: raw.filter((v) => v && typeof v.id === "string" && typeof v.name === "string").map((v) => ({ id: v.id as string, name: v.name as string })),
    message: typeof msg.message === "string" ? msg.message : null,
  };
}

function parseVendors(raw: unknown): Partial<Record<VendorName, VendorInfo>> {
  const all = (raw ?? {}) as Record<string, unknown>;
  const out: Partial<Record<VendorName, VendorInfo>> = {};
  for (const name of ["elevenlabs", "cartesia"] as const) {
    const v = all[name] as Record<string, unknown> | undefined;
    if (!v) continue;
    out[name] = {
      label: typeof v.label === "string" ? v.label : name,
      models: Array.isArray(v.models) ? v.models.filter((m): m is string => typeof m === "string") : [],
      model: typeof v.model === "string" ? v.model : "",
      voice: typeof v.voice === "string" ? v.voice : "",
      hasKey: v.has_key === true,
      problem: typeof v.problem === "string" ? v.problem : null,
      cooldown: v.cooldown === true,
    };
  }
  return out;
}

export interface TtsInfo {
  vendors: Partial<Record<VendorName, VendorInfo>>;
  usedChars: number;
  muted: boolean;
  engine: "edge" | "api" | "offline" | VendorName;
  voice: string;
  voices: string[];
  readAll: boolean;
  provider: string | null;
  model: string;
  defaultModel: string;
  apiVoice: string;
  dailyChars: number;
  api: { ready: boolean; problem: string | null; usedChars: number; limitChars: number; cooldown: boolean };
  offline: { checked: boolean; voice: string | null };
}

export interface VoiceModels {
  kind: "stt" | "tts";
  providerId: string | null;
  models: string[];
  filtered: boolean;
  message: string | null;
}

export function parseVoiceModels(msg: Record<string, unknown>): VoiceModels {
  return {
    kind: msg.kind === "tts" ? "tts" : "stt",
    providerId: typeof msg.provider_id === "string" ? msg.provider_id : null,
    models: Array.isArray(msg.models) ? msg.models.filter((m): m is string => typeof m === "string") : [],
    filtered: msg.filtered === true,
    message: typeof msg.message === "string" ? msg.message : null,
  };
}

function parseTts(raw: unknown): TtsInfo {
  const t = (raw ?? {}) as Record<string, unknown>;
  const api = (t.api ?? {}) as Record<string, unknown>;
  const off = (t.offline ?? {}) as Record<string, unknown>;
  const num = (v: unknown) => (typeof v === "number" ? v : 0);
  return {
    muted: t.muted === true,
    vendors: parseVendors(t.vendors),
    usedChars: num(t.used_chars),
    engine: t.engine === "api" || t.engine === "offline" || t.engine === "elevenlabs" || t.engine === "cartesia" ? t.engine : "edge",
    voice: typeof t.voice === "string" ? t.voice : "",
    voices: Array.isArray(t.voices) ? t.voices.filter((v): v is string => typeof v === "string") : [],
    readAll: t.read_all === true,
    provider: typeof t.provider === "string" ? t.provider : null,
    model: typeof t.model === "string" ? t.model : "",
    defaultModel: typeof t.default_model === "string" ? t.default_model : "",
    apiVoice: typeof t.api_voice === "string" ? t.api_voice : "",
    dailyChars: typeof t.daily_chars === "number" ? t.daily_chars : 5000,
    api: {
      ready: api.ready === true,
      problem: typeof api.problem === "string" ? api.problem : null,
      usedChars: num(api.used_chars),
      limitChars: num(api.limit_chars),
      cooldown: api.cooldown === true,
    },
    offline: { checked: off.checked === true, voice: typeof off.voice === "string" ? off.voice : null },
  };
}

function parseVoiceprint(raw: unknown): VoiceprintInfo | null {
  const v = (raw ?? {}) as Record<string, unknown>;
  if (v.available !== true) return null;
  const model = (v.model ?? {}) as Record<string, unknown>;
  const num = (x: unknown) => (typeof x === "number" ? x : null);
  return {
    model: {
      state: typeof model.state === "string" ? model.state : "idle",
      downloaded: model.downloaded === true,
      error: typeof model.error === "string" ? model.error : null,
    },
    enrolled: v.enrolled === true,
    enabled: v.enabled === true,
    strictness: typeof v.strictness === "string" ? v.strictness : "normal",
    pending: num(v.pending) ?? 0,
    minSamples: num(v.min_samples) ?? 3,
    maxSamples: num(v.max_samples) ?? 5,
    recording: v.recording === true,
    lastScore: num(v.last_score),
    lastOk: typeof v.last_ok === "boolean" ? v.last_ok : null,
    threshold: num(v.threshold),
    message: typeof v.message === "string" ? v.message : null,
  };
}

export function parseVoice(msg: Record<string, unknown>): VoicePayload | null {
  if (typeof msg.shortcut !== "string") return null;
  const stt = (msg.stt ?? {}) as Record<string, unknown>;
  const api = (msg.api ?? {}) as Record<string, unknown>;
  const strings = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
  return {
    shortcut: msg.shortcut,
    mic: typeof msg.mic === "string" ? msg.mic : null,
    sttModel: typeof msg.stt_model === "string" ? msg.stt_model : "base",
    sttModels: strings(msg.stt_models),
    devices: strings(msg.devices),
    enabled: msg.enabled === true,
    stt: {
      state: typeof stt.state === "string" ? stt.state : "idle",
      downloaded: stt.downloaded === true,
      error: typeof stt.error === "string" ? stt.error : null,
    },
    pttError: typeof msg.ptt_error === "string" ? msg.ptt_error : null,
    engine: msg.engine === "api" ? "api" : "local",
    apiProvider: typeof msg.api_provider === "string" ? msg.api_provider : null,
    apiProviders: Array.isArray(msg.api_providers)
      ? (msg.api_providers as Record<string, unknown>[])
          .filter((p) => p && typeof p.id === "string" && typeof p.name === "string")
          .map((p) => ({ id: p.id as string, name: p.name as string }))
      : [],
    apiModel: typeof msg.api_model === "string" ? msg.api_model : "",
    apiDefaultModel: typeof msg.api_default_model === "string" ? msg.api_default_model : "",
    apiDailyMinutes: typeof msg.api_daily_minutes === "number" ? msg.api_daily_minutes : 30,
    tts: parseTts(msg.tts),
    voiceprint: parseVoiceprint(msg.voiceprint),
    api: {
      ready: api.ready === true,
      provider: typeof api.provider === "string" ? api.provider : null,
      problem: typeof api.problem === "string" ? api.problem : null,
      usedSeconds: typeof api.used_seconds === "number" ? api.used_seconds : 0,
      limitSeconds: typeof api.limit_seconds === "number" ? api.limit_seconds : 0,
      cooldown: api.cooldown === true,
    },
  };
}
