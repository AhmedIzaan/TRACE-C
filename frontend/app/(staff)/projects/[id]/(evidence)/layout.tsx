import EvidenceTabs from "@/components/EvidenceTabs";

/** The evidence pages share one strip of tabs, so the side menu needs one entry for all of them. */
export default function EvidenceLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <EvidenceTabs />
      {children}
    </>
  );
}
