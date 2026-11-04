import { Suspense } from "react";
import ProjectView from "./ProjectView";

async function Project({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ProjectView id={id} />;
}

export default function ProjectPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense fallback={<p className="muted">Loading…</p>}>
      <Project params={params} />
    </Suspense>
  );
}
