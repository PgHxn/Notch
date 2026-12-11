import { ShieldAlert, ShieldCheck } from "lucide-react";
import type { ApprovalDecision, XenaApproval } from "./xenaState";

interface Props {
  approval: XenaApproval;
  onDecision: (decision: ApprovalDecision) => void;
}

// Kartu izin Tier 2 (Sekali / Selalu / Tolak) dan Tier 3 (Sekali / Tolak, wajib tiap kali).
export default function XenaApprovalCard({ approval, onDecision }: Props) {
  const tier3 = approval.tier === 3;
  return (
    <div className={`xena-approval ${tier3 ? "tier-3" : "tier-2"}`} role="alertdialog" aria-label="Permintaan izin Xena">
      <div className="xena-approval-head">
        <span className="xena-approval-icon">{tier3 ? <ShieldAlert size={14} /> : <ShieldCheck size={14} />}</span>
        <span className="xena-approval-title">{approval.title}</span>
        <span className="xena-approval-tier">Tier {approval.tier}</span>
      </div>

      <pre className="xena-approval-preview">{approval.preview}</pre>
      {approval.cwd && <div className="xena-approval-cwd">Folder: {approval.cwd}</div>}
      {approval.danger && <div className="xena-approval-danger">{approval.danger}</div>}

      <div className="xena-approval-actions">
        <button type="button" className="xena-btn primary" onClick={() => onDecision("once")}>
          Izinkan Sekali
        </button>
        {!tier3 && (
          <button type="button" className="xena-btn" onClick={() => onDecision("always")}>
            Selalu Izinkan
          </button>
        )}
        <button type="button" className="xena-btn deny" onClick={() => onDecision("deny")}>
          Tolak
        </button>
      </div>
    </div>
  );
}
