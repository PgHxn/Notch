import { useEffect, useRef, useState } from "react";
import { Mic, SendHorizontal } from "lucide-react";
import type { XenaStatus } from "../../hooks/useXena";
import XenaApprovalCard from "./XenaApprovalCard";
import type { ApprovalDecision, XenaApproval, XenaMessage } from "./xenaState";

interface Props {
  status: XenaStatus;
  messages: XenaMessage[];
  approval: XenaApproval | null;
  onSend: (text: string) => void;
  onDecision: (decision: ApprovalDecision) => void;
  onFocusChange: (focused: boolean) => void;
}

const STATUS_TEXT: Record<XenaStatus, string> = {
  offline: "Terputus",
  idle: "Siap",
  listening: "Mendengarkan",
  thinking: "Berpikir",
  speaking: "Berbicara",
  awaiting_approval: "Menunggu izin",
};

export default function XenaPanel({ status, messages, approval, onSend, onDecision, onFocusChange }: Props) {
  const [draft, setDraft] = useState("");
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages.length, approval]);

  // Pastikan kunci auto-collapse dilepas jika panel ditutup saat input masih fokus.
  useEffect(() => () => onFocusChange(false), [onFocusChange]);

  const submit = () => {
    const text = draft.trim();
    if (!text) return;
    onSend(text);
    setDraft("");
  };

  return (
    <div className="xena-panel" onClick={(e) => e.stopPropagation()}>
      <div className="xena-panel-bar">
        <span className="xena-status-dot" data-status={status} />
        <span className="xena-status-text">{STATUS_TEXT[status]}</span>
        {/* Diisi indikator Cloud/Ollama di Step 3 */}
        <span className="xena-brain-pill">Belum ada otak AI</span>
      </div>

      {approval ? (
        <XenaApprovalCard approval={approval} onDecision={onDecision} />
      ) : (
        <div className="xena-messages" ref={listRef}>
          {messages.length === 0 ? (
            <div className="xena-empty">Halo, ada yang bisa saya bantu?</div>
          ) : (
            messages.map((m) => (
              <div key={m.id} className={`xena-msg ${m.role}`}>
                {m.text}
              </div>
            ))
          )}
        </div>
      )}

      <div className="xena-input-row">
        <input
          className="xena-input"
          type="text"
          value={draft}
          placeholder="Ketik pesan untuk Xena…"
          disabled={Boolean(approval)}
          onChange={(e) => setDraft(e.target.value)}
          onFocus={() => onFocusChange(true)}
          onBlur={() => onFocusChange(false)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.nativeEvent.isComposing) submit();
          }}
        />
        <button type="button" className="xena-icon-btn" disabled title="Push-to-Talk (Step 7)" aria-label="Mikrofon">
          <Mic size={14} />
        </button>
        <button
          type="button"
          className="xena-icon-btn send"
          disabled={!draft.trim() || Boolean(approval)}
          onClick={submit}
          aria-label="Kirim"
        >
          <SendHorizontal size={14} />
        </button>
      </div>
    </div>
  );
}
