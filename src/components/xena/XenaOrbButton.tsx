import { useRef } from "react";
import type { XenaStatus } from "../../hooks/useXena";
import XenaCat from "./XenaCat";

/** Tahan orb selama ini = bicara (alternatif mouse untuk tombol PTT); klik singkat tetap membuka panel. */
const HOLD_MS = 350;

interface Props {
  status: XenaStatus;
  open: boolean;
  /** Tersambung ke server tetapi belum ada otak AI. */
  noBrain: boolean;
  onToggle: () => void;
  onHoldStart?: () => void;
  onHoldEnd?: () => void;
}

const LABEL: Record<XenaStatus, string> = {
  offline: "Xena tidak terhubung",
  idle: "Xena siap",
  listening: "Xena mendengarkan",
  thinking: "Xena berpikir",
  speaking: "Xena berbicara",
  awaiting_approval: "Xena menunggu izin",
};

export default function XenaOrbButton({ status, open, noBrain, onToggle, onHoldStart, onHoldEnd }: Props) {
  const timer = useRef<number | undefined>(undefined);
  const holding = useRef(false);
  const suppressClick = useRef(false);

  const endHold = () => {
    window.clearTimeout(timer.current);
    if (!holding.current) return;
    holding.current = false;
    suppressClick.current = true; // lepas setelah menahan bukan klik
    window.setTimeout(() => (suppressClick.current = false), 120);
    onHoldEnd?.();
  };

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
      onPointerDown={() => {
        if (!onHoldStart) return;
        timer.current = window.setTimeout(() => {
          holding.current = true;
          onHoldStart();
        }, HOLD_MS);
      }}
      onPointerUp={endHold}
      onPointerLeave={endHold}
      onPointerCancel={endHold}
      onClick={(e) => {
        e.stopPropagation();
        if (suppressClick.current) return;
        onToggle();
      }}
    >
      <XenaCat status={idleNoBrain ? "no-brain" : status} />
    </button>
  );
}
