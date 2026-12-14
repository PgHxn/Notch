import type { XenaStatus } from "../../hooks/useXena";

export interface XenaMessage {
  id: number;
  role: "user" | "assistant" | "notice";
  text: string;
}

export type ApprovalDecision = "once" | "always" | "deny";

export interface XenaApproval {
  id: string;
  tier: 2 | 3;
  title: string;
  preview: string;
  cwd?: string;
  /** Peringatan merah (Tier 3 berisiko). */
  danger?: string;
}

export interface BrainStatus {
  mode: "cloud" | "ollama" | "none";
  label: string;
  /** true = belum ada otak AI dan pengguna belum menunda penyiapan. */
  needsSetup: boolean;
}

export interface XenaNotice {
  id: number;
  text: string;
}

export interface XenaUiState {
  /** Menimpa status koneksi (dipakai simulasi). */
  override: XenaStatus | null;
  /** Transkrip satu baris untuk HUD. */
  transcript: string;
  messages: XenaMessage[];
  approval: XenaApproval | null;
  brain: BrainStatus;
  /** Pemberitahuan singkat yang tampil sementara di Now Bar. */
  notice: XenaNotice | null;
  /** true = balasan hanya teks (suara dibisukan). */
  muted: boolean;
}

export const initialUi: XenaUiState = {
  override: null,
  transcript: "",
  messages: [],
  approval: null,
  brain: { mode: "none", label: "Menghubungkan…", needsSetup: false },
  notice: null,
  muted: false,
};

export type XenaAction =
  | { type: "override"; status: XenaStatus | null }
  | { type: "transcript"; text: string }
  | { type: "message"; role: "user" | "assistant"; text: string }
  | { type: "notice"; text: string }
  | { type: "notice_clear"; id: number }
  | { type: "brain"; brain: BrainStatus }
  | { type: "muted"; muted: boolean }
  | { type: "approval"; approval: XenaApproval }
  | { type: "approval_done"; id?: string }
  | { type: "reset" };

const MAX_MESSAGES = 30;
let nextId = 1;

function append(state: XenaUiState, role: XenaMessage["role"], text: string): XenaMessage[] {
  return [...state.messages, { id: nextId++, role, text }].slice(-MAX_MESSAGES);
}

export function xenaReducer(state: XenaUiState, action: XenaAction): XenaUiState {
  switch (action.type) {
    case "override":
      return { ...state, override: action.status };
    case "transcript":
      return { ...state, transcript: action.text };
    case "message":
      return { ...state, messages: append(state, action.role, action.text) };
    case "notice":
      return {
        ...state,
        messages: append(state, "notice", action.text),
        notice: { id: nextId++, text: action.text },
      };
    case "notice_clear":
      return state.notice?.id === action.id ? { ...state, notice: null } : state;
    case "brain":
      return { ...state, brain: action.brain };
    case "muted":
      return state.muted === action.muted ? state : { ...state, muted: action.muted };
    case "approval":
      return { ...state, approval: action.approval };
    case "approval_done":
      if (action.id && state.approval && state.approval.id !== action.id) return state;
      return { ...state, approval: null };
    case "reset":
      return { ...initialUi, brain: state.brain, muted: state.muted };
  }
}

/** Ubah pesan WebSocket dari server menjadi aksi UI (null = diabaikan). */
export function actionFromServer(msg: Record<string, unknown>): XenaAction | null {
  switch (msg.type) {
    case "transcript":
      return typeof msg.text === "string" ? { type: "transcript", text: msg.text } : null;
    case "message":
      return (msg.role === "user" || msg.role === "assistant") && typeof msg.text === "string"
        ? { type: "message", role: msg.role, text: msg.text }
        : null;
    case "notice":
      return typeof msg.text === "string" ? { type: "notice", text: msg.text } : null;
    case "brain_status":
      if (msg.mode !== "cloud" && msg.mode !== "ollama" && msg.mode !== "none") return null;
      return {
        type: "brain",
        brain: {
          mode: msg.mode,
          label: typeof msg.label === "string" ? msg.label : "",
          needsSetup: msg.needs_setup === true,
        },
      };
    case "approval_request": {
      const a = msg as Partial<XenaApproval>;
      if (typeof a.id !== "string" || typeof a.title !== "string" || typeof a.preview !== "string") return null;
      return {
        type: "approval",
        approval: {
          id: a.id,
          tier: a.tier === 3 ? 3 : 2,
          title: a.title,
          preview: a.preview,
          cwd: typeof a.cwd === "string" ? a.cwd : undefined,
          danger: typeof a.danger === "string" ? a.danger : undefined,
        },
      };
    }
    case "approval_cancel":
      return { type: "approval_done", id: typeof msg.id === "string" ? msg.id : undefined };
    default:
      return null;
  }
}
