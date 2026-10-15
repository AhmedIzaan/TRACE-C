import { Workspace } from "@/components/workspace";
export default async function Page({
  params,
}: {
  params: Promise<{ jobId: string }>;
}) {
  const { jobId } = await params;
  return <Workspace jobId={jobId} />;
}
