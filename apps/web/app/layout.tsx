import type { Metadata } from "next";
import { Shell } from "@/components/shell";
import "./globals.css";
export const metadata: Metadata = {
  title: {
    default: "TRACE-C · Engineering Evidence Workspace",
    template: "%s · TRACE-C",
  },
  description:
    "Source-grounded engineering evidence extraction with transparent multimodal verification.",
  icons: { icon: "/trace-c-mark.svg" },
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="antialiased selection:bg-teal-100 selection:text-teal-900">
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
