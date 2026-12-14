import { ProfileTestScreen } from "../../../components/profile-test-screen";

export const metadata = {
  title: "Teste de perfil | Atlas Trading",
};

export default async function ProfileTestPage({
  searchParams,
}: {
  searchParams: Promise<{ refazer?: string }>;
}) {
  const params = await searchParams;
  return <ProfileTestScreen retake={params.refazer === "1"} />;
}
