import type { Metadata } from "next";
import { Inter, Space_Grotesk, Source_Code_Pro } from "next/font/google";
import "./styles/base.css";
import "./styles/components.css";
import "./styles/viewer.css";
import "./styles/identity.css";
import "./styles/staff.css";
import "./styles/dash.css";
import { t } from "@/lib/i18n";

/* The system's own faces (CohereText, Unica77) are proprietary; its documented stand-ins are Space Grotesk for display and Inter for the interface. */
const sans = Inter({ subsets: ["latin"], weight: ["400", "500"], variable: "--font-sans", display: "swap" });
const display = Space_Grotesk({ subsets: ["latin"], weight: ["400", "500"], variable: "--font-display-face", display: "swap" });
const mono = Source_Code_Pro({ subsets: ["latin"], weight: ["400", "500"], variable: "--font-mono", display: "swap" });

export const metadata: Metadata = {
  title: { default: "TRACE-C", template: "%s · TRACE-C" },
  description: "Plan review for county building departments: every finding traced to a box on a page, and a person confirms each one.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${sans.variable} ${display.variable} ${mono.variable}`}>
      <body>
        <a className="skip" href="#main">{t("ui.skip")}</a>
        {children}
      </body>
    </html>
  );
}
