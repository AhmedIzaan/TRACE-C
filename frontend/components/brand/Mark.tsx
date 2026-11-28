import type { CSSProperties } from "react";

/** The TRACE-C mark: a viewfinder (four corner marks), a trace line leaving a small dot, and the located box in the one blue. "Every finding is traced to a box on a page."
 * Ink parts use currentColor, so it works on white and on the dark bar; the box is always the found-blue (#ff7759). At 16 px it still reads (strokes stay 1 px). */
export function Mark({ size = 24, draw = false, className, style }: { size?: number; draw?: boolean; className?: string; style?: CSSProperties }) {
  return (
    <svg className={`mark${draw ? " mark--draw" : ""}${className ? ` ${className}` : ""}`} style={style} viewBox="0 0 32 32" width={size} height={size} fill="none" aria-hidden>
      <path className="mark__frame" d="M3 11V3h8M21 3h8v8M29 21v8h-8M11 29H3v-8" stroke="currentColor" strokeWidth="2" strokeLinecap="square" />
      <path className="mark__trace" d="M9 9 17.5 17.5" stroke="currentColor" strokeWidth="2" strokeLinecap="square" />
      <circle className="mark__dot" cx="9" cy="9" r="2" fill="currentColor" />
      <rect className="mark__box" x="16" y="16" width="8" height="8" fill="#ff7759" />
    </svg>
  );
}

/** Mark and name. `compact` drops the descriptor (narrow bars). */
export function Lockup({ compact = false, size = 24 }: { compact?: boolean; size?: number }) {
  return (
    <span className="lockup">
      <Mark size={size} />
      <span className="lockup__word">TRACE-C</span>
      {!compact && <>{" "}<span className="lockup__sub">Plan review</span></>}
    </span>
  );
}

/** Two letters for a county with no logo: the first letters of its first two words, in capitals. */
export function initials(name: string): string {
  const words = name.replace(/[^\p{L}\p{N} ]+/gu, " ").split(/\s+/).filter((w) => w && !/^(of|the|and|county|city)$/i.test(w));
  const pick = (words.length ? words : name.split(/\s+/)).slice(0, 2).map((w) => w[0] ?? "").join("");
  return (pick || "?").toUpperCase();
}

/** The county's identity in a bar or a header: its logo, or a quiet square tile with its initials. Never a solid block. */
export function CountyBadge({ name, src, size = 28 }: { name: string; src?: string | null; size?: number }) {
  if (src) return <img className="county__logo" src={src} alt="" style={{ height: size }} />;
  return <span className="monogram" style={{ width: size, height: size, fontSize: Math.round(size * 0.38) }} aria-hidden>{initials(name)}</span>;
}
