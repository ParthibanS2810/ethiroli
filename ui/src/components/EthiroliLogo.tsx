import React from "react";

export function EthiroliLogo({ size = 40 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 256 256"
      fill="none"
      role="img"
      aria-label="Ethiroli (எதிரொலி) Logo"
      className="shrink-0"
    >
      <defs>
        <linearGradient id="ui-bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#11192C" />
          <stop offset="100%" stopColor="#070B14" />
        </linearGradient>
        <linearGradient id="ui-rimGrad" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#38BDF8" stopOpacity="0.35" />
          <stop offset="50%" stopColor="#EC4899" stopOpacity="0.15" />
          <stop offset="100%" stopColor="#F97316" stopOpacity="0.35" />
        </linearGradient>
        <linearGradient id="ui-coreGrad" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#FF6B4A" />
          <stop offset="50%" stopColor="#EC4899" />
          <stop offset="100%" stopColor="#8B5CF6" />
        </linearGradient>
      </defs>

      <rect x="8" y="8" width="240" height="240" rx="56" fill="url(#ui-bgGrad)" stroke="url(#ui-rimGrad)" strokeWidth="2" />

      <g stroke="#38BDF8" strokeWidth="5" strokeLinecap="round">
        <line x1="28" y1="120" x2="28" y2="136" opacity="0.4" />
        <line x1="39" y1="106" x2="39" y2="150" opacity="0.7" />
        <line x1="50" y1="92" x2="50" y2="164" opacity="0.95" />
      </g>

      <g stroke="#F97316" strokeWidth="5" strokeLinecap="round">
        <line x1="206" y1="92" x2="206" y2="164" opacity="0.95" />
        <line x1="217" y1="106" x2="217" y2="150" opacity="0.7" />
        <line x1="228" y1="120" x2="228" y2="136" opacity="0.4" />
      </g>

      <path
        d="M 104 134 C 118 134, 126 144, 126 156 C 126 172, 112 184, 96 184 C 76 184, 66 166, 66 140 C 66 102, 88 76, 124 76 L 174 76 L 174 182"
        transform="translate(8, 6)"
        fill="none"
        stroke="#8B5CF6"
        strokeWidth="14"
        strokeLinecap="round"
        strokeLinejoin="round"
        opacity="0.22"
      />
      <path
        d="M 104 134 C 118 134, 126 144, 126 156 C 126 172, 112 184, 96 184 C 76 184, 66 166, 66 140 C 66 102, 88 76, 124 76 L 174 76 L 174 182"
        transform="translate(4, 3)"
        fill="none"
        stroke="#EC4899"
        strokeWidth="14"
        strokeLinecap="round"
        strokeLinejoin="round"
        opacity="0.42"
      />
      <path
        d="M 104 134 C 118 134, 126 144, 126 156 C 126 172, 112 184, 96 184 C 76 184, 66 166, 66 140 C 66 102, 88 76, 124 76 L 174 76 L 174 182"
        fill="none"
        stroke="url(#ui-coreGrad)"
        strokeWidth="15"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
