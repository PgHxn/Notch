import { COMMANDS, type LaptopNotification, type MediaInfo, type TodoItem, type TodoPriority } from "../../types";
import { sortTodos } from "../../hooks/useTodos";
import type { IslandHost } from "../Island/xenaSlot";

/**
 * Menjalankan aksi dari Xena Core di notch lewat Tauri `invoke` (fitur native yang sudah ada)
 * dan state IslandCore. Argumen sudah divalidasi Xena Core; di sini diperiksa sekali lagi.
 */

export type Invoke = <T>(cmd: string, args?: Record<string, unknown>) => Promise<T>;

export interface ExecDeps {
  invoke: Invoke;
  host: IslandHost | null;
  storage?: Pick<Storage, "getItem">;
  now?: () => number;
}

export type ExecResult = { ok: true; data: Record<string, unknown> } | { ok: false; error: string };

interface AudioStatus {
  volume: number;
  is_muted: boolean;
}

const WEATHER_KEY = "windows_island_weather_data";
const MAX_TODOS = 25;
const MAX_NOTIFICATIONS = 8;
const PRIORITIES: TodoPriority[] = ["low", "medium", "high"];

/** Kegagalan yang pesannya aman ditampilkan ke pengguna. */
class ActionFailure extends Error {}

function fail(message: string): never {
  throw new ActionFailure(message);
}

function clip(value: unknown, limit: number): string {
  const text = String(value ?? "").replace(/\s+/g, " ").trim();
  return text.length <= limit ? text : `${text.slice(0, limit - 1).trimEnd()}…`;
}

function int(value: unknown, low: number, high: number, name: string): number {
  if (typeof value !== "number" || !Number.isFinite(value)) fail(`Argumen "${name}" tidak valid.`);
  return Math.max(low, Math.min(high, Math.round(value)));
}

function bool(value: unknown, name: string): boolean {
  if (typeof value !== "boolean") fail(`Argumen "${name}" harus true atau false.`);
  return value;
}

function requireHost(host: IslandHost | null): IslandHost {
  if (!host) fail("Daftar tugas belum siap. Coba lagi sebentar.");
  return host;
}

async function readVolume(invoke: Invoke, fallback: number): Promise<{ volume: number; muted: boolean }> {
  try {
    const st = await invoke<AudioStatus>(COMMANDS.GET_LAPTOP_VOLUME);
    if (st && typeof st.volume === "number") return { volume: st.volume, muted: Boolean(st.is_muted) };
  } catch {
    // Pembacaan ulang gagal: pakai nilai yang diminta.
  }
  return { volume: fallback, muted: false };
}

async function setVolume(invoke: Invoke, level: number): Promise<Record<string, unknown>> {
  const ok = await invoke<boolean>(COMMANDS.SET_LAPTOP_VOLUME, { level });
  if (!ok) fail("Windows menolak perubahan volume.");
  return { ...(await readVolume(invoke, level)) };
}

async function pressMedia(invoke: Invoke, command: string): Promise<Record<string, unknown>> {
  const ok = await invoke<boolean>(command);
  if (!ok) fail("Tidak ada pemutar media yang aktif.");
  return {};
}

type Handler = (args: Record<string, unknown>, deps: ExecDeps) => Promise<Record<string, unknown>>;

const HANDLERS = new Map<string, Handler>([
  [
    // Dipakai server di sekitar cuplikan layar. Bukan aksi yang bisa diminta model AI.
    "screen.exclude",
    async (args, { invoke }) => {
      await invoke("xena_exclude_from_capture", { excluded: bool(args.on, "on") });
      return {};
    },
  ],
  [
    "controls.get",
    async (_args, { invoke }) => {
      const [vol, brightness, nightLight, dnd] = await Promise.all([
        invoke<AudioStatus>(COMMANDS.GET_LAPTOP_VOLUME),
        invoke<number>(COMMANDS.GET_LAPTOP_BRIGHTNESS),
        invoke<boolean>(COMMANDS.GET_NIGHT_LIGHT),
        invoke<boolean>(COMMANDS.GET_DO_NOT_DISTURB),
      ]);
      return { volume: vol.volume, muted: Boolean(vol.is_muted), brightness, night_light: nightLight, dnd };
    },
  ],
  [
    "media.now_playing",
    async (_args, { invoke }) => {
      const m = await invoke<MediaInfo>(COMMANDS.GET_MEDIA_INFO);
      return {
        has_session: Boolean(m?.hasSession),
        title: clip(m?.title, 120),
        artist: clip(m?.artist, 80),
        playing: Boolean(m?.isPlaying),
        app: clip(m?.appName, 40),
      };
    },
  ],
  [
    "weather.current",
    async (_args, { storage = localStorage, now = Date.now }) => {
      let data: Record<string, unknown> | null = null;
      try {
        const raw = storage.getItem(WEATHER_KEY);
        data = raw ? (JSON.parse(raw) as Record<string, unknown>) : null;
      } catch {
        data = null;
      }
      if (!data || typeof data.temp !== "number") fail("Data cuaca belum tersedia.");
      const updated = typeof data.lastUpdated === "number" && data.lastUpdated > 0 ? data.lastUpdated : null;
      return {
        city: clip(data.city, 40),
        temp: Math.round(data.temp),
        condition: clip(data.condition, 30),
        updated_min_ago: updated === null ? null : Math.max(0, Math.round((now() - updated) / 60000)),
      };
    },
  ],
  [
    "todo.list",
    async (_args, { host }) => {
      const items = sortTodos(requireHost(host).todos.list()).slice(0, MAX_TODOS);
      return {
        items: items.map((t) => ({
          text: clip(t.text, 120),
          done: t.done,
          priority: t.priority,
          due_ms: t.due,
          has_time: Boolean(t.hasTime),
        })),
      };
    },
  ],
  [
    "notifications.list",
    async (_args, { invoke }) => {
      const all = await invoke<LaptopNotification[]>(COMMANDS.GET_LAPTOP_NOTIFICATIONS);
      const list = Array.isArray(all) ? all : [];
      return {
        total: list.length,
        items: list.slice(0, MAX_NOTIFICATIONS).map((n) => ({
          app: clip(n.appName, 30),
          title: clip(n.title, 80),
          message: clip(n.message, 160),
          time: clip(n.time, 20),
          unread: Boolean(n.unread),
        })),
      };
    },
  ],
  ["volume.set", (args, { invoke }) => setVolume(invoke, int(args.level, 0, 100, "level"))],
  [
    "volume.adjust",
    async (args, { invoke }) => {
      const delta = int(args.delta, -100, 100, "delta");
      const current = await invoke<AudioStatus>(COMMANDS.GET_LAPTOP_VOLUME);
      if (!current || typeof current.volume !== "number") fail("Volume saat ini tidak terbaca.");
      return setVolume(invoke, Math.max(0, Math.min(100, current.volume + delta)));
    },
  ],
  [
    "volume.mute",
    async (args, { invoke }) => {
      const current = await invoke<AudioStatus>(COMMANDS.GET_LAPTOP_VOLUME);
      if (!current) fail("Status suara tidak terbaca.");
      const want = typeof args.muted === "boolean" ? args.muted : !current.is_muted;
      if (want !== Boolean(current.is_muted)) await invoke<boolean>(COMMANDS.TOGGLE_LAPTOP_MUTE);
      // Rust hanya menyediakan toggle, jadi keadaan akhir dibaca ulang.
      return { ...(await readVolume(invoke, current.volume)) };
    },
  ],
  [
    "brightness.set",
    async (args, { invoke }) => {
      const level = int(args.level, 0, 100, "level");
      const ok = await invoke<boolean>(COMMANDS.SET_LAPTOP_BRIGHTNESS, { level });
      if (!ok) fail("Layar ini tidak mendukung pengaturan kecerahan.");
      let brightness = level;
      try {
        const read = await invoke<number>(COMMANDS.GET_LAPTOP_BRIGHTNESS);
        if (typeof read === "number") brightness = read;
      } catch {
        // pakai nilai yang diminta
      }
      return { brightness };
    },
  ],
  [
    "night_light.set",
    async (args, { invoke }) => {
      const enabled = bool(args.enabled, "enabled");
      const current = await invoke<boolean>(COMMANDS.GET_NIGHT_LIGHT);
      if (current === enabled) return { enabled };
      return { enabled: Boolean(await invoke<boolean>(COMMANDS.TOGGLE_NIGHT_LIGHT)) };
    },
  ],
  [
    "dnd.set",
    async (args, { invoke }) => {
      const active = await invoke<boolean>(COMMANDS.SET_DO_NOT_DISTURB, { active: bool(args.enabled, "enabled") });
      return { enabled: Boolean(active) };
    },
  ],
  ["media.play_pause", (_args, { invoke }) => pressMedia(invoke, COMMANDS.MEDIA_TOGGLE_PLAY)],
  ["media.next", (_args, { invoke }) => pressMedia(invoke, COMMANDS.MEDIA_NEXT)],
  ["media.prev", (_args, { invoke }) => pressMedia(invoke, COMMANDS.MEDIA_PREV)],
  [
    "todo.add",
    async (args, { host }) => {
      const todos = requireHost(host).todos;
      const text = typeof args.text === "string" ? clip(args.text, 200) : "";
      if (!text) fail('Argumen "text" wajib diisi.');
      const priority = PRIORITIES.includes(args.priority as TodoPriority) ? (args.priority as TodoPriority) : "medium";
      const due = typeof args.due_ms === "number" && Number.isFinite(args.due_ms) ? args.due_ms : null;
      const hasTime = due !== null && args.has_time === true;
      todos.add({ text, priority, due, hasTime });
      return { due_ms: due, has_time: hasTime };
    },
  ],
  [
    "todo.complete",
    async (args, { host }) => {
      const todos = requireHost(host).todos;
      const query = typeof args.text === "string" ? clip(args.text, 200).toLowerCase() : "";
      if (!query) fail('Argumen "text" wajib diisi.');
      const open = todos.list().filter((t: TodoItem) => !t.done);
      const exact = open.filter((t) => t.text.toLowerCase() === query);
      const found = exact.length === 1 ? exact : open.filter((t) => t.text.toLowerCase().includes(query));
      if (found.length === 0) fail(`Tugas "${clip(query, 40)}" tidak ditemukan.`);
      if (found.length > 1) {
        const names = found.slice(0, 3).map((t) => `"${clip(t.text, 30)}"`).join(", ");
        fail(`Ada ${found.length} tugas yang cocok (${names}). Sebutkan lebih jelas.`);
      }
      todos.setDone(found[0].id, true);
      return { text: clip(found[0].text, 120) };
    },
  ],
]);

export async function executeAction(action: string, args: unknown, deps: ExecDeps): Promise<ExecResult> {
  const handler = HANDLERS.get(action);
  if (!handler) return { ok: false, error: `Notch belum mendukung aksi "${clip(action, 40)}".` };
  const safeArgs = args && typeof args === "object" && !Array.isArray(args) ? (args as Record<string, unknown>) : {};
  try {
    return { ok: true, data: await handler(safeArgs, deps) };
  } catch (err) {
    if (err instanceof ActionFailure) return { ok: false, error: err.message };
    return { ok: false, error: `Gagal menjalankan aksi: ${clip(err, 120)}` };
  }
}

/** Id aksi yang bisa dijalankan notch (dipakai tes dan pemeriksaan konsistensi). */
export const SUPPORTED_ACTIONS: readonly string[] = [...HANDLERS.keys()];
