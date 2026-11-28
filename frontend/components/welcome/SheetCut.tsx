import SheetArt, { VB, type Box } from "./SheetArt";

/** A window onto the synthetic sheet: `focus` is the region of the drawing to show (in its own units) and `box` the place boxed in blue inside it. Viewfinder corner marks sit around the cut, the
 * way the mark does. Decorative: the text beside it says what it shows. */
export default function SheetCut({ focus, box }: { focus: Box; box: Box }) {
  const k = VB.w / focus.w;
  return (
    <span className="cut" aria-hidden style={{ aspectRatio: `${focus.w} / ${focus.h}` }}>
      <span className="cut__sheet" style={{ width: `${k * 100}%`, left: `${-(focus.x / focus.w) * 100}%`, top: `${-(focus.y / focus.h) * 100}%` }}><SheetArt /></span>
      <i className="cut__box" style={{ left: `${((box.x - focus.x) / focus.w) * 100}%`, top: `${((box.y - focus.y) / focus.h) * 100}%`, width: `${(box.w / focus.w) * 100}%`, height: `${(box.h / focus.h) * 100}%` }} />
    </span>
  );
}
