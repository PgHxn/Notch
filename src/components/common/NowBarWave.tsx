import { memo } from "react";

interface NowBarWaveProps {
  variant: "mini" | "expanded";
  isPlaying?: boolean;
  emphasized?: boolean;
}

function NowBarWave({
  variant,
  isPlaying = false,
  emphasized = false,
}: NowBarWaveProps) {
  if (!isPlaying) return null;

  const idPrefix = variant === "mini" ? "nbw-mini" : "nbw-exp";

  return (
    <div
      className={`oneui-nowbar-wave ${variant} playing ${emphasized ? "emphasized" : ""}`}
      aria-hidden="true"
    >
      {/* Layer 1: Back wave — soft Samsung Blue atmospheric crest (period 300) */}
      <svg
        className="oneui-wave-svg layer-1"
        viewBox="0 0 600 40"
        preserveAspectRatio="none"
      >
        <defs>
          <linearGradient id={`${idPrefix}-g1`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#3e91ff" stopOpacity="0.46" />
            <stop offset="100%" stopColor="#3e91ff" stopOpacity="0.06" />
          </linearGradient>
        </defs>
        <path
          fill={`url(#${idPrefix}-g1)`}
          d="M 0 21 C 40 5, 110 5, 150 21 C 190 36, 260 36, 300 21 C 340 5, 410 5, 450 21 C 490 36, 560 36, 600 21 L 600 40 L 0 40 Z"
        />
      </svg>

      {/* Layer 2: Middle wave — warm muted silver-sand ribbon like One UI Now Bar (period 150) */}
      <svg
        className="oneui-wave-svg layer-2"
        viewBox="0 0 600 40"
        preserveAspectRatio="none"
      >
        <defs>
          <linearGradient id={`${idPrefix}-g2`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#cfc6b8" stopOpacity="0.38" />
            <stop offset="100%" stopColor="#a9a297" stopOpacity="0.05" />
          </linearGradient>
        </defs>
        <path
          fill={`url(#${idPrefix}-g2)`}
          d="M 0 24 C 22 9, 53 9, 75 24 C 97 37, 128 37, 150 24 C 172 9, 203 9, 225 24 C 247 37, 278 37, 300 24 C 322 9, 353 9, 375 24 C 397 37, 428 37, 450 24 C 472 9, 503 9, 525 24 C 547 37, 578 37, 600 24 L 600 40 L 0 40 Z"
        />
      </svg>

      {/* Layer 3: Front wave — silky pearlescent white crest (period 100) */}
      <svg
        className="oneui-wave-svg layer-3"
        viewBox="0 0 600 40"
        preserveAspectRatio="none"
      >
        <defs>
          <linearGradient id={`${idPrefix}-g3`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#f5f7fa" stopOpacity="0.44" />
            <stop offset="65%" stopColor="#dbe4f3" stopOpacity="0.16" />
            <stop offset="100%" stopColor="#f5f7fa" stopOpacity="0.03" />
          </linearGradient>
        </defs>
        <path
          fill={`url(#${idPrefix}-g3)`}
          d="M 0 26 C 14 13, 36 13, 50 26 C 64 38, 86 38, 100 26 C 114 13, 136 13, 150 26 C 164 38, 186 38, 200 26 C 214 13, 236 13, 250 26 C 264 38, 286 38, 300 26 C 314 13, 336 13, 350 26 C 364 38, 386 38, 400 26 C 414 13, 436 13, 450 26 C 464 38, 486 38, 500 26 C 514 13, 536 13, 550 26 C 564 38, 586 38, 600 26 L 600 40 L 0 40 Z"
        />
      </svg>
    </div>
  );
}

export default memo(NowBarWave);
