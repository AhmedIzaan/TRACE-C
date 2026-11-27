import { t } from "@/lib/i18n";

/** The synthetic drawing sheet on the landing page's review desk (S-201, a foundation plan). Drawn in SVG from what a structural sheet holds: grid bubbles, footings, a schedule,
 * a callout, general notes, an engineer's seal and a title block. Nothing here is a real project; the page says so beside it. `TARGETS` are the boxes the three sample findings point to,
 * in the drawing's own units, so the desk can place its blue box over them as a percentage. */
export const VB = { w: 800, h: 480 };
export type Box = { x: number; y: number; w: number; h: number };
export const TARGETS: Box[] = [
  { x: 492, y: 132, w: 288, h: 48 },   // the design bearing line in the footing schedule
  { x: 348, y: 122, w: 48, h: 48 },    // callout 4/S-501 on the plan
  { x: 648, y: 304, w: 120, h: 104 },  // the engineer's seal and its expiry
];

const INK = "#212121";
const GREY = "#93939f";
const GRID_X = [90, 200, 310, 420];
const GRID_Y = [100, 190, 280];
const FONT = "var(--mono)";

const label = (x: number, y: number, s: string, size = 7, anchor: "start" | "middle" = "start", fill = INK) => (
  <text x={x} y={y} fontFamily={FONT} fontSize={size} textAnchor={anchor} fill={fill} stroke="none" style={{ textTransform: "uppercase", letterSpacing: "0.04em" }}>{s}</text>
);
const rule = (x: number, y: number, widths: number[], gap = 11) => widths.map((w, i) => <path key={i} d={`M${x} ${y + i * gap}h${w}`} stroke={GREY} />);

export default function SheetArt() {
  return (
    <svg className="sheetart" viewBox={`0 0 ${VB.w} ${VB.h}`} fill="none" strokeWidth="1" aria-hidden focusable="false">
      <rect x="0" y="0" width={VB.w} height={VB.h} fill="#fff" />
      <rect x="8" y="8" width="784" height="464" stroke={INK} />
      <rect x="16" y="16" width="768" height="448" stroke={GREY} />

      {/* the plan: grid, footings, dimensions, a callout */}
      <g stroke={GREY}>
        {GRID_X.map((x) => <path key={x} d={`M${x} 61V350`} strokeDasharray="10 3 2 3" />)}
        {GRID_Y.map((y) => <path key={y} d={`M61 ${y}H440`} strokeDasharray="10 3 2 3" />)}
      </g>
      <g stroke={INK}>
        {GRID_X.map((x, i) => (
          <g key={x}><circle cx={x} cy={52} r={9} fill="#fff" />{label(x, 55, String(i + 1), 8, "middle")}</g>
        ))}
        {GRID_Y.map((y, i) => (
          <g key={y}><circle cx={52} cy={y} r={9} fill="#fff" />{label(52, y + 3, "ABC"[i], 8, "middle")}</g>
        ))}
        {GRID_X.flatMap((x) => GRID_Y.map((y) => <rect key={`${x}-${y}`} x={x - 9} y={y - 9} width="18" height="18" fill="#fff" />))}
        {GRID_X.flatMap((x) => GRID_Y.map((y) => <path key={`c${x}-${y}`} d={`M${x - 9} ${y - 9}l18 18M${x + 9} ${y - 9}l-18 18`} stroke={GREY} />))}
        <path d="M90 372H420M90 366v12M200 366v12M310 366v12M420 366v12" />
        {label(145, 368, `24'-0"`, 7, "middle")}{label(255, 368, `24'-0"`, 7, "middle")}{label(365, 368, `24'-0"`, 7, "middle")}
      </g>
      <g>
        <circle cx="372" cy="146" r="14" fill="#fff" stroke={INK} />
        <path d="M358 146h28" stroke={INK} />
        {label(372, 143, "4", 8, "middle")}{label(372, 154, "S-501", 6, "middle")}
        <path d="M362 156 322 184" stroke={INK} />
      </g>
      {label(40, 396, t("welcome.sheet.title"), 10)}
      <path d="M40 402h120" stroke={INK} strokeWidth="2" />

      {/* the footing schedule */}
      <g stroke={INK}>
        <rect x="500" y="40" width="272" height="86" />
        <path d="M500 60H772M500 82H772M500 104H772" />
        <path d="M560 40v86M650 40v86M710 40v86" stroke={GREY} />
      </g>
      {label(508, 54, t("welcome.sheet.mark"), 7)}{label(568, 54, t("welcome.sheet.size"), 7)}
      {[["F1", `4'-0" SQ`], ["F2", `5'-0" SQ`], ["F3", `3'-6" SQ`]].map(([m, s], i) => (
        <g key={m}>{label(508, 75 + i * 22, m, 7)}{label(568, 75 + i * 22, s, 7)}<path d={`M660 ${72 + i * 22}h40M720 ${72 + i * 22}h34`} stroke={GREY} /></g>
      ))}
      <rect x="500" y="140" width="272" height="32" stroke={INK} />
      {label(510, 160, t("welcome.sheet.note"), 8)}

      {/* general notes and a footing detail */}
      {label(500, 196, t("welcome.sheet.notes"), 7)}
      <g>{rule(500, 208, [250, 232, 246, 190, 240, 150])}</g>
      <g stroke={INK}>
        <rect x="500" y="290" width="124" height="100" stroke={GREY} />
        <rect x="530" y="318" width="64" height="12" fill="#fff" />
        <rect x="552" y="296" width="20" height="22" fill="#fff" />
        <path d="M512 346h100M516 340v12M608 340v12" />
        <path d="M530 330 524 342M594 330 600 342" stroke={GREY} />
      </g>

      {/* the engineer's seal */}
      {label(708, 320, t("welcome.sheet.seal"), 6, "middle")}
      <circle cx="708" cy="352" r="26" stroke={INK} />
      <circle cx="708" cy="352" r="21" stroke={GREY} />
      <path d="M696 358c4-10 7 6 11-2s6 4 9-2" stroke={INK} strokeLinecap="round" />
      <path d="M696 346h24M700 340h16" stroke={GREY} />
      {label(708, 396, t("welcome.sheet.exp"), 6.5, "middle")}

      {/* title block */}
      <g stroke={INK}>
        <rect x="16" y="412" width="768" height="52" />
        <path d="M250 412v52M520 412v52M640 412v52M712 412v52" />
      </g>
      {label(28, 436, t("welcome.sheet.synthetic"), 10)}
      <g>{rule(28, 446, [150, 100], 8)}</g>
      {label(264, 446, t("welcome.sheet.title"), 14)}
      {label(532, 442, "09/15/2025", 8)}
      <g>{rule(532, 450, [70], 8)}</g>
      <g>{rule(652, 428, [48, 36], 8)}</g>
      {label(724, 446, "S-201", 16)}
    </svg>
  );
}
