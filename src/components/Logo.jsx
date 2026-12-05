import { useId } from "react";
import { Link } from "react-router-dom";

/** StudyGen mark: an open book whose pages form a rising spark. */
export function LogoMark({ size = 28 }) {
  // Unique per instance: a gradient defined inside a hidden copy would not render.
  const gradient = `sg-mark-${useId().replace(/:/g, "")}`;
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <defs>
        <linearGradient id={gradient} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#7466f5" />
          <stop offset="1" stopColor="#4a6af0" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill={`url(#${gradient})`} />
      <path
        d="M8 11.5c2.6 0 5 .6 8 2.5 3-1.9 5.4-2.5 8-2.5V22c-2.6 0-5 .6-8 2.5-3-1.9-5.4-2.5-8-2.5V11.5Z"
        fill="white"
        fillOpacity=".95"
      />
      <path d="M16 14v10.5" stroke="#5b58ee" strokeWidth="1.4" />
      <path d="M22 5.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7.7-1.8Z" fill="white" />
    </svg>
  );
}

export default function Logo({ to = "/", compact = false }) {
  return (
    <Link to={to} className="flex items-center gap-2.5 rounded-lg" aria-label="StudyGen home">
      <LogoMark />
      {!compact && <span className="font-display text-[17px] font-semibold tracking-tight">StudyGen</span>}
    </Link>
  );
}
