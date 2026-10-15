import { Workspace } from "@/components/workspace";
export default async function Page({
  params,
}: {
  params: Promise<{ sampleId: string }>;
}) {
  const { sampleId } = await params;
  return <Workspace sampleId={sampleId} />;
}
