import type { XenaStatus } from "../../hooks/useXena";

export interface XenaMessage {
  id: number;
  role: "user" | "assistant";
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

export interface XenaUiState {
  /** Menimpa status koneksi (dipakai simulasi). */
  override: XenaStatus | null;
  /** Transkrip satu baris untuk HUD. */
  transcript: string;
  messages: XenaMessage[];
  approval: XenaApproval | null;
}

export const initialUi: XenaUiState = {
  override: null,
  transcript: "",
  messages: [],
  approval: null,
};

export type XenaAction =
  | { type: "override"; status: XenaStatus | null }
  | { type: "transcript"; text: string }
  | { type: "message"; role: XenaMessage["role"]; text: string }
  | { type: "approval"; approval: XenaApproval }
  | { type: "approval_done"; id?: string }
  | { type: "reset" };

const MAX_MESSAGES = 30;
let nextId = 1;

export function xenaReducer(state: XenaUiState, action: XenaAction): XenaUiState {
  switch (action.type) {
    case "override":
      return { ...state, override: action.status };
    case "transcript":
      return { ...state, transcript: action.text };
    case "message":
      return {
        ...state,
        messages: [...state.messages, { id: nextId++, role: action.role, text: action.text }].slice(-MAX_MESSAGES),
      };
    case "approval":
      return { ...state, approval: action.approval };
    case "approval_done":
      if (action.id && state.approval && state.approval.id !== action.id) return state;
      return { ...state, approval: null };
    case "reset":
      return initialUi;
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
