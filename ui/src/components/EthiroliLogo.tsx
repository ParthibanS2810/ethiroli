import React from "react";

export function EthiroliLogo({ size = 36 }: { size?: number }) {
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
        <linearGradient id="ui-bg-grad" x1="20" y1="16" x2="236" y2="240" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#0F172A" />
          <stop offset="55%" stopColor="#1E1B4B" />
          <stop offset="100%" stopColor="#090D16" />
        </linearGradient>
        <linearGradient id="ui-echo-grad" x1="48" y1="64" x2="208" y2="192" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#FF7A45" />
          <stop offset="50%" stopColor="#F43F5E" />
          <stop offset="100%" stopColor="#38BDF8" />
        </linearGradient>
      </defs>
      <rect x="12" y="12" width="232" height="232" rx="56" fill="url(#ui-bg-grad)" />
      <rect x="14" y="14" width="228" height="228" rx="54" stroke="#FFFFFF" strokeOpacity="0.18" strokeWidth="2.5" />
      <path d="M 60 88 A 76 76 0 0 0 60 168" stroke="#38BDF8" strokeWidth="8" strokeLinecap="round" strokeOpacity="0.45" />
      <path d="M 42 72 A 98 98 0 0 0 42 184" stroke="#38BDF8" strokeWidth="6" strokeLinecap="round" strokeOpacity="0.22" />
      <path d="M 196 88 A 76 76 0 0 1 196 168" stroke="#FF7A45" strokeWidth="8" strokeLinecap="round" strokeOpacity="0.45" />
      <path d="M 214 72 A 98 98 0 0 1 214 184" stroke="#FF7A45" strokeWidth="6" strokeLinecap="round" strokeOpacity="0.22" />
      <path
        d="M 106 116 C 92 116, 86 102, 96 92 C 108 80, 134 80, 146 92 C 158 104, 152 128, 132 134 L 96 134 L 96 168 L 164 168"
        stroke="url(#ui-echo-grad)"
        strokeWidth="14"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="164" cy="108" r="8" fill="#38BDF8" />
    </svg>
  );
}
