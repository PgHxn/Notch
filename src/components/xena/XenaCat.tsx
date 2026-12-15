import type { ReactElement } from "react";
import type { XenaStatus } from "../../hooks/useXena";

// Ikon Xena: kepala kucing; ekspresi mata mengikuti status.

const HEAD = "M3 3.5L9 6.8Q12 6.2 15 6.8L21 3.5Q22.6 9 21.8 13.5Q20.6 21.8 12 21.8Q3.4 21.8 2.2 13.5Q1.4 9 3 3.5Z";

const capsule = (x: number, y: number, width: number, height: number) => (
  <rect x={x} y={y} width={width} height={height} rx={Math.min(width, height) / 2} />
);

const arc = (d: string, width: number) => <path d={d} fill="none" stroke="currentColor" strokeWidth={width} strokeLinecap="round" />;

const roundEyes = (r: number) => (
  <>
    <circle cx="8.2" cy="13.5" r={r} />
    <circle cx="15.8" cy="13.5" r={r} />
  </>
);

const closedEyes = (
  <>
    {arc("M6 13q2.3 2.6 4.6 0", 1.8)}
    {arc("M13.4 13q2.3 2.6 4.6 0", 1.8)}
  </>
);

const EYES: Record<XenaStatus | "no-brain", ReactElement> = {
  idle: <g className="xena-cat-blink">{capsule(6.6, 10.5, 3.4, 6)}{capsule(14, 10.5, 3.4, 6)}</g>,
  listening: <g className="xena-cat-grow">{roundEyes(3)}</g>,
  thinking: <g className="xena-cat-look">{capsule(7, 9.5, 3.4, 4)}{capsule(14.2, 9.5, 3.4, 4)}</g>,
  speaking: (
    <g className="xena-cat-bob">
      {arc("M6 14.5q2.3-4 4.6 0", 2)}
      {arc("M13.4 14.5q2.3-4 4.6 0", 2)}
    </g>
  ),
  awaiting_approval: <g>{roundEyes(2.8)}</g>,
  offline: closedEyes,
  "no-brain": closedEyes,
};

const DARK = "#0b1220";
const NOSE = "M10.8 17h2.4L12 18.4Z";
const WHISKERS = "M3.8 16.2l3.6.6M4.4 19l3.2-.8M20.2 16.2l-3.6.6M19.6 19l-3.2-.8";

interface Props {
  status: XenaStatus | "no-brain";
  size?: number;
  /** Kucing lengkap (mata gelap, hidung, kumis); hanya terbaca di ukuran besar. */
  detail?: boolean;
}

export default function XenaCat({ status, size = 20, detail = false }: Props) {
  const ink = detail ? DARK : "#fff";
  return (
    <svg className="xena-cat" data-status={status} viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
      <path className="xena-cat-head" d={HEAD} strokeWidth="1.6" strokeLinejoin="round" />
      <g fill={ink} color={ink}>{EYES[status]}</g>
      {detail && (
        <>
          <path d={NOSE} fill={DARK} stroke={DARK} strokeLinejoin="round" />
          <path d={WHISKERS} fill="none" stroke={DARK} strokeWidth="0.7" strokeLinecap="round" />
        </>
      )}
    </svg>
  );
}
