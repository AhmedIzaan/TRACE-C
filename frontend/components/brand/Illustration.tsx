import type { ReactNode } from "react";

/** The illustration kit (flat, drawn in the system's inks; no mascot): drawn from what the product handles (drawing sheets, grid bubbles, dimension lines, callout leaders, the located box). One stroke weight, ink and grey, and the one blue,
 * always on the thing that was found. No people, no gradients. Scenes: `trace` (the idea: a finding traced to a box on a sheet), `sheets` (nothing here yet), `done` (all checked), `error`
 * (the trace is broken), `search` (nothing found), `approved` (a stamped set). `animate` draws the trace once. The scene is decorative: put the meaning in the text next to it. */
export type Scene = "trace" | "sheets" | "done" | "error" | "search" | "approved";

const INK = "#212121";
const GREY = "#93939f";
const BLUE = "#ff7759";

/** A drawing sheet: border, an inner frame and a title block at the bottom right. */
function Sheet({ x, y, w, h, title = true }: { x: number; y: number; w: number; h: number; title?: boolean }) {
  const tw = Math.min(w * 0.36, 80);
  const th = Math.min(h * 0.2, 30);
  return (
    <g>
      <rect x={x} y={y} width={w} height={h} rx={3} fill="#fff" stroke={INK} />
      <rect x={x + 5} y={y + 5} width={w - 10} height={h - 10} fill="none" stroke={GREY} />
      {title && (
        <g stroke={GREY} fill="none">
          <rect x={x + w - 5 - tw} y={y + h - 5 - th} width={tw} height={th} />
          <path d={`M${x + w - 5 - tw} ${y + h - 5 - th / 2}h${tw}M${x + w - 5 - tw * 0.4} ${y + h - 5 - th}v${th}`} />
        </g>
      )}
    </g>
  );
}

/** The located box: a blue box with corner marks, the product's one mark of attention. */
function Located({ x, y, w, h, cls = "bx" }: { x: number; y: number; w: number; h: number; cls?: string }) {
  const c = 5;
  return (
    <g className={cls} fill="none" stroke={BLUE} strokeWidth="2" strokeLinecap="square">
      <rect x={x} y={y} width={w} height={h} fill="rgb(255 119 89 / .10)" strokeWidth="1.25" />
      <path d={`M${x - 3} ${y + c - 3}V${y - 3}h${c}M${x + w + 3 - c} ${y - 3}h${c}v${c}M${x + w + 3} ${y + h + 3 - c}v${c}h${-c}M${x - 3 + c} ${y + h + 3}h${-c}v${-c}`} />
    </g>
  );
}

const lines = (x: number, y: number, widths: number[], gap = 6) => widths.map((w, i) => <path key={i} d={`M${x} ${y + i * gap}h${w}`} stroke={GREY} />);

const SCENES: Record<Scene, { view: [number, number]; art: ReactNode }> = {
  trace: {
    view: [360, 240],
    art: (
      <>
        <Sheet x={24} y={18} w={236} h={188} />
        <g stroke={GREY} fill="none">
          <rect x={48} y={52} width={104} height={80} />
          <path d="M48 78h104M48 104h104M82 52v80M118 52v80" />
          {[65, 100, 135].map((cx) => <circle key={cx} cx={cx} cy={40} r={6} />)}
          <path d="M48 144h104M48 140v8M152 140v8" />
        </g>
        <g stroke={GREY}>{lines(172, 56, [58, 44, 52, 36], 8)}</g>
        <g stroke={GREY}>{lines(48, 154, [50, 30], 6)}</g>
        <Located x={86} y={82} w={28} h={20} />
        <rect x={262} y={64} width={92} height={56} fill="#fff" stroke={INK} />
        <g stroke={GREY}>{lines(272, 82, [64, 48, 56], 9)}</g>
        <rect x={272} y={73} width={10} height={4} fill={BLUE} stroke="none" />
        <path className="tr" d="M262 92H116" fill="none" stroke={BLUE} strokeWidth="1.5" strokeLinecap="square" />
        <circle className="tr-dot" cx={262} cy={92} r={3} fill={BLUE} />
      </>
    ),
  },
  sheets: {
    view: [160, 120],
    art: (
      <>
        <rect x="10" y="10" width="92" height="68" fill="#fff" stroke={GREY} />
        <path d="M10 24h92M30 24v54" stroke={GREY} fill="none" />
        <Sheet x={46} y={34} w={100} h={76} title={false} />
        <path d="M46 52h100M70 52v58" stroke={INK} fill="none" />
        <Located x={96} y={66} w={30} h={20} />
      </>
    ),
  },
  done: {
    view: [160, 120],
    art: (
      <>
        <Sheet x={30} y={14} w={100} h={92} />
        <g stroke={GREY} fill="none"><path d="M44 36h44M44 46h60M44 56h36" /></g>
        <rect x={86} y={66} width={26} height={22} fill="rgb(44 140 102 / .12)" stroke="#2c8c66" strokeWidth="1.25" />
        <path className="tr" d="M92 78l6 6 10-12" fill="none" stroke="#2c8c66" strokeWidth="2" strokeLinecap="square" />
      </>
    ),
  },
  error: {
    view: [160, 120],
    art: (
      <>
        <Sheet x={20} y={14} w={86} h={92} />
        <g stroke={GREY} fill="none"><path d="M32 34h40M32 44h52M32 54h30" /></g>
        <Located x={52} y={66} w={26} h={20} cls="bx bx--off" />
        <path d="M108 62h-14M82 62h-4" stroke="#cd4239" strokeWidth="1.5" fill="none" strokeLinecap="square" />
        <rect x={112} y={44} width={36} height={36} fill="#f7d6d3" stroke="#cd4239" />
        <path d="M122 54l16 16M138 54l-16 16" stroke="#cd4239" strokeWidth="2" strokeLinecap="square" />
      </>
    ),
  },
  search: {
    view: [160, 120],
    art: (
      <>
        <Sheet x={18} y={14} w={96} h={92} />
        <g stroke={GREY} fill="none"><path d="M30 34h44M30 44h56M30 54h34" /></g>
        <rect x={84} y={52} width={44} height={36} fill="rgb(255 255 255 / .85)" stroke={INK} strokeWidth="1.5" />
        <path d="M128 88l16 16" stroke={INK} strokeWidth="3" strokeLinecap="square" />
        <Located x={96} y={62} w={20} h={14} />
      </>
    ),
  },
  approved: {
    view: [160, 120],
    art: (
      <>
        <Sheet x={26} y={12} w={108} h={96} />
        <g stroke={GREY} fill="none"><path d="M40 32h50M40 42h66M40 52h40" /></g>
        <g fill="none" stroke={BLUE} strokeWidth="2" strokeLinecap="square"><rect x={78} y={62} width={46} height={30} fill="rgb(15 98 254 / .06)" /><path d="M88 78l7 7 14-14" /></g>
      </>
    ),
  },
};

export default function Illustration({ scene, width, animate = false, className }: { scene: Scene; width?: number | string; animate?: boolean; className?: string }) {
  const s = SCENES[scene];
  return (
    <svg className={`illus illus--${scene}${animate ? " illus--animate" : ""}${className ? ` ${className}` : ""}`} viewBox={`0 0 ${s.view[0]} ${s.view[1]}`} width={width ?? s.view[0]} height={width ? undefined : s.view[1]}
      style={width ? { width, height: "auto" } : undefined} fill="none" strokeWidth="1" aria-hidden focusable="false">
      {s.art}
    </svg>
  );
}
