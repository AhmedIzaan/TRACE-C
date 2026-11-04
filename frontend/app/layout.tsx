import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "Plan Review",
  description: "Structural and geotechnical plan review with a human in the loop",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <header className="top">
          <Link href="/">Plan Review</Link>
          <span>Structural and geotechnical submissions</span>
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
