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
