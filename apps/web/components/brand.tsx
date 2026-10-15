export function Mark({ className = "" }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox="0 0 40 40"
      fill="none"
      aria-hidden="true"
    >
      <path d="M30 8H13L6 15v17h24" stroke="currentColor" strokeWidth="3" />
      <path d="M30 16H17l-3 3v5h16" stroke="currentColor" strokeWidth="2" />
      <path
        d="M2 4h8M6 0v8M30 28v8M26 32h8"
        stroke="currentColor"
        strokeWidth="1"
      />
      <circle cx="30" cy="24" r="3.5" fill="currentColor" />
    </svg>
  );
}
export function Logo() {
  return (
    <span className="logo">
      <Mark />
      <span>
        TRACE<span className="logo-dash">-C</span>
        <small>EVIDENCE WORKSPACE</small>
      </span>
    </span>
  );
}
