import type { XenaStatus } from "../../hooks/useXena";

interface Props {
  status: XenaStatus;
  open: boolean;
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

export default function XenaOrbButton({ status, open, onToggle }: Props) {
  return (
    <button
      type="button"
      className={`xena-orb ${open ? "is-open" : ""}`}
      data-status={status}
      title={LABEL[status]}
      aria-label={LABEL[status]}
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
