import type { Metadata } from "next";
import { IBM_Plex_Mono, IBM_Plex_Sans } from "next/font/google";
import TopBar from "@/components/TopBar";
import "./styles/base.css";
import "./styles/components.css";
import "./styles/viewer.css";

const sans = IBM_Plex_Sans({ subsets: ["latin"], weight: ["300", "400", "600"], variable: "--font-sans", display: "swap" });
const mono = IBM_Plex_Mono({ subsets: ["latin"], weight: ["400"], variable: "--font-mono", display: "swap" });

export const metadata: Metadata = {
  title: "Plan Review",
  description: "Structural and geotechnical plan review with a human in the loop",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`}>
      <body>
        <a className="skip" href="#main">Skip to content</a>
        <TopBar />
        <main className="app-body" id="main" tabIndex={-1}>{children}</main>
      </body>
    </html>
  );
}
