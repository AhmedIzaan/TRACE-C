"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Logo } from "./brand";
import { Icon, type IconName } from "./icons";
export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main">
        Skip to workspace
      </a>
      <aside className="sidebar">
        <Link href="/" className="brand-link" aria-label="TRACE-C overview">
          <Logo />
        </Link>
        <div className="nav-label">WORKSPACE</div>
        <nav aria-label="Main navigation">
          {[
            ["/", "Overview", "overview"],
            ["/samples", "Sample library", "library"],
            ["/jobs", "Extraction jobs", "activity"],
          ].map(([href, title, icon]) => (
            <Link
              key={href}
              href={href}
              aria-current={
                path === href || (href !== "/" && path.startsWith(href))
                  ? "page"
                  : undefined
              }
              className={
                path === href || (href !== "/" && path.startsWith(href))
                  ? "active"
                  : ""
              }
            >
              <span>
                <Icon name={icon as IconName} />
              </span>
              {title}
            </Link>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="local-dot" />
          Local development environment<p>Source-bound. Review-first.</p>
          <small>No automatic engineering approval.</small>
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <span>
            ENGINEERING INTELLIGENCE <span className="topbar-slash">/</span>{" "}
            Evidence review
          </span>
          <span className="environment">LOCAL WORKSPACE</span>
        </header>
        <main id="main">{children}</main>
        <footer>
          TRACE-C{" "}
          <span>
            Source-grounded evidence extraction · Human review required
          </span>
        </footer>
      </div>
    </div>
  );
}
