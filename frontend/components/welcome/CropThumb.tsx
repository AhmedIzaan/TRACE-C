import { t } from "@/lib/i18n";

/** A small cut of the synthetic sheet with the found place boxed, as an applicant sees it beside a correction. Drawn, not cut from a file; the page labels it as made up. */
const INK = "#161616";
const GREY = "#a8a8a8";
const BLUE = "#0f62fe";

export type CropKind = "schedule" | "callout" | "seal" | "citation" | "slot" | "code";
const ALT: Record<CropKind, "welcome.crop.schedule" | "welcome.crop.callout" | "welcome.crop.seal" | "welcome.crop.citation" | "welcome.crop.slot" | "welcome.crop.code"> = {
  schedule: "welcome.crop.schedule", callout: "welcome.crop.callout", seal: "welcome.crop.seal", citation: "welcome.crop.citation", slot: "welcome.crop.slot", code: "welcome.crop.code",
};
const found = (x: number, y: number, w: number, h: number) => (
  <>
    <rect x={x} y={y} width={w} height={h} fill="rgb(15 98 254 / .08)" stroke={BLUE} strokeWidth="1.25" />
    <path d={`M${x - 3} ${y + 6}V${y - 3}h9M${x + w - 6} ${y - 3}h9v9M${x + w + 3} ${y + h - 6}v9h-9M${x + 6} ${y + h + 3}h-9v-9`} stroke={BLUE} strokeWidth="2" strokeLinecap="square" />
  </>
);

/** `decorative` hides the cut from screen readers where the sentence beside it already says everything. */
export default function CropThumb({ kind, decorative = false, small = false }: { kind: CropKind; decorative?: boolean; small?: boolean }) {
  return (
    <svg className={`crop${small ? " crop--sm" : ""}`} viewBox="0 0 160 100" width="160" height="100" fill="none" strokeWidth="1" {...(decorative ? { "aria-hidden": true, focusable: "false" } : { role: "img", "aria-label": t(ALT[kind]) })}>
      <rect x="0.5" y="0.5" width="159" height="99" fill="#fff" stroke={GREY} />
      {kind === "schedule" ? (
        <>
          <g stroke={INK}><rect x="16" y="12" width="128" height="52" /><path d="M16 26H144M16 40H144" /></g>
          <g stroke={GREY}><path d="M52 12v28M96 12v28M24 19h20M60 19h28M104 19h32M24 33h20M60 33h28M104 33h32" /></g>
          <rect x="16" y="44" width="128" height="20" fill="rgb(15 98 254 / .08)" stroke={BLUE} strokeWidth="1.25" />
          <path d="M13 50V41h6M141 41h6v6M147 61v6h-6M19 67h-6v-6" stroke={BLUE} strokeWidth="2" strokeLinecap="square" />
          <path d="M26 54h70" stroke={INK} />
          <g stroke={GREY}><path d="M16 80h96M16 88h70" /></g>
        </>
      ) : kind === "citation" ? (
        <>
          <g stroke={GREY}><path d="M30 14h100M30 24h72M30 78h100M30 88h60" /></g>
          <g stroke={INK}><path d="M30 38h60" strokeWidth="2" /></g>
          {found(26, 48, 108, 20)}
          <path d="M36 58h70" stroke={INK} />
        </>
      ) : kind === "slot" ? (
        <>
          <g stroke={INK}><rect x="20" y="14" width="10" height="10" /><rect x="20" y="36" width="10" height="10" /><rect x="20" y="58" width="10" height="10" /><path d="M22 19l3 3 4-6M22 41l3 3 4-6" /></g>
          <g stroke={GREY}><path d="M40 19h90M40 41h76M40 63h60M20 86h120" /></g>
          {found(14, 52, 128, 22)}
        </>
      ) : kind === "code" ? (
        <>
          <g stroke={GREY}><path d="M20 14h110M20 24h86M20 34h100M20 76h90M20 86h60" /></g>
          {found(14, 44, 132, 24)}
          <path d="M24 56h40M72 56h30" stroke={INK} />
        </>
      ) : kind === "seal" ? (
        <>
          <g stroke={GREY}><path d="M16 14h70M16 24h96M16 34h54M16 84h128" /></g>
          <circle cx="80" cy="58" r="22" stroke={INK} fill="#fff" /><circle cx="80" cy="58" r="17" stroke={GREY} />
          <path d="M70 62c4-8 6 5 10-1s5 3 8-1" stroke={INK} strokeLinecap="round" />
          <rect x="50" y="30" width="60" height="56" fill="rgb(15 98 254 / .08)" stroke={BLUE} strokeWidth="1.25" />
          <path d="M47 36V27h6M107 27h6v6M113 83v6h-6M53 89h-6v-6" stroke={BLUE} strokeWidth="2" strokeLinecap="square" />
        </>
      ) : (
        <>
          <g stroke={GREY}><path d="M30 12V92M90 12V92M150 12V92M10 30H150M10 74H150" strokeDasharray="8 3 2 3" /></g>
          <g stroke={INK}><rect x="22" y="66" width="16" height="16" fill="#fff" /><rect x="82" y="66" width="16" height="16" fill="#fff" /><circle cx="90" cy="38" r="12" fill="#fff" /><path d="M78 38h24M82 48 72 66" /></g>
          <rect x="72" y="20" width="36" height="36" fill="rgb(15 98 254 / .08)" stroke={BLUE} strokeWidth="1.25" />
          <path d="M69 26V17h6M105 17h6v6M111 53v6h-6M75 59h-6v-6" stroke={BLUE} strokeWidth="2" strokeLinecap="square" />
        </>
      )}
    </svg>
  );
}
