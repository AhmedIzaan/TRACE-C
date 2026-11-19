"use client";

import Illustration from "@/components/brand/Illustration";
import { t } from "@/lib/i18n";

/** A page that threw while drawing. The work is not lost (everything is saved as it is typed), so say that, and offer a retry. */
export default function ErrorPage({ reset }: { error: Error; reset: () => void }) {
  return (
    <main className="app-body" id="main" tabIndex={-1}>
      <div className="portal portal--narrow stray">
        <Illustration scene="error" width={160} />
        <h1 className="page-title">{t("stray.error.title")}</h1>
        <p className="page-sub">{t("stray.error.text")}</p>
        <div className="hero__actions">
          <button className="btn btn--primary" onClick={reset}>{t("stray.retry")}</button>
          <a href="/" className="btn btn--tertiary">{t("stray.home")}</a>
        </div>
      </div>
    </main>
  );
}
