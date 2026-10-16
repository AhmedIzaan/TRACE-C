import type { CSSProperties } from "react";

export type IconName =
  | "check"
  | "alert"
  | "clock"
  | "pause"
  | "play"
  | "overview"
  | "library"
  | "activity";
const paths: Record<IconName, string> = {
  check: "m5 12 4 4L19 6",
  alert:
    "M12 8v5m0 4v.01M10.3 3.9 2.6 17.2A2 2 0 0 0 4.3 20h15.4a2 2 0 0 0 1.7-2.8L13.7 3.9a2 2 0 0 0-3.4 0Z",
  clock: "M12 7v5l3 2M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0",
  pause: "M8 5v14M16 5v14",
  play: "m8 5 11 7-11 7Z",
  overview: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  library: "M4 4h6v16H4zM14 4l6-1 3 16-6 1z",
  activity: "M2 12h4l3-8 6 16 3-8h4",
};
export function Icon({
  name,
  className,
  style,
}: {
  name: IconName;
  className?: string;
  style?: CSSProperties;
}) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      width="20"
      height="20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style}
    >
      <path d={paths[name]} />
    </svg>
  );
}
