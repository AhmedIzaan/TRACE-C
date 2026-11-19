import Link from "next/link";
import { BrandBar } from "@/components/TopBar";
import Illustration from "@/components/brand/Illustration";
import { t } from "@/lib/i18n";

/** Any address we do not have: say so, and offer the two ways on. Server-rendered, so it needs nothing loaded. */
export default function NotFound() {
  return (
    <>
      <BrandBar />
      <main className="app-body" id="main" tabIndex={-1}>
        <div className="portal portal--narrow stray">
          <Illustration scene="search" width={160} />
          <h1 className="page-title">{t("stray.missing.title")}</h1>
          <p className="page-sub">{t("stray.missing.text")}</p>
          <div className="hero__actions"><Link href="/" className="btn btn--primary">{t("stray.home")}</Link></div>
        </div>
      </main>
    </>
  );
}
