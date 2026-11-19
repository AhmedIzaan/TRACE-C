import type { Metadata } from "next";
import { IBM_Plex_Mono, IBM_Plex_Sans } from "next/font/google";
import "./styles/base.css";
import "./styles/components.css";
import "./styles/viewer.css";
import "./styles/identity.css";
import { t } from "@/lib/i18n";

const sans = IBM_Plex_Sans({ subsets: ["latin"], weight: ["300", "400", "600"], variable: "--font-sans", display: "swap" });
const mono = IBM_Plex_Mono({ subsets: ["latin"], weight: ["400"], variable: "--font-mono", display: "swap" });

export const metadata: Metadata = {
  title: { default: "TRACE-C", template: "%s · TRACE-C" },
  description: "Plan review for county building departments: every finding traced to a box on a page, and a person confirms each one.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`}>
      <body>
        <a className="skip" href="#main">{t("ui.skip")}</a>
        {children}
      </body>
    </html>
  );
}
