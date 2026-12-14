import { useEffect, useRef, useState } from "react";
import { Mic, SendHorizontal, Settings, Volume2, VolumeX } from "lucide-react";
import type { XenaStatus } from "../../hooks/useXena";
import XenaApprovalCard from "./XenaApprovalCard";
import type { CoreStatus } from "./useXenaCore";
import type { ApprovalDecision, BrainStatus, XenaApproval, XenaMessage } from "./xenaState";

interface Props {
  status: XenaStatus;
  brain: BrainStatus;
  messages: XenaMessage[];
  approval: XenaApproval | null;
  onSend: (text: string) => void;
  onDecision: (decision: ApprovalDecision) => void;
  onFocusChange: (focused: boolean) => void;
  onOpenSettings: () => void;
  onDismissSetup: () => void;
  muted: boolean;
  onToggleMute: () => void;
  /** Versi pasangan: server belum disiapkan atau sedang disiapkan. */
  core: CoreStatus | null;
  onSetupCore: () => void;
}

const STATUS_TEXT: Record<XenaStatus, string> = {
  offline: "Terputus",
  idle: "Siap",
  listening: "Mendengarkan",
  thinking: "Berpikir",
  speaking: "Berbicara",
  awaiting_approval: "Menunggu izin",
};

export default function XenaPanel({
  status,
  brain,
  messages,
  approval,
  onSend,
  onDecision,
  onFocusChange,
  onOpenSettings,
  onDismissSetup,
  muted,
  onToggleMute,
  core,
  onSetupCore,
}: Props) {
  const [draft, setDraft] = useState("");
  const listRef = useRef<HTMLDivElement | null>(null);
  const thinking = status === "thinking";
  const offline = status === "offline";

  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages.length, approval, thinking]);

  // Pastikan kunci auto-collapse dilepas jika panel ditutup saat input masih fokus.
  useEffect(() => () => onFocusChange(false), [onFocusChange]);

  const submit = () => {
    const text = draft.trim();
    if (!text || offline) return;
    onSend(text);
    setDraft("");
  };

  return (
    <div className="xena-panel" onClick={(e) => e.stopPropagation()}>
      <div className="xena-panel-bar">
        <span className="xena-status-dot" data-status={status} />
        <span className="xena-status-text">{STATUS_TEXT[status]}</span>
        <span className={`xena-brain-pill mode-${offline ? "none" : brain.mode}`} title={brain.label}>
          {offline ? "Server Xena belum jalan" : brain.label}
        </span>
        <button
          type="button"
          className="xena-gear"
          onClick={onToggleMute}
          title={muted ? "Suara dibisukan: balasan hanya teks. Klik untuk menyalakan." : "Suara menyala. Klik untuk membisukan (balasan hanya teks)."}
          aria-label={muted ? "Nyalakan suara Xena" : "Bisukan suara Xena"}
          aria-pressed={muted}
        >
          {muted ? <VolumeX size={13} /> : <Volume2 size={13} />}
        </button>
        <button type="button" className="xena-gear" onClick={onOpenSettings} title="Pengaturan Xena" aria-label="Pengaturan Xena">
          <Settings size={13} />
        </button>
      </div>

      {approval ? (
        <XenaApprovalCard approval={approval} onDecision={onDecision} />
      ) : (
        <div className="xena-messages" ref={listRef}>
          {core && (
            <div className="xena-setup">
              {core.state === "missing" && <span>Xena perlu disiapkan sekali. Ia mengunduh sekitar 150 MB, jadi butuh internet.</span>}
              {(core.state === "setting_up" || core.state === "starting") && (
                <span>
                  Menyiapkan Xena… {core.total > 0 ? `(${core.step}/${core.total}) ` : ""}
                  {core.message}
                </span>
              )}
              {core.state === "error" && <span>{core.message}</span>}
              {(core.state === "missing" || core.state === "error") && (
                <div className="xena-setup-actions">
                  <button type="button" className="xena-btn primary" onClick={onSetupCore}>
                    {core.state === "error" ? "Coba lagi" : "Siapkan Xena"}
                  </button>
                </div>
              )}
            </div>
          )}
          {brain.needsSetup && !offline && (
            <div className="xena-setup">
              <span>Belum ada otak AI. Tambahkan provider atau pasang Ollama.</span>
              <div className="xena-setup-actions">
                <button type="button" className="xena-btn primary" onClick={onOpenSettings}>
                  Atur Sekarang
                </button>
                <button type="button" className="xena-btn" onClick={onDismissSetup}>
                  Nanti saja
                </button>
              </div>
            </div>
          )}
          {messages.length === 0 && !brain.needsSetup && !core ? (
            <div className="xena-empty">Halo, ada yang bisa saya bantu?</div>
          ) : (
            messages.map((m) => (
              <div key={m.id} className={`xena-msg ${m.role}`}>
                {m.text}
              </div>
            ))
          )}
          {thinking && (
            <div className="xena-msg assistant xena-typing" aria-label="Xena sedang berpikir">
              <span />
              <span />
              <span />
            </div>
          )}
        </div>
      )}

      <div className="xena-input-row">
        <input
          className="xena-input"
          type="text"
          value={draft}
          placeholder={offline ? "Server Xena belum jalan" : "Ketik pesan untuk Xena…"}
          disabled={Boolean(approval) || offline}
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
          disabled={!draft.trim() || Boolean(approval) || offline}
          onClick={submit}
          aria-label="Kirim"
        >
          <SendHorizontal size={14} />
        </button>
      </div>
    </div>
  );
}
