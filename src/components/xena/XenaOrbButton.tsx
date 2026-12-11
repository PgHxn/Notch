import type { XenaStatus } from "../../hooks/useXena";

interface Props {
  status: XenaStatus;
  open: boolean;
  /** Tersambung ke server tetapi belum ada otak AI. */
  noBrain: boolean;
  onToggle: () => void;
}

const LABEL: Record<XenaStatus, string> = {
  offline: "Xena tidak terhubung",
  idle: "Xena siap",
  listening: "Xena mendengarkan",
  thinking: "Xena berpikir",
  speaking: "Xena berbicara",
  awaiting_approval: "Xena menunggu izin",
};

export default function XenaOrbButton({ status, open, noBrain, onToggle }: Props) {
  const idleNoBrain = noBrain && status === "idle";
  const label = idleNoBrain ? "Belum ada otak AI" : LABEL[status];
  return (
    <button
      type="button"
      className={`xena-orb ${open ? "is-open" : ""}`}
      data-status={idleNoBrain ? "no-brain" : status}
      title={label}
      aria-label={label}
      aria-pressed={open}
      onClick={(e) => {
        e.stopPropagation();
        onToggle();
      }}
    >
      <span className="xena-orb-core" />
    </button>
  );
}
