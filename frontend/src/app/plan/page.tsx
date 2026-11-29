import { SessionPage } from "@/features/session/session-page";
import { previewEnabled } from "@/lib/preview";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const query = await searchParams;
  if (previewEnabled(query.preview)) {
    const { PlanPreview } = await import("@/preview/screens");
    return <PlanPreview replace={query.replace === "1"} />;
  }
  return <SessionPage page="plan" />;
}
