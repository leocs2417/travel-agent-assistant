import { SessionPage } from "@/features/session/session-page";
import { previewEnabled } from "@/lib/preview";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const query = await searchParams;
  if (previewEnabled(query.preview)) {
    const { LoginPreview } = await import("@/preview/screens");
    return <LoginPreview />;
  }
  return <SessionPage page="login" />;
}
