import NowBarWave from "../common/NowBarWave";
import type { XenaStatus } from "../../hooks/useXena";

interface Props {
  status: XenaStatus;
  transcript: string;
  /** Pemberitahuan singkat: tanpa gelombang. */
  quiet?: boolean;
}

const FALLBACK: Partial<Record<XenaStatus, string>> = {
  listening: "Mendengarkan…",
  thinking: "Berpikir…",
  speaking: "Berbicara…",
};

// HUD ringkas Xena di Now Bar: mini Orb + gelombang + transkrip satu baris.
export default function XenaHudBar({ status, transcript, quiet = false }: Props) {
  const text = transcript.trim() || FALLBACK[status] || "";
  return (
    <div className={`xena-hud ${quiet ? "is-quiet" : ""}`} data-status={status} aria-live="polite">
      {!quiet && <NowBarWave variant="mini" isPlaying emphasized />}
      <span className="xena-hud-orb" />
      <span className="xena-hud-text" title={text}>
        {text}
      </span>
    </div>
  );
}
