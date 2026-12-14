import { WorkspaceHome } from "../components/workspace-home";

export default async function Home({
  searchParams,
}: {
  searchParams: Promise<{ page?: string }>;
}) {
  const params = await searchParams;
  return <WorkspaceHome initialPage={params.page} />;
}
