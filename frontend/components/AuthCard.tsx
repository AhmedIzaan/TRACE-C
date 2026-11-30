import type { ReactNode } from "react";
import Illustration, { type Scene } from "./brand/Illustration";
import { Notice } from "./ui";

/** The frame of the account pages that belong to no county (staff sign in, reset, verify, invitation, second step): one card in the middle of a soft page, and anything secondary under it.
 * A `scene` draws the state (done, broken link) above the title. A county's own sign-in is `app/[county]/login`. */
export default function AuthCard({ title, sub, error, scene, children, foot }: { title: string; sub?: string; error?: string; scene?: Scene; children?: ReactNode; foot?: ReactNode }) {
  return (
    <div className="authc">
      <div className="auth authc__card enter">
        {scene && <Illustration scene={scene} width={112} className="authc__scene" />}
        <div className="authc__head">
          <h1>{title}</h1>
          {sub && <p className="authc__sub">{sub}</p>}
        </div>
        {error && <Notice tone="red" title={error} />}
        {children}
      </div>
      {foot && <div className="authc__foot">{foot}</div>}
    </div>
  );
}
