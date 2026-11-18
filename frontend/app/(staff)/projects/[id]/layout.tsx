import { Suspense } from "react";
import ProjectShell, { ShellSkeleton } from "@/components/ProjectShell";

async function Shell({ params, children }: { params: Promise<{ id: string }>; children: React.ReactNode }) {
  const { id } = await params;
  return <ProjectShell id={id}>{children}</ProjectShell>;
}

export default function ProjectLayout({ params, children }: { params: Promise<{ id: string }>; children: React.ReactNode }) {
  return (
    <Suspense fallback={<ShellSkeleton />}>
      <Shell params={params}>{children}</Shell>
    </Suspense>
  );
}
